"""Run only against a disposable PostgreSQL database (TEST_DATABASE=1)."""
import os
import time
import uuid
import copy
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,text,func

pytestmark=pytest.mark.skipif(os.getenv('TEST_DATABASE')!='1',reason='requires disposable database')

@pytest.fixture(scope='module')
def env():
    from app.main import app,DB
    from app.db import User,Room
    with TestClient(app,base_url='http://testserver') as c:
        yield c,DB

def request(c,method,path,csrf=None,**kw):
    headers={'Origin':'http://testserver'}
    if csrf: headers['X-CSRF-Token']=csrf
    return c.request(method,'/api/v1'+path,headers=headers,**kw)

def login(c,name,pw):
    r=request(c,'POST','/auth/login',json={'username':name,'password':pw})
    assert r.status_code==200,r.text
    return r.json()['data']['csrfToken']

def command(c,csrf,state,name,payload=None,rid=None,**extra):
    if name=='ACT':time.sleep(max(0,state['hand'].get('actionStartsAt',0)-time.time()+.02))
    body=dict(requestId=rid or str(uuid.uuid4()),command=name,expectedVersion=state['version'],connectionEpoch=state['me']['connectionEpoch'],handId=state['hand']['id'] if state['hand'] else None,payload=payload or {})
    body.update(extra)
    return request(c,'POST','/room/commands',csrf,json=body),body

def state(c): return c.get('/api/v1/room/state').json()['data']

def keepalive(ws):
    # Test sockets must act like the real browser, including on slower hosts.
    import threading
    def consume():
        try:
            while True:
                msg=ws.receive_json()
                if msg['type']=='PING':ws.send_json({'type':'PONG'})
        except Exception:pass
    threading.Thread(target=consume,daemon=True).start()

def test_bootstrap_and_first_change(env):
    c,DB=env
    csrf=login(c,'TEST_ADMIN','BootstrapTest!987')
    assert c.get('/api/v1/admin/users').status_code==403
    r=request(c,'POST','/auth/change-password',csrf,json={'oldPassword':'BootstrapTest!987','newPassword':'TestAdmin!987'})
    assert r.status_code==200
    assert r.json()['data']['user']['mustChangePassword'] is False
    with DB() as db:
        from app.db import User
        admin=db.scalar(select(User).where(User.normalized_username=='test_admin'))
        assert admin.password_hash.startswith('$argon2id$') and admin.balance==0

def test_origin_csrf_role_limits_and_unknown_api(env):
    c,DB=env;csrf=login(c,'test_admin','TestAdmin!987')
    assert c.post('/api/v1/admin/users',json={}).status_code==403
    assert request(c,'POST','/admin/users',json={}).status_code==403
    assert c.get('/api/v1/no-such-api').status_code==404
    for i in range(10):
        assert request(c,'POST','/auth/login',json={'username':'invaliduser','password':'wrong'}).status_code==401
    assert request(c,'POST','/auth/login',json={'username':'invaliduser','password':'wrong'}).status_code==429
    for name in ['alice','bob','viewer']:
        r=request(c,'POST','/admin/users',csrf,json={'username':name,'nickname':'<script>alert(1)</sc' if name=='viewer' else name,'password':'TestPlayer!987'})
        assert r.status_code==200,r.text
    request(c,'POST','/auth/logout',csrf,json={})
    csrf=login(c,'alice','TestPlayer!987')
    assert c.get('/api/v1/admin/users').status_code==403
    for path,method in [('/admin/room','GET'),('/admin/ledger','GET'),('/admin/audit','GET'),('/admin/users','POST'),('/admin/room/pause','POST'),('/admin/room/config','PATCH'),('/admin/users/xxx/chips','POST')]:
        res=request(c,method,path,csrf,json={} if method!='GET' else None)
        # Some malformed payload validation can run before permission, but valid protected reads must reject.
        assert res.status_code in (403,422),res.text

def test_multiplayer_permissions_idempotency_and_restart_snapshot(env):
    from app.main import app
    from app.db import Room,User,Hand,Account,Ledger,Session
    from app.persistence import audit_ledger
    c,DB=env
    clients=[];sockets=[];tokens=[]
    from contextlib import ExitStack
    with ExitStack() as stack:
        import httpx
        class BrowserClient:
            def __init__(self): self.cookies=httpx.Cookies()
            def request(self,method,path,**kw):
                before=c.cookies;c.cookies=self.cookies
                try:
                    response=c.request(method,path,**kw);self.cookies=c.cookies
                    return response
                finally:c.cookies=before
            def get(self,path):return self.request('GET',path)
            def websocket_connect(self,path,headers):
                headers={**headers,'Cookie':'; '.join(k+'='+v for k,v in self.cookies.items())}
                return c.websocket_connect(path,headers=headers)
        for name in ['test_admin','alice','bob','viewer']:
            # New HTTP cookie jar without restarting application lifespan.
            cli=BrowserClient();clients.append(cli)
            csrf=login(cli,name,'TestAdmin!987' if name=='test_admin' else 'TestPlayer!987');tokens.append(csrf)
            ws=stack.enter_context(cli.websocket_connect('/ws/room',headers={'Origin':'http://testserver'}));sockets.append(ws)
            assert ws.receive_json()['type']=='SNAPSHOT';keepalive(ws)
        admin=clients[0];acsrf=tokens[0]
        for i,cli in enumerate(clients[:3]):
            st=state(cli);r,body=command(cli,tokens[i],st,'BUY_IN',{'amount':str([200,400,600][i])})
            if i==0: original_buy,receipt=body,r.json()
            assert r.status_code==200,r.text
            for _ in range(3):
                retry=request(cli,'POST','/room/commands',tokens[i],json=body)
                assert retry.json()==r.json()
            bad=copy.deepcopy(body);bad['payload']['amount']='300'
            assert request(cli,'POST','/room/commands',tokens[i],json=bad).json()['error']['code']=='IDEMPOTENCY_CONFLICT'
            st=state(cli);r,_=command(cli,tokens[i],st,'TAKE_SEAT',{'seatNo':i+1});assert r.status_code==200,r.text
        st=state(clients[3]);r,_=command(clients[3],tokens[3],st,'TAKE_SEAT',{'seatNo':1});assert r.json()['error']['code']=='SEAT_TAKEN'
        # Configure minimum test timers through real admin endpoint.
        conf=admin.get('/api/v1/admin/room').json()['data'];config=conf['config'];config.update(startCountdownSeconds=1,resultDisplaySeconds=3)
        r=request(admin,'PATCH','/admin/room/config',acsrf,json={'config':config,'expectedVersion':conf['version']});assert r.status_code==200,r.text
        for i,cli in enumerate(clients[:3]):
            st=state(cli);r,_=command(cli,tokens[i],st,'READY');assert r.status_code==200,r.text
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            st=state(admin)
            if st['phase']=='PLAYING':break
            time.sleep(.1)
        assert st['phase']=='PLAYING'
        hid=st['hand']['id'];uid=st['me']['id']
        assert all(p['hole']==[None,None] for u,p in st['hand']['players'].items() if u!=uid)
        vs=state(clients[3]);assert all(p['hole']==[None,None] for p in vs['hand']['players'].values())
        assert clients[3].get('/api/v1/me/ledger').json()['data'] == []
        assert all('holeCards' not in row for row in admin.get('/api/v1/admin/ledger').json()['data'])
        # Mid-hand buy-ins/adjustments and out-of-turn commands cannot move chips.
        r,_=command(admin,acsrf,st,'BUY_IN',{'amount':'200'});assert r.json()['error']['code']=='HAND_IN_PROGRESS'
        userlist=admin.get('/api/v1/admin/users').json()['data'];target=next(u for u in userlist if u['username']=='alice')
        r=request(admin,'POST','/admin/users/'+target['id']+'/chips',acsrf,json={'mode':'ADD','amount':'200','reason':'test','requestId':str(uuid.uuid4()),'expectedBalanceVersion':target['balanceVersion']})
        assert r.json()['error']['code']=='HAND_IN_PROGRESS'
        # Reset password revokes viewer HTTP and websocket.
        viewer=next(u for u in userlist if u['username']=='viewer')
        r=request(admin,'POST','/admin/users/'+viewer['id']+'/reset-password',acsrf,json={'password':'NewViewer!987'});assert r.status_code==200
        assert clients[3].get('/api/v1/room/state').status_code==401
        # New table connection takes over without exposing opponents.
        oldstate=state(admin)
        ws2=stack.enter_context(admin.websocket_connect('/ws/room',headers={'Origin':'http://testserver'}));msg=ws2.receive_json();assert msg['payload']['me']['connectionEpoch']>oldstate['me']['connectionEpoch']
        assert request(admin,'POST','/room/commands',acsrf,json=original_buy).json()==receipt
        assert state(admin)['me']['balance']==oldstate['me']['balance']
        r,_=command(admin,acsrf,oldstate,'SPECTATE');assert r.json()['error']['code']=='STALE_CONNECTION'
        st=state(admin);r,_=command(admin,acsrf,st,'SPECTATE');assert r.status_code==200
        st=state(admin);assert all(p['hole']==[None,None] for u,p in st['hand']['players'].items() if u!=uid)
        # Check immutable history filtering and persisted private recovery data.
        detail=admin.get('/api/v1/room/hands/'+hid).json()['data']
        assert 'deck' not in detail and detail['players'][target['id']]['hole']==[None,None]
        with DB() as db:
            h=db.get(Hand,hid).snapshot
            assert len(h['deck'])==52 and h['cursor']==6
            assert db.get(Room,1).snapshot['hand']['deck']==h['deck']
            audit_ledger(db)
        # Complete hand through valid actions, including all-in and showdown.
        ids={state(cli)['me']['id']:i for i,cli in enumerate(clients[:3])}
        for _ in range(100):
            st=state(admin)
            if st['phase']=='RESULT':break
            if st['hand']['status']=='VOTING':
                vote,_=command(admin,acsrf,st,'VOTE_RUNS',{'count':1})
                assert vote.status_code==200,vote.text
                continue
            if st['hand']['status']=='RUNOUT':
                time.sleep(.35)
                continue
            i=ids[st['hand']['actor']];cli=clients[i];own=state(cli);l=own['hand']['legalActions']
            a='ALL_IN' if 'ALL_IN' in l['actions'] else 'CALL' if 'CALL' in l['actions'] else 'CHECK'
            payload={'action':a,'turnToken':own['hand']['turnToken']}
            r,body=command(cli,tokens[i],own,'ACT',payload);assert r.status_code==200,r.text
            assert request(cli,'POST','/room/commands',tokens[i],json=body).json()==r.json()
        assert st['phase']=='RESULT' and st['hand']['pot']=='0'
        for player_id, index in ids.items():
            cli = clients[index]
            entries = cli.get('/api/v1/me/ledger').json()['data']
            played = [entry for entry in entries if entry['handId'] == hid]
            assert played and all(entry['userId'] == player_id and entry['handSequence'] == st['sequence']
                                  and entry['holeCards'] == h['players'][player_id]['hole'] for entry in played)
            buy_in = next(entry for entry in entries if entry['type'] == 'BUY_IN')
            assert buy_in['handId'] is None and buy_in['holeCards'] is None and buy_in['handSequence'] is None
            older = cli.get('/api/v1/me/ledger?beforeId='+str(entries[0]['id'])).json()['data']
            assert older == entries[1:]
        with DB() as db:audit_ledger(db)
        # Viewer can be disabled/deleted, and deleted username never reused.
        request(admin,'PATCH','/admin/users/'+viewer['id'],acsrf,json={'disabled':True})
        assert request(clients[3],'POST','/auth/login',json={'username':'viewer','password':'NewViewer!987'}).status_code==401
        assert request(admin,'DELETE','/admin/users/'+viewer['id'],acsrf).status_code==200
        assert request(admin,'POST','/admin/users',acsrf,json={'username':'viewer','password':'Another!987'}).status_code==409
        # Protected bootstrap admin.
        assert request(admin,'DELETE','/admin/users/'+uid,acsrf).status_code==403
        assert request(admin,'PATCH','/admin/users/'+uid,acsrf,json={'disabled':True}).status_code==403

def test_short_usernames_optional_reason_batch_reduction_and_voluntary_reveal(env):
    from app.main import app
    from app.db import User,Ledger
    from app.persistence import audit_ledger
    from contextlib import ExitStack
    import httpx
    c,DB=env;csrf=login(c,'test_admin','TestAdmin!987')
    request(c,'POST','/admin/room/pause',csrf,json={})
    # Previous scenario retains offline seats for 60 seconds; release them through admin APIs.
    for u in c.get('/api/v1/admin/users').json()['data']:
        if u['seat'] and u['role']!='admin':
            assert request(c,'PATCH','/admin/users/'+u['id'],csrf,json={'disabled':True}).status_code==200
            assert request(c,'PATCH','/admin/users/'+u['id'],csrf,json={'disabled':False}).status_code==200
    for name in ['x','xy']:
        res=request(c,'POST','/admin/users',csrf,json={'username':name,'password':'ShortName!987'})
        assert res.status_code==200,res.text
        u=res.json()['data']
        res=request(c,'POST','/admin/users/'+u['id']+'/chips',csrf,json={'mode':'SET','amount':'750','requestId':str(uuid.uuid4()),'expectedBalanceVersion':u['balanceVersion']})
        assert res.status_code==200,res.text
    assert request(c,'POST','/admin/users',csrf,json={'username':'','password':'ShortName!987'}).status_code==422
    before=c.get('/api/v1/admin/chips/bulk-preview').json()['data']
    expected={u['id']:u['balanceVersion'] for u in before['users']}
    body=dict(amount='1000',expectedBalances=expected,requestId=str(uuid.uuid4()))
    # A single stale account rejects the whole batch, including unchanged targets.
    broken=copy.deepcopy(body);broken['expectedBalances'][next(iter(expected))]+=1
    assert request(c,'POST','/admin/chips/bulk-set',csrf,json=broken).json()['error']['code']=='BALANCE_CONFLICT'
    assert c.get('/api/v1/admin/chips/bulk-preview').json()['data']['users']==before['users']
    res=request(c,'POST','/admin/chips/bulk-set',csrf,json=body)
    assert res.status_code==200,res.text
    assert all(u['balance']=='1000' for u in c.get('/api/v1/admin/chips/bulk-preview').json()['data']['users'])
    with DB() as db:count=db.scalar(select(func.count()).select_from(Ledger))
    assert request(c,'POST','/admin/chips/bulk-set',csrf,json=body).json()==res.json()
    with DB() as db:assert db.scalar(select(func.count()).select_from(Ledger))==count
    changed=copy.deepcopy(body);changed['amount']='999'
    assert request(c,'POST','/admin/chips/bulk-set',csrf,json=changed).json()['error']['code']=='IDEMPOTENCY_CONFLICT'
    class Browser:
        def __init__(self):self.cookies=httpx.Cookies()
        def request(self,method,path,**kw):
            prior=c.cookies;c.cookies=self.cookies
            try:response=c.request(method,path,**kw);self.cookies=c.cookies;return response
            finally:c.cookies=prior
        def get(self,path):return self.request('GET',path)
        def socket(self):return c.websocket_connect('/ws/room',headers={'Origin':'http://testserver','Cookie':'; '.join(k+'='+v for k,v in self.cookies.items())})
    with ExitStack() as stack:
        clients=[Browser() for _ in range(3)];tokens=[]
        for cli,name,pw in zip(clients,['test_admin','x','xy'],['TestAdmin!987','ShortName!987','ShortName!987']):
            tokens.append(login(cli,name,pw));ws=stack.enter_context(cli.socket());assert ws.receive_json()['type']=='SNAPSHOT';keepalive(ws)
            res,_=command(cli,tokens[-1],state(cli),'SPECTATE');assert res.status_code==200
        admin,x,y=clients;ats,xts,yts=tokens
        assert x.get('/api/v1/admin/chips/bulk-preview').status_code==403
        assert request(x,'POST','/admin/chips/bulk-set',xts,json=body).status_code==403
        admin_id=state(admin)['me']['id'];xs=state(x)
        res,reduce=command(x,xts,xs,'REDUCE_CHIPS',{'amount':'125','userId':admin_id})
        assert res.status_code==200,res.text
        assert state(x)['me']['balance']=='875' and state(admin)['me']['balance']=='1000'
        assert request(x,'POST','/room/commands',xts,json=reduce).json()==res.json()
        assert state(x)['me']['balance']=='875'
        for amount in ['0','-1','1.5','1e2','876']:
            res,_=command(x,xts,state(x),'REDUCE_CHIPS',{'amount':amount});assert res.status_code==422,res.text
        res,_=command(x,xts,state(x),'TAKE_SEAT',{'seatNo':1});assert res.status_code==200
        res,_=command(x,xts,state(x),'READY');assert res.status_code==200
        res,_=command(x,xts,state(x),'REDUCE_CHIPS',{'amount':'875'});assert res.status_code==200
        assert not next(s for s in state(x)['seats'] if s['userId']==state(x)['me']['id'])['ready']
        res,_=command(x,xts,state(x),'BUY_IN',{'amount':'200'});assert res.status_code==200
        for cli,ts,seat in [(admin,ats,2),(y,yts,3)]:
            res,_=command(cli,ts,state(cli),'TAKE_SEAT',{'seatNo':seat});assert res.status_code==200,res.text
        for cli,ts in zip(clients,tokens):
            res,_=command(cli,ts,state(cli),'READY');assert res.status_code==200,res.text
        assert request(admin,'POST','/admin/room/resume',ats,json={}).status_code==200
        # The previous hand may still be displaying its showdown.
        end=time.monotonic()+20
        while state(admin)['phase']!='PLAYING' and time.monotonic()<end:time.sleep(.1)
        assert state(admin)['phase']=='PLAYING'
        request(admin,'POST','/admin/room/pause',ats,json={})
        preview=admin.get('/api/v1/admin/chips/bulk-preview').json()['data'];assert preview['handInProgress']
        active_body=dict(amount='500',expectedBalances={u['id']:u['balanceVersion'] for u in preview['users']},requestId=str(uuid.uuid4()))
        assert request(admin,'POST','/admin/chips/bulk-set',ats,json=active_body).json()['error']['code']=='HAND_IN_PROGRESS'
        res,_=command(admin,ats,state(admin),'REDUCE_CHIPS',{'amount':'1'});assert res.json()['error']['code']=='HAND_IN_PROGRESS'
        ids={state(cli)['me']['id']:(cli,ts) for cli,ts in zip(clients,tokens)}
        while state(admin)['phase']=='PLAYING':
            actor=state(admin)['hand']['actor'];cli,ts=ids[actor];st=state(cli)
            res,_=command(cli,ts,st,'ACT',{'action':'FOLD','turnToken':st['hand']['turnToken']});assert res.status_code==200,res.text
            if state(admin)['phase']=='PLAYING':
                folded=state(cli)
                original=int(folded['me']['balance'])
                res,buy=command(cli,ts,folded,'BUY_IN',{'amount':'200'},expectedBalanceVersion=folded['me']['balanceVersion'])
                assert res.status_code==200,res.text
                assert request(cli,'POST','/room/commands',ts,json=buy).json()==res.json()
                after=state(cli)
                assert int(after['me']['balance'])==original+200
                assert after['hand']['players'][actor]['folded'] and after['hand']['players'][actor]['topUp']=='200'
                assert not after['hand']['legalActions']['actions']
                with DB() as db:audit_ledger(db)
        h=state(admin)['hand'];winner=next(uid for uid,p in h['players'].items() if not p['folded']);winner_cli,ts=ids[winner]
        loser=next(uid for uid in ids if uid!=winner);loser_cli,lts=ids[loser]
        assert state(loser_cli)['hand']['players'][winner]['hole']==[None,None]
        res,_=command(loser_cli,lts,state(loser_cli),'SHOW_CARDS');assert res.status_code==200,res.text
        st=state(winner_cli);before_chips={u:p['stack'] for u,p in st['hand']['players'].items()}
        res,show=command(winner_cli,ts,st,'show_cards',handId='wrong-hand');assert res.json()['error']['code']=='STALE_HAND'
        res,show=command(winner_cli,ts,state(winner_cli),'SHOW_CARDS');assert res.status_code==200,res.text
        assert request(winner_cli,'POST','/room/commands',ts,json=show).json()==res.json()
        exposed=state(loser_cli)['hand'];assert None not in exposed['players'][winner]['hole']
        assert {u:p['stack'] for u,p in exposed['players'].items()}==before_chips
        assert None not in winner_cli.get('/api/v1/room/hands/'+h['id']).json()['data']['players'][loser]['hole']
        assert None not in loser_cli.get('/api/v1/room/hands/'+h['id']).json()['data']['players'][winner]['hole']
        with DB() as db:audit_ledger(db)

def test_concurrent_balances_use_own_versions_and_worker_threads(env,monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    import app.main as server
    from contextlib import ExitStack
    from app.persistence import audit_ledger
    from app.db import Ledger
    c,DB=env
    admin_csrf=login(c,'test_admin','TestAdmin!987')
    request(c,'POST','/admin/room/pause',admin_csrf,json={})
    records=[]
    with ExitStack() as stack:
        for i in range(3):
            assert request(c,'POST','/admin/users',admin_csrf,json={'username':'parallel'+str(i),'password':'Parallel!987'}).status_code==200
        for i in range(3):
            name='parallel'+str(i)
            csrf=login(c,name,'Parallel!987');cookie='holdem_session='+c.cookies.get('holdem_session')
            headers={'Origin':'http://testserver','Cookie':cookie,'X-CSRF-Token':csrf}
            ws=stack.enter_context(c.websocket_connect('/ws/room',headers=headers));assert ws.receive_json()['type']=='SNAPSHOT';keepalive(ws)
            records.append(headers)
        # All callers deliberately submit the same old whole-room version.
        states=[c.get('/api/v1/room/state',headers=h).json()['data'] for h in records]
        barrier=threading.Barrier(3);workers=set();original=server.balance_transaction
        def concurrent(*args):
            workers.add(threading.get_ident());barrier.wait(timeout=8)
            return original(*args)
        monkeypatch.setattr(server,'balance_transaction',concurrent)
        def submit(item):
            i,h,st=item
            return c.post('/api/v1/room/commands',headers=h,json=dict(requestId=str(uuid.uuid4()),command='BUY_IN',expectedVersion=-100,expectedBalanceVersion=st['me']['balanceVersion'],connectionEpoch=st['me']['connectionEpoch'],payload={'amount':'500'}))
        with ThreadPoolExecutor(max_workers=3) as pool:responses=list(pool.map(submit,[(i,h,s) for i,(h,s) in enumerate(zip(records,states))]))
        assert len(workers)==3
        assert all(r.status_code==200 for r in responses),[r.text for r in responses]
        monkeypatch.setattr(server,'balance_transaction',original)
        states=[c.get('/api/v1/room/state',headers=h).json()['data'] for h in records]
        assert all(s['me']['balance']=='500' for s in states)
        bodies=[dict(requestId=str(uuid.uuid4()),command='REDUCE_CHIPS',expectedVersion=-100,expectedBalanceVersion=st['me']['balanceVersion'],connectionEpoch=st['me']['connectionEpoch'],payload={'amount':'100'}) for st in states]
        with ThreadPoolExecutor(max_workers=3) as pool:reduced=list(pool.map(lambda item:c.post('/api/v1/room/commands',headers=item[0],json=item[1]),zip(records,bodies)))
        assert all(r.status_code==200 for r in reduced),[r.text for r in reduced]
        assert all(c.get('/api/v1/room/state',headers=h).json()['data']['me']['balance']=='400' for h in records)
        # Duplicate concurrent delivery still debits exactly once.
        st=c.get('/api/v1/room/state',headers=records[0]).json()['data'];body=dict(requestId=str(uuid.uuid4()),command='REDUCE_CHIPS',expectedVersion=0,expectedBalanceVersion=st['me']['balanceVersion'],connectionEpoch=st['me']['connectionEpoch'],payload={'amount':'10'})
        with ThreadPoolExecutor(max_workers=2) as pool:dupes=list(pool.map(lambda _:c.post('/api/v1/room/commands',headers=records[0],json=body),range(2)))
        assert dupes[0].json()==dupes[1].json() and dupes[0].status_code==200
        assert c.get('/api/v1/room/state',headers=records[0]).json()['data']['me']['balance']=='390'
        body['requestId']=str(uuid.uuid4())
        assert c.post('/api/v1/room/commands',headers=records[0],json=body).json()['error']['code']=='BALANCE_CONFLICT'
        with DB() as db:audit_ledger(db)
        # A stalled recipient must never hold committed finance responses open.
        import asyncio
        entered=threading.Event();release=threading.Event();deliver=server.deliver_frame
        async def slow_recipient(ws,msg):
            entered.set()
            await asyncio.to_thread(release.wait,5)
            await deliver(ws,msg)
        monkeypatch.setattr(server,'deliver_frame',slow_recipient)
        st=c.get('/api/v1/room/state',headers=records[0]).json()['data']
        body=dict(requestId=str(uuid.uuid4()),command='REDUCE_CHIPS',expectedVersion=-100,expectedBalanceVersion=st['me']['balanceVersion'],connectionEpoch=st['me']['connectionEpoch'],payload={'amount':'1'})
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                response=pool.submit(lambda:c.post('/api/v1/room/commands',headers=records[0],json=body))
                assert entered.wait(3)
                assert response.result(timeout=1).status_code==200, 'finance response waited for a slow websocket'
        finally:release.set()

def test_profit_is_game_only_reset_is_idempotent_and_next_hand_accumulates(env):
    from app.db import User,Room,Hand,Ledger,Account
    from app.persistence import load,save,move,audit_ledger
    from app import game
    c,DB=env;csrf=login(c,'test_admin','TestAdmin!987')
    rid=str(uuid.uuid4());body={'requestId':rid}
    balances={u['id']:u['balance'] for u in c.get('/api/v1/admin/users').json()['data']}
    res=request(c,'POST','/admin/profits/reset',csrf,json=body);assert res.status_code==200,res.text
    assert all(u['profit']=='0' for u in c.get('/api/v1/admin/users').json()['data'])
    assert balances=={u['id']:u['balance'] for u in c.get('/api/v1/admin/users').json()['data']}
    with DB.begin() as db:
        users=list(db.scalars(select(User).where(User.deleted==False).order_by(User.created_at).limit(2)))
        row,r=load(db)
        assert not game.active(r)
        for u in users:move(db,u.id,500-u.balance,'system','ADMIN_ADJUST',reason='profit fixture')
        fresh=game.new_room();fresh['paused']=True
        fresh['sequence']=(db.scalar(select(func.max(Hand.sequence_no))) or 0)+1
        h=game.start_hand([(u.id,i+1,500) for i,u in enumerate(users)],1,fresh['config'],time.time())
        fresh.update(phase='PLAYING',hand=h)
        save(db,row,fresh)
        ids=[u.id for u in users]
    # Reset while the hand is active: already accrued P&L clears; full result is next counted.
    reset=dict(requestId=str(uuid.uuid4()),confirmation='重置牌桌',expectedVersion=state(c)['version'])
    assert request(c,'POST','/admin/room/reset',csrf,json=reset).json()['error']['code']=='HAND_IN_PROGRESS'
    active_reset={'requestId':str(uuid.uuid4())}
    assert request(c,'POST','/admin/profits/reset',csrf,json=active_reset).status_code==200
    with DB.begin() as db:
        row,r=load(db);h=r['hand']
        assert all(db.get(User,uid).profit==0 for uid in ids)
        game.act(h,ids[0],'RAISE_TO','20',time.time()+2)
        game.act(h,ids[1],'FOLD',None,time.time()+2)
        r.update(phase='RESULT',deadline=time.time()+300);save(db,row,r)
    with DB.begin() as db:
        row,r=load(db)
        assert [db.get(User,uid).profit for uid in ids]==[10,-10]
        # A reveal/repeated save/finance action must not apply settlement a second time.
        game.reveal_player(r['hand'],ids[1]);save(db,row,r)
        move(db,ids[0],200,'system','BUY_IN',reason='not profit');save(db,row,r)
    assert request(c,'POST','/admin/profits/reset',csrf,json=active_reset).status_code==200
    with DB() as db:
        assert [db.get(User,uid).profit for uid in ids]==[10,-10], 'retry must not reset profits earned after original reset'
        audit_ledger(db)
    assert request(c,'POST','/admin/profits/reset',csrf,json={'requestId':str(uuid.uuid4())}).status_code==200
    with DB.begin() as db:
        row,r=load(db);save(db,row,r)
        assert all(u.profit==0 for u in db.scalars(select(User)))
        audit_ledger(db)
    csrf=login(c,'parallel0','Parallel!987')
    assert request(c,'POST','/admin/profits/reset',csrf,json={'requestId':str(uuid.uuid4())}).status_code==403

def test_avatar_history_and_table_reset(env):
    import base64
    from app.db import User,Hand,Action,Ledger,Audit
    from app.persistence import audit_ledger,load,save
    from app import game,room
    client,db_factory=env
    path='/admin/room/reset'
    csrf=login(client,'parallel0','Parallel!987')
    assert request(client,'POST',path,csrf,json={}).status_code==403
    assert request(client,'PUT','/me/avatar',csrf,json={'avatar':'invalid'}).status_code==422
    pixels=base64.b64encode(bytes(96*96*4)).decode()
    assert request(client,'PUT','/me/avatar',csrf,json={'avatar':pixels}).status_code==200
    player=state(client)['me']
    image_path='/api/v1/avatars/'+player['id']+'/'+player['avatar']
    assert client.get(image_path).content.startswith(b'\x89PNG')
    assert request(client,'PUT','/me/avatar',csrf,json={'avatar':'🐼'}).status_code==200
    assert client.get(image_path).status_code==404
    csrf=login(client,'test_admin','TestAdmin!987')
    mine=client.get('/api/v1/room/hands?mine=true').json()['data']
    assert mine
    number=mine[0]['sequence']
    assert client.get(f'/api/v1/room/hands?sequence={number}').json()['data']==mine[:1]
    ranks=client.get('/api/v1/room/standings?days=7').json()['data']
    assert ranks and all('hole' not in entry and 'username' not in entry for entry in ranks)
    def balances(db):
        return sorted(db.execute(select(User.id,User.balance,User.profit,User.avatar)).all())
    with db_factory() as db:
        before=balances(db)
        count=db.scalar(select(func.count()).select_from(Ledger))
    body=dict(requestId=str(uuid.uuid4()),expectedVersion=state(client)['version'])
    assert request(client,'POST',path,csrf,json=body).status_code==422
    body['confirmation']='重置牌桌'
    stale={**body,'expectedVersion':0}
    assert request(client,'POST',path,csrf,json=stale).status_code==409
    result=request(client,'POST',path,csrf,json=body)
    assert result.status_code==200 and result.json()['data']['deletedHands']>0
    assert client.get('/api/v1/room/hands/'+mine[0]['id']).status_code==404
    assert client.get('/api/v1/room/standings').json()['data']==[]
    assert state(client)['sequence']==0 and not state(client)['seats']
    assert all(entry['holeCards'] is None for entry in client.get('/api/v1/me/ledger').json()['data'])
    with db_factory.begin() as db:
        assert before==balances(db)
        assert db.scalar(select(func.count()).select_from(Ledger))==count
        assert db.scalar(select(Action.id).limit(1)) is None
        assert db.scalar(select(Hand.id).limit(1)) is None
        audit_ledger(db)
        row,table=load(db)
        table['paused']=False
        users={user.id:user for user in db.scalars(select(User).where(User.balance>=10,User.deleted==False,User.disabled==False).limit(2))}
        assert len(users)==2
        now=time.time()
        for seat,uid in enumerate(users,1):
            room.member(table,uid,now).update(online=True)
            room.command(table,users,uid,'TAKE_SEAT',dict(seatNo=seat),now)
            room.command(table,users,uid,'READY',{},now)
        room.tick(table,users,table['deadline'])
        room.command(table,users,table['hand']['actor'],'ACT',dict(action='FOLD'),now+6)
        save(db,row,table)
    assert request(client,'POST',path,csrf,json=body).json()==result.json()
    assert client.get('/api/v1/room/hands').json()['data'][0]['sequence']==1
    with db_factory() as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.operation=='RESET_TABLE'))==1
        audit_ledger(db)
