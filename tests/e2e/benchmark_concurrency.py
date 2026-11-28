"""Compare finance latency using actual HTTP + WebSockets on a disposable server.
Set PERF_URL and PERF_VERSION; never point this script at production.
"""
import asyncio,json,os,time,uuid,statistics
from pathlib import Path
import httpx
from websockets.asyncio.client import connect
BASE=os.environ['PERF_URL'];VERSION=os.environ['PERF_VERSION'];N=24
assert BASE.startswith('http://127.0.0.1:18001'), 'Disposable localhost service required'
ART=Path(__file__).resolve().parents[2]/'artifacts'/'v1.3';ART.mkdir(parents=True,exist_ok=True)

async def main():
    async with httpx.AsyncClient(base_url=BASE,headers={'Origin':BASE},timeout=90,limits=httpx.Limits(max_connections=80,max_keepalive_connections=40)) as admin:
        for _ in range(60):
            try:
                if (await admin.get('/health/ready')).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(.5)
        async def call(path,data=None,method=None):
            res=await admin.request(method or ('POST' if data is not None else 'GET'),'/api/v1'+path,json=data)
            d=res.json();assert d['ok'],d;return d['data']
        me=await call('/auth/login',dict(username='test_admin',password='BootstrapTest!987'));admin.headers['X-CSRF-Token']=me['csrfToken']
        me=await call('/auth/change-password',dict(oldPassword='BootstrapTest!987',newPassword='Benchmark!987'));admin.headers['X-CSRF-Token']=me['csrfToken']
        for i in range(N):await call('/admin/users',dict(username='load'+str(i),nickname='压测'+str(i),password='Benchmark!987'))
        peers=[];tasks=[];latest={};frame_count=0
        async def consume(i,ws):
            nonlocal frame_count
            try:
                async for raw in ws:
                    d=json.loads(raw)
                    if d['type']=='PING':await ws.send(json.dumps(dict(type='PONG')))
                    elif d.get('payload',{}).get('me'):
                        previous=latest.get(i)
                        assert previous is None or d['payload']['version']>=previous['version'],'out-of-order state'
                        latest[i]=d['payload'];frame_count+=1
            except Exception as e:
                if '1000' not in str(e):raise
        for i in range(N):
            client=httpx.AsyncClient(base_url=BASE,headers={'Origin':BASE},timeout=90)
            d=(await client.post('/api/v1/auth/login',json=dict(username='load'+str(i),password='Benchmark!987'))).json();assert d['ok'],d
            client.headers['X-CSRF-Token']=d['data']['csrfToken']
            ws=await connect(BASE.replace('http','ws')+'/ws/room',origin=BASE,additional_headers={'Cookie':'; '.join(k+'='+v for k,v in client.cookies.items())},max_size=2**22)
            tasks.append(asyncio.create_task(consume(i,ws)));peers.append((client,ws))
        await asyncio.sleep(.4)
        latencies=[];health=[];rounds=[];running=True
        async def probe():
            while running:
                started=time.perf_counter();res=await admin.get('/health/live');assert res.status_code==200
                health.append((time.perf_counter()-started)*1000);await asyncio.sleep(.04)
        probe_task=asyncio.create_task(probe())
        for command,amount,expected in [('BUY_IN','500','500'),('REDUCE_CHIPS','100','400'),('BUY_IN','500','900'),('REDUCE_CHIPS','100','800')]:
            states=await asyncio.gather(*[client.get('/api/v1/room/state') for client,_ in peers])
            async def submit(i):
                st=states[i].json()['data'];client=peers[i][0]
                body=dict(command=command,requestId=str(uuid.uuid4()),expectedVersion=-100,expectedBalanceVersion=st['me']['balanceVersion'],connectionEpoch=st['me']['connectionEpoch'],payload={'amount':amount})
                started=time.perf_counter();res=await client.post('/api/v1/room/commands',json=body);elapsed=(time.perf_counter()-started)*1000
                assert res.status_code==200,res.text;latencies.append(elapsed)
                return body,res.json()
            started=time.perf_counter();responses=await asyncio.gather(*(submit(i) for i in range(N)));rounds.append((time.perf_counter()-started)*1000)
            deadline=time.monotonic()+30
            while not all(latest.get(i,{}).get('me',{}).get('balance')==expected for i in range(N)):
                assert time.monotonic()<deadline,'websocket balances did not converge'
                await asyncio.sleep(.02)
        running=False;await probe_task
        # Retry exactly the same request: no second debit.
        body,response=responses[0];again=await peers[0][0].post('/api/v1/room/commands',json=body);assert again.json()==response
        assert (await peers[0][0].get('/api/v1/room/state')).json()['data']['me']['balance']=='800'
        def stats(values):
            ordered=sorted(values);return dict(medianMs=round(statistics.median(values),2),p95Ms=round(ordered[int((len(ordered)-1)*.95)],2),maxMs=round(max(values),2))
        result=dict(version=VERSION,clients=N,operations=N*4,successful=N*4,balancesConverged=True,idempotency=True,finance=stats(latencies),health=stats(health),roundDurationMs=[round(x,2) for x in rounds],operationsPerSecond=round(N*4/(sum(rounds)/1000),2),receivedFrames=frame_count)
        (ART/('concurrency-'+VERSION+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2))
        for client,ws in peers:await ws.close();await client.aclose()
        await asyncio.gather(*tasks,return_exceptions=True)
if __name__=='__main__':asyncio.run(main())
