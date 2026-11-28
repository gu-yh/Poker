"""Destructive fault injection only against private throwaway containers."""
import os,time,json,uuid,subprocess,threading,hashlib
from pathlib import Path
import httpx
from websockets.sync.client import connect
APP='friends-holdem-fault-app';DB='friends-holdem-fault-db';BASE='http://127.0.0.1:18001'
ROOT=Path(__file__).resolve().parents[2]
report=[]
def docker(*args):
    return subprocess.run(['docker',*args],check=True,capture_output=True,text=True).stdout.strip()
def wait(fn,timeout=50):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            v=fn()
            if v:return v
        except (httpx.TransportError,KeyError,json.JSONDecodeError):pass
        time.sleep(.25)
    raise AssertionError('condition timed out')
def snap():return json.loads(docker('exec',DB,'psql','-U','holdem','-d','holdem','-tAc','SELECT snapshot::text FROM room WHERE id=1'))
def balances():return docker('exec',DB,'psql','-U','holdem','-d','holdem','-tAc',"SELECT normalized_username||':'||balance::text FROM users ORDER BY normalized_username")
def ledger_count():return docker('exec',DB,'psql','-U','holdem','-d','holdem','-tAc','SELECT count(*) FROM ledger_entries')
def ready():return httpx.get(BASE+'/health/ready',timeout=2).status_code==200
class Player:
    def __init__(self,name,pw):
        self.client=httpx.Client(base_url=BASE,headers={'Origin':BASE},timeout=10)
        self.csrf=self.client.post('/api/v1/auth/login',json=dict(username=name,password=pw)).json()['data']['csrfToken'];self.ws=None
    def call(self,path,method='GET',data=None):
        r=self.client.request(method,'/api/v1'+path,headers={'X-CSRF-Token':self.csrf},json=data);d=r.json();assert d.get('ok'),(r.status_code,d);return d['data']
    def connect(self):
        self.ws=connect(BASE.replace('http','ws')+'/ws/room',origin=BASE,additional_headers={'Cookie':'; '.join(k+'='+v for k,v in self.client.cookies.items())})
        first=json.loads(self.ws.recv());assert first['type']=='SNAPSHOT'
        def loop(ws):
            try:
                while True:
                    d=json.loads(ws.recv())
                    if d['type']=='PING':ws.send(json.dumps({'type':'PONG'}))
            except Exception:pass
        threading.Thread(target=loop,args=(self.ws,),daemon=True).start()
    def state(self):return self.call('/room/state')
    def cmd(self,name,payload=None):
        s=self.state();p=payload or {}
        if name=='ACT':p={**p,'turnToken':s['hand']['turnToken']}
        return self.call('/room/commands','POST',dict(requestId=str(uuid.uuid4()),command=name,expectedVersion=s['version'],connectionEpoch=s['me']['connectionEpoch'],handId=s['hand']['id'] if s['hand'] else None,payload=p))

def main():
    password=os.environ['FAULT_DB_PASSWORD'];secret=os.environ['FAULT_SESSION_SECRET']
    docker('run','-d','--name',DB,'--network','friends-holdem_default','-e','POSTGRES_USER=holdem','-e','POSTGRES_DB=holdem','-e','POSTGRES_PASSWORD='+password,'postgres:17.6-bookworm')
    wait(lambda:subprocess.run(['docker','exec',DB,'pg_isready','-U','holdem'],capture_output=True).returncode==0,30)
    # Secrets passed to docker through environment, never printed.
    env=os.environ.copy();env['DATABASE_URL']='postgresql+psycopg://holdem:'+password+'@'+DB+':5432/holdem';env['SESSION_SECRET']=secret
    subprocess.run(['docker','run','-d','--name',APP,'--network','friends-holdem_default','-p','127.0.0.1:18001:8000','-v',str(ROOT/'backend')+':/srv/backend','-e','DATABASE_URL','-e','SESSION_SECRET','-e','BOOTSTRAP_ADMIN_USERNAME=test_admin','-e','BOOTSTRAP_ADMIN_PASSWORD=BootstrapTest!987','friends-holdem:1.4.0'],env=env,check=True,capture_output=True)
    wait(ready,40)
    admin=Player('test_admin','BootstrapTest!987');d=admin.call('/auth/change-password','POST',dict(oldPassword='BootstrapTest!987',newPassword='RecoveryAdmin!987'));admin.csrf=d['csrfToken']
    # Rotation creates new Cookie: httpx updates automatically.
    for n in ['recover_a','recover_b']:admin.call('/admin/users','POST',dict(username=n,nickname=n,password='RecoveryPlayer!987'))
    players=[admin,Player('recover_a','RecoveryPlayer!987'),Player('recover_b','RecoveryPlayer!987')]
    cfg=admin.call('/admin/room');c=cfg['config'];c.update(actionTimeoutSeconds=10,readyTimeoutSeconds=60,resultDisplaySeconds=3,startCountdownSeconds=1)
    admin.call('/admin/room/config','PATCH',{'config':c,'expectedVersion':cfg['version']})
    for i,p in enumerate(players):p.connect();p.cmd('BUY_IN',{'amount':'1000'});p.cmd('TAKE_SEAT',{'seatNo':i+1});p.cmd('READY')
    wait(lambda:admin.state()['phase']=='PLAYING',8);admin.call('/admin/room/pause','POST',{})
    ids={p.state()['me']['id']:p for p in players}
    def crash(label):
        before=snap();b=balances();count=ledger_count();h=before['hand']
        docker('kill','--signal','KILL',APP);docker('start',APP);wait(ready,30)
        after=snap();ah=after['hand']
        assert ah['id']==h['id'] and ah['deck']==h['deck'] and ah['cursor']==h['cursor'] and ah['board']==h['board']
        assert balances()==b and ledger_count()==count
        assert ah['pot']==h['pot'] and [(u,p['committed']) for u,p in ah['players'].items()]==[(u,p['committed']) for u,p in h['players'].items()]
        for p in players:p.connect()
        # The recovery window is real and blocks attempted writes.
        ps=admin.state();body=dict(requestId=str(uuid.uuid4()),command='SPECTATE',expectedVersion=ps['version'],connectionEpoch=ps['me']['connectionEpoch'],payload={})
        response=admin.client.post('/api/v1/room/commands',headers={'X-CSRF-Token':admin.csrf},json=body)
        assert response.status_code==503 and response.json()['error']['code']=='ROOM_RECOVERING'
        if ah['status'] not in ('SETTLED','VOID'):
            assert 35<=ah['actionDeadline']-time.time()<=40
        wait(lambda:admin.state()['recoveryUntil']==0,35)
        report.append(label+'：相同handId/牌序/游标/底池/余额/账本，30秒重连窗口及行动截止恢复通过')
    crash('扣盲后SIGKILL')
    s=admin.state();ids[s['hand']['actor']].cmd('ACT',{'action':'RAISE_TO','targetTotal':'30'})
    crash('下注提交后SIGKILL')
    while admin.state()['hand']['status']=='PREFLOP':
        s=admin.state();p=ids[s['hand']['actor']];l=p.state()['hand']['legalActions'];p.cmd('ACT',{'action':'CALL' if 'CALL' in l['actions'] else 'CHECK'})
    assert admin.state()['hand']['status']=='FLOP';crash('翻牌后SIGKILL')
    # Fault only test PostgreSQL; production DB is separate and stays available.
    before=snap();before_bal=balances();count=ledger_count();docker('stop','-t','1',DB)
    time.sleep(1)
    try:
        resp=admin.client.post('/api/v1/room/commands',headers={'X-CSRF-Token':admin.csrf},json={'requestId':str(uuid.uuid4()),'command':'SPECTATE','expectedVersion':before['version'],'connectionEpoch':0,'payload':{}})
        assert resp.status_code==503,resp.text
    except httpx.TransportError:pass
    docker('start',DB);wait(ready,45)
    after=snap();assert after['hand']['id']==before['hand']['id'] and after['hand']['deck']==before['hand']['deck'] and balances()==before_bal and ledger_count()==count
    # Sockets can reconnect with a new epoch after recovery.
    for p in players:
        try:p.ws.close()
        except Exception:pass
        p.connect()
    wait(lambda:admin.state()['recoveryUntil']==0,35)
    report.append('独立数据库断开：写请求503，重连后只加载已提交状态，筹码与账本不变通过')
    # Reach RIVER while preserving legal choices, then crash immediately before final settlement command.
    while admin.state()['hand']['status']!='RIVER':
        s=admin.state();p=ids[s['hand']['actor']];l=p.state()['hand']['legalActions'];p.cmd('ACT',{'action':'CHECK' if 'CHECK' in l['actions'] else 'CALL'})
    crash('河牌结算前SIGKILL')
    while admin.state()['phase']=='PLAYING':
        s=admin.state();p=ids[s['hand']['actor']];l=p.state()['hand']['legalActions'];p.cmd('ACT',{'action':'CHECK' if 'CHECK' in l['actions'] else 'CALL'})
    assert admin.state()['phase']=='RESULT';crash('派奖提交后SIGKILL')
    wait(lambda:admin.state()['phase']=='WAITING',10)
    docker('stop','-t','2',APP)
    # CLI and non-split ownership; only this disposable service is stopped.
    env=os.environ.copy();env['DATABASE_URL']='postgresql+psycopg://holdem:'+password+'@'+DB+':5432/holdem';env['SESSION_SECRET']=secret
    out=subprocess.run(['docker','run','--rm','--network','friends-holdem_default','-v',str(ROOT/'backend')+':/srv/backend','-e','DATABASE_URL','-e','SESSION_SECRET','friends-holdem:1.4.0','python','-m','app.cli','check-ledger'],env=env,capture_output=True,text=True,check=True)
    assert '校验通过' in out.stdout
    report.append('恢复后完整双分录账本、账户、余额及托管CLI校验通过')
    (ROOT/'artifacts'/'recovery-report.json').write_text(json.dumps({'passed':report},ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    for p in players:
        try:p.ws.close()
        except Exception:pass
        p.client.close()
    docker('rm','-f','-v',APP,DB)
if __name__=='__main__':main()
