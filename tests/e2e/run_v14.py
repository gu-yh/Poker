"""Real browser acceptance for fixed seats and stable controls on a disposable DB."""
import json,time,threading,uuid
from pathlib import Path
import httpx
from websockets.sync.client import connect
from playwright.sync_api import sync_playwright
import run_upgrade as q
BASE=q.BASE
ART=Path(__file__).resolve().parents[2]/'artifacts'/'v1.4';ART.mkdir(parents=True,exist_ok=True);q.ART=ART
SIZES=[(1440,900),(1024,768),(390,844),(844,390),(320,568)]
report=[];errors=[];measurements=[];panels={}

def rects(page):
    return page.evaluate('''()=>{
      const rect=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}};
      return {stage:rect(document.querySelector('.table-viewport')),panel:rect(document.querySelector('.stable-dock')),centre:rect(document.querySelector('.table-center')),rail:rect(document.querySelector('.activity-toggle')),controls:Object.fromEntries(['.actions','.actions>button:first-child','.amount-input','.shortcuts','.clock-slot'].filter(s=>document.querySelector(s)).map(s=>[s,rect(document.querySelector(s))])),seats:[...document.querySelectorAll('.fit-seat')].map(e=>({...rect(e),seat:Number(e.dataset.seat),occupied:!!e.dataset.userId,self:e.classList.contains('is-self')})),sw:document.documentElement.scrollWidth,sh:document.documentElement.scrollHeight,w:innerWidth,h:innerHeight};
    }''')

def overlap(a,b):return a['x']<b['x']+b['w']-.5 and a['x']+a['w']>b['x']+.5 and a['y']<b['y']+b['h']-.5 and a['y']+a['h']>b['y']+.5

def check(page,label,occupied,save=False,sizes=SIZES):
    q.wait_ui(page)
    st=q.state(page);hand=st.get('hand') or {}
    page.wait_for_timeout(max(0,max(hand.get('dealUntil',0),hand.get('boardUntil',0))-time.time())*1000+50)
    for w,h in sizes:
        page.set_viewport_size(dict(width=w,height=h));page.wait_for_timeout(180)
        m=rects(page);assert m['sw']<=w+1 and m['sh']<=h+1,(label,m)
        assert len(m['seats'])==12 and sum(x['occupied'] for x in m['seats'])==occupied,(label,m)
        stage=m['stage'];assert stage['h']>0
        for i,a in enumerate(m['seats']):
            assert a['x']>=stage['x']-1 and a['x']+a['w']<=stage['x']+stage['w']+1,(label,w,h,a,stage)
            assert a['y']>=stage['y']-1 and a['y']+a['h']<=stage['y']+stage['h']+1,(label,w,h,a,stage)
            assert not overlap(a,m['centre']),(label,w,h,'centre overlaps seat',a,m['centre'])
            assert not overlap(a,m['rail']),(label,w,h,'rail overlaps seat',a,m['rail'])
            for b in m['seats'][i+1:]:assert not overlap(a,b),(label,w,h,'seat overlap',a,b)
        own=next((s for s in m['seats'] if s['self']),None)
        if own:
            assert abs(own['x']+own['w']/2-w/2)<1,(label,'self not page-centred',own,w)
            assert abs(own['y']+own['h']-stage['y']-stage['h']+6)<1,(label,'self not at bottom',own,stage)
        assert page.locator('.fit-bank .seat-chip').count()==occupied
        assert page.locator('.action-dock .card').count()==page.locator('.best-five .card').count()
        assert not page.locator('.your-turn-banner').count()
        # All phases use precisely the same available table and control rectangles.
        geometry={**m['controls'],'panel':m['panel'],'stage':stage}
        key=(w,h)
        if key in panels:
            for name,box in geometry.items():
                for dim,v in box.items():assert abs(v-panels[key][name][dim])<.6,(label,key,name,dim,v,panels[key][name][dim])
        else:panels[key]=geometry
        for a in m['controls'].values():
            assert a['x']>=-1 and a['x']+a['w']<=w+1 and a['y']>=0 and a['y']+a['h']<=h+1,(label,w,h,a)
        # Cards stay within their own seat once the deal has finished.
        for seat in page.locator('.fit-seat:not(.vacant)').all():
            box=seat.bounding_box()
            for card in seat.locator('.fit-hole .card').all():
                r=card.bounding_box();assert r['x']>=box['x']-1 and r['x']+r['width']<=box['x']+box['width']+1 and r['y']>=box['y']-1 and r['y']+r['height']<=box['y']+box['height']+1,(label,w,h,box,r)
        measurements.append(dict(label=label,size=[w,h],self=own,panel=m['panel'],stage=stage))
        if save:q.screenshot(page,label+f'-{w}x{h}',w,h)
    page.set_viewport_size(dict(width=1440,height=900));page.wait_for_timeout(150)

def raw_command(client,csrf,name,payload):
    s=client.get('/api/v1/room/state').json()['data']
    result=client.post('/api/v1/room/commands',headers={'X-CSRF-Token':csrf},json=dict(requestId=str(uuid.uuid4()),command=name,expectedVersion=s['version'],expectedBalanceVersion=s['me']['balanceVersion'],connectionEpoch=s['me']['connectionEpoch'],payload=payload)).json();assert result['ok'],result

def main():
    def available():
        try:return httpx.get(BASE+'/health/ready',timeout=2).status_code==200
        except httpx.HTTPError:return False
    q.wait_until(available,30)
    extra=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=q.CHROME,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        contexts=[browser.new_context(viewport=dict(width=1440,height=900)) for _ in range(4)];admin,a,b,viewer=[c.new_page() for c in contexts]
        for page in [admin,a,b,viewer]:page.on('pageerror',lambda e:errors.append(str(e)))
        q.signin(admin,'test_admin','BootstrapTest!987');admin.get_by_label('原密码',exact=True).fill('BootstrapTest!987');admin.get_by_label('新密码（8～128位）').fill('V14Admin!987');admin.get_by_role('button',name='保存新密码').click();q.connected(admin);q.close_buy(admin)
        for name in ['a','b','viewer']:q.call(admin,'/admin/users','POST',dict(username=name,nickname='朋友'+name,password='V14Player!987'))
        room=q.call(admin,'/admin/room');cfg=room['config'];cfg.update(actionTimeoutSeconds=120,readyTimeoutSeconds=60,startCountdownSeconds=1,resultDisplaySeconds=3)
        q.call(admin,'/admin/room/config','PATCH',dict(config=cfg,expectedVersion=room['version']));q.call(admin,'/admin/room/pause','POST',{})
        for page,name in [(a,'a'),(b,'b'),(viewer,'viewer')]:q.signin(page,name,'V14Player!987');q.connected(page);q.close_buy(page)
        preview=q.call(admin,'/admin/chips/bulk-preview');q.call(admin,'/admin/chips/bulk-set','POST',dict(amount='1000',requestId=str(uuid.uuid4()),expectedBalances={u['id']:u['balanceVersion'] for u in preview['users']}))
        # Ready means the process is initialized; an actual recovery window may still run.
        q.wait_until(lambda:q.state(admin)['recoveryUntil']<=time.time(),45)
        check(viewer,'empty',0)
        q.wait_ui(viewer);before=rects(viewer)['seats']
        for page,seat,n in [(admin,1,1),(a,5,2),(b,9,3)]:
            q.cmd(page,'TAKE_SEAT',{'seatNo':seat});q.cmd(page,'READY')
            check(viewer,'observer-seated-'+str(n),n)
            after=rects(viewer)['seats']
            for x,y in zip(before,after):
                for k in ['seat','x','y','w','h']:assert abs(x[k]-y[k])<.6,(x,y)
            check(page,'self-seat-'+str(seat),n,save=seat==9)
        report.append('0/1/2/3人入座时始终保留12个固定座位，其他观众的座位位置不变；1/5/9号位各自视角始终在页面底部正中')
        check(admin,'ready',3)
        q.call(admin,'/admin/room/resume','POST',{});q.wait_until(lambda:q.state(admin)['phase']=='PLAYING');q.call(admin,'/admin/room/pause','POST',{})
        q.wait_until(lambda:time.time()>q.state(admin)['hand']['actionStartsAt'])
        check(admin,'my-turn',3,save=True)
        assert admin.locator('.actions>button').first.is_enabled()
        assert a.locator('.actions>button').first.is_disabled()
        q.cmd(admin,'ACT',{'action':'CALL'})
        check(admin,'other-turn',3)
        assert admin.locator('.actions>button').first.is_disabled()
        q.cmd(a,'ACT',{'action':'CALL'});q.cmd(b,'ACT',{'action':'CHECK'})
        q.cmd(a,'ACT',{'action':'CHECK'});q.cmd(b,'ACT',{'action':'CHECK'})
        check(admin,'my-next-turn',3)
        q.cmd(admin,'ACT',{'action':'FOLD'});q.cmd(a,'ACT',{'action':'FOLD'})
        check(admin,'result-reveal',3)
        admin.get_by_role('button',name='亮出手牌',exact=True).click();check(admin,'result-revealed',3)
        q.wait_until(lambda:q.state(admin)['phase']=='WAITING');check(admin,'between-hands',3)
        report.append('准备、本人回合、他人回合、再次轮到本人、弃牌结算、亮牌和下一手之间，底部操作栏与牌桌尺寸及按钮位置完全一致，非本人回合按钮禁用，无浮动闪烁提示')
        for seat in [2,3,4,6,7,8,10,11,12]:
            name='seat'+str(seat);q.call(admin,'/admin/users','POST',dict(username=name,nickname=str(seat)+'号朋友',password='V14Player!987'))
            client=httpx.Client(base_url=BASE,headers={'Origin':BASE});res=client.post('/api/v1/auth/login',json=dict(username=name,password='V14Player!987')).json();csrf=res['data']['csrfToken']
            ws=connect(BASE.replace('http','ws')+'/ws/room',origin=BASE,additional_headers={'Cookie':'; '.join(k+'='+v for k,v in client.cookies.items())},close_timeout=1);json.loads(ws.recv());threading.Thread(target=q.keep_socket,args=(ws,),daemon=True).start();extra.append((ws,client))
            raw_command(client,csrf,'BUY_IN',{'amount':'1000'});raw_command(client,csrf,'TAKE_SEAT',{'seatNo':seat});raw_command(client,csrf,'READY',{})
            if seat in [4,8,12]:check(admin,'filled-'+str(len(q.state(admin)['seats'])),len(q.state(admin)['seats']),save=seat==12)
        q.call(admin,'/admin/room/resume','POST',{});q.wait_until(lambda:q.state(admin)['phase']=='PLAYING');q.call(admin,'/admin/room/pause','POST',{})
        check(a,'twelve-playing',12,save=True)
        viewer.context.clear_cookies();q.signin(viewer,'seat12','V14Player!987');q.connected(viewer);check(viewer,'self-seat-12',12)
        report.append('6/9/12人入座与12人真实牌局、12号位个人视角通过；五种尺寸下座位/手牌/公共牌/动态侧栏均无交叠或越界，页面无需滚动，每个玩家余额前均有筹码图标')
        assert not errors,errors
        (ART/'browser-report.json').write_text(json.dumps(dict(passed=report,pageErrors=errors),ensure_ascii=False,indent=2))
        (ART/'layout-measurements.json').write_text(json.dumps(measurements,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
        # Close peers concurrently so cleanup cannot wait one timeout per socket.
        def close_peer(record):
            ws,client=record
            try:ws.close()
            except Exception:pass
            client.close()
        closers=[threading.Thread(target=close_peer,args=(record,),daemon=True) for record in extra]
        for closer in closers:closer.start()
        for closer in closers:closer.join(timeout=2)
        browser.close()
if __name__=='__main__':
    try:main()
    except Exception:
        (ART/'partial-report.json').write_text(json.dumps(dict(passed=report,pageErrors=errors),ensure_ascii=False,indent=2));raise
