"""Real browser QA against disposable server. See docs/testing.md."""
import json,os,time,uuid,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
import httpx
from websockets.sync.client import connect
BASE=os.getenv('E2E_URL','http://127.0.0.1:18000')
ART=Path(__file__).resolve().parents[2]/'artifacts'/'upgrade';ART.mkdir(exist_ok=True,parents=True)
CHROME=os.environ['CHROME_PATH']
report=[];errors=[]

def wait_until(fn,timeout=12):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        value=fn()
        if value:return value
        time.sleep(.1)
    raise AssertionError('condition timed out')

def call(page,path,method='GET',data=None):
    headers={'Origin':BASE}
    if method!='GET':
        me=page.request.get(BASE+'/api/v1/auth/me').json();headers['X-CSRF-Token']=me['data']['csrfToken']
    r=page.request.fetch(BASE+'/api/v1'+path,method=method,data=data,headers=headers)
    d=r.json();assert d.get('ok'),(r.status,path,d)
    return d['data']

def state(page):return call(page,'/room/state')
def cmd(page,name,payload=None):
    s=state(page);p=payload or {}
    if name=='ACT':
        page.wait_for_timeout(max(0,s['hand'].get('actionStartsAt',0)-time.time())*1000+30)
        s=state(page);p={**p,'turnToken':s['hand']['turnToken']}
    call(page,'/room/commands','POST',dict(requestId=str(uuid.uuid4()),command=name,expectedVersion=s['version'],connectionEpoch=s['me']['connectionEpoch'],handId=s['hand']['id'] if s['hand'] else None,payload=p))

def signin(page,name,pw):
    page.goto(BASE);page.get_by_label('用户名',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(pw);page.get_by_role('button',name='登录并进入牌桌').click()

def connected(page):page.wait_for_selector('.connection:not(.offline)',state='attached')
def wait_ui(page):
    version=state(page)['version']
    page.wait_for_function('(v)=>Number(document.querySelector(".app")?.dataset.roomVersion)>=v',arg=version)

def close_buy(page):
    if page.get_by_role('dialog',name='补充虚拟筹码').count():page.get_by_role('button',name='暂不买入，继续观战').click()

def screenshot(page,name,w=1440,h=900):
    page.set_viewport_size({'width':w,'height':h});page.screenshot(path=str(ART/(name+'.png')),full_page=True,animations='disabled')

def keep_socket(ws):
    try:
        while True:
            d=json.loads(ws.recv())
            if d['type']=='PING':ws.send(json.dumps({'type':'PONG'}))
    except Exception:pass

def main():
    extra=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=CHROME,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        contexts=[browser.new_context(viewport={'width':1440,'height':900}) for _ in range(4)]
        pages=[c.new_page() for c in contexts]
        for page in pages:page.on('pageerror',lambda e:errors.append(str(e)))
        admin,a,b,viewer=pages
        signin(admin,'test_admin','BootstrapTest!987');admin.get_by_role('heading',name='设置你的新密码').wait_for()
        admin.get_by_label('原密码',exact=True).fill('BootstrapTest!987');admin.get_by_label('新密码（8～128位）').fill('BrowserAdmin!987');admin.get_by_role('button',name='保存新密码').click();connected(admin);close_buy(admin)
        management=contexts[0].new_page();management.goto(BASE+'/admin');management.get_by_role('heading',name='牌桌管理').wait_for()
        for username,nickname in [('a','好友 A'),('bb','好友 B'),('viewer','观战朋友')]:
            management.get_by_role('button',name='＋ 创建玩家').click();dialog=management.get_by_role('dialog',name='创建玩家账号')
            dialog.get_by_label('用户名',exact=True).fill(username);dialog.get_by_label('昵称',exact=True).fill(nickname);dialog.get_by_label('初始密码',exact=True).fill('PlayerTest!987');dialog.get_by_role('button',name='创建账号',exact=True).click();dialog.wait_for(state='hidden')
        report.append('管理员通过浏览器首次改密、创建三名普通账号通过')
        cfg=call(management,'/admin/room');config=cfg['config'];config.update(actionTimeoutSeconds=120,readyTimeoutSeconds=60,startCountdownSeconds=1,resultDisplaySeconds=8)
        call(management,'/admin/room/config','PATCH',{'config':config,'expectedVersion':cfg['version']})
        for page,name in [(a,'a'),(b,'bb'),(viewer,'viewer')]:signin(page,name,'PlayerTest!987');connected(page);close_buy(page)
        for amount in ['1000','0']:
            management.get_by_role('button',name='统一设置所有人筹码',exact=True).click()
            dialog=management.get_by_role('dialog',name='统一设置所有人筹码')
            dialog.get_by_label('统一余额',exact=True).fill(amount)
            assert dialog.locator('.bulk-preview>div').count()==4
            if amount=='1000':screenshot(management,'bulk-set-preview')
            dialog.get_by_role('button',name='确认统一设置',exact=False).click();dialog.wait_for(state='hidden')
            assert all(u['balance']==amount for u in call(management,'/admin/users'))
        # Individual adjustment permits an empty reason; short usernames were created using the real form.
        row=management.locator('tbody tr').filter(has_text='观战朋友')
        row.get_by_role('button',name='筹码',exact=True).click()
        dialog=management.get_by_role('dialog',name='调整筹码')
        dialog.get_by_role('combobox').select_option('SET')
        dialog.get_by_label('筹码数量',exact=True).fill('500')
        assert dialog.get_by_label('调整原因（选填）').get_attribute('required') is None
        dialog.get_by_role('button',name='确认修改',exact=True).click();dialog.wait_for(state='hidden')
        wait_ui(viewer);viewer.get_by_role('button',name='− 减码',exact=True).click()
        dialog=viewer.get_by_role('dialog',name='减少自己的筹码');dialog.get_by_label('减少数量',exact=True).fill('125')
        screenshot(viewer,'reduce-chips-preview');dialog.get_by_role('button',name='确认减码',exact=True).click();dialog.wait_for(state='hidden')
        assert state(viewer)['me']['balance']=='375'
        assert all(state(page)['me']['balance']=='0' for page in pages[:3])
        assert viewer.get_by_role('button',name='展开牌局动态').get_attribute('aria-expanded')=='false'
        viewer.get_by_role('button',name='展开牌局动态').click()
        assert viewer.locator('#activity-content').is_visible()
        assert abs(viewer.locator('.activity-sidebar').bounding_box()['x']+viewer.locator('.activity-sidebar').bounding_box()['width']-1440)<2
        screenshot(viewer,'right-sidebar-expanded');viewer.get_by_role('button',name='收起牌局动态').click()
        report.append('1/2字符用户名、空原因改码、全部账号统一设码、自行减码、右侧动态默认收起及展开通过')
        for i,(page,n) in enumerate(zip(pages[:3],[200,400,600])):
            wait_ui(page)
            page.get_by_role('button',name='＋ 补码',exact=True).click();page.get_by_label('买入数量',exact=True).fill(str(n));page.get_by_role('button',name='确认买入',exact=True).click();page.get_by_role('dialog').wait_for(state='hidden')
            wait_ui(page)
            if page.locator('.empty-seat').count():page.locator('.empty-seat').get_by_role('button',name=f'＋ {i+1} 号空座',exact=True).click()
            else:
                page.locator('.free-seats').click();page.get_by_role('dialog',name='选择一个空座').get_by_role('button',name=f'{i+1} 号位',exact=True).click()
            wait_until(lambda:any(x['userId']==state(page)['me']['id'] for x in state(page)['seats']))
        for page in pages[:3]:
            wait_ui(page);page.get_by_role('button',name='准备 ',exact=False).first.click()
            wait_until(lambda:any(x['ready'] and x['userId']==state(page)['me']['id'] for x in state(page)['seats']))
        wait_until(lambda:state(admin)['phase']=='PLAYING')
        s=state(admin);uid=s['me']['id'];h=s['hand']
        assert h['actor']==uid
        assert all(q['hole']==[None,None] for u,q in h['players'].items() if u!=uid)
        assert all(q['hole']==[None,None] for q in state(viewer)['hand']['players'].values())
        # Network-level visibility evidence contains only authorized snapshots.
        (ART/'visibility.json').write_text(json.dumps({'player':h,'spectator':state(viewer)['hand']},ensure_ascii=False,indent=2))
        call(management,'/admin/room/pause','POST',{})
        wait_ui(admin)
        initial_seconds=int(admin.locator('.action-area [role=progressbar]').get_attribute('aria-valuenow'))
        admin.wait_for_timeout(1300)
        assert int(admin.locator('.action-area [role=progressbar]').get_attribute('aria-valuenow'))<initial_seconds
        for w,h in [(1440,900),(1024,768),(390,844)]:
            admin.set_viewport_size({'width':w,'height':h});wait_ui(admin)
            admin.locator('.your-turn-banner').wait_for()
            assert admin.locator('.action-area [role=progressbar]').is_visible()
            assert admin.get_by_role('button',name='弃牌',exact=True).bounding_box()['height']>=48
            assert admin.locator('.my-hand .card').first.bounding_box()['width']>=(40 if w==390 else 50)
            assert admin.locator('.seat.self .seat-own-cards .card').count()==2
            assert admin.locator('.seat.self .seat-own-cards .card').first.bounding_box()['width']>=58
            assert admin.locator('.action-dock').bounding_box()['x']>=0
            assert admin.locator('.action-dock').bounding_box()['width']<=w
            assert admin.get_by_role('button',name='确认加注',exact=True).bounding_box()['y']+admin.get_by_role('button',name='确认加注',exact=True).bounding_box()['height']<=h
            screenshot(admin,f'large-controls-turn-{w}',w,h)
        admin.set_viewport_size({'width':1440,'height':900})
        report.append('自己的头像旁大手牌、放大下注按钮、醒目回合提示、实时倒计时条及三个尺寸底部操作可见通过')
        admin.get_by_label('本轮下注总额').fill('30');admin.get_by_role('button',name='确认加注',exact=True).click()
        a.get_by_role('button',name='跟注 ',exact=False).click();b.get_by_role('button',name='弃牌',exact=True).click()
        players={state(page)['me']['id']:page for page in pages[:3]}
        while state(admin)['phase']=='PLAYING':
            s=state(admin);page=players[s['hand']['actor']];own=state(page);l=own['hand']['legalActions']
            cmd(page,'ACT',{'action':'CHECK' if 'CHECK' in l['actions'] else 'CALL'})
        s=state(admin);assert s['phase']=='RESULT' and sum(int(x['balance']) for x in s['seats'])==1200
        screenshot(admin,'three-player-result');report.append('四个独立浏览器上下文：买入、入座、准备、加注、跟注、弃牌、结算及网络手牌过滤通过')
        wait_until(lambda:state(admin)['phase']=='WAITING')
        assert all(x['ready'] for x in state(admin)['seats'])
        report.append('结算后在线玩家自动准备通过')
        # A hand ending with all opponents folding offers voluntary disclosure only to the winner.
        call(management,'/admin/room/resume','POST',{});wait_until(lambda:state(admin)['phase']=='PLAYING')
        call(management,'/admin/room/pause','POST',{})
        while state(admin)['phase']=='PLAYING':
            hand=state(admin)['hand'];cmd(players[hand['actor']],'ACT',{'action':'FOLD'})
        hand=state(admin)['hand'];winner=next(uid for uid,p in hand['players'].items() if not p['folded'])
        winner_page=players[winner];loser_page=next(page for uid,page in players.items() if uid!=winner)
        wait_ui(winner_page)
        assert state(loser_page)['hand']['players'][winner]['hole']==[None,None]
        assert not loser_page.get_by_role('button',name='亮出手牌',exact=True).count()
        screenshot(winner_page,'winner-choose-reveal')
        winner_page.get_by_role('button',name='亮出手牌',exact=True).click()
        wait_until(lambda:state(loser_page)['hand']['players'][winner]['revealed'])
        assert None not in state(loser_page)['hand']['players'][winner]['hole']
        assert None not in call(loser_page,'/room/hands/'+hand['id'])['players'][winner]['hole']
        report.append('其他人全部弃牌后仅赢家有亮牌按钮，自愿亮牌同步到其他玩家和历史通过')
        wait_until(lambda:state(admin)['phase']=='WAITING')
        # Exact stacks in second hand, multiple eligible layers and uncalled refund.
        us=call(management,'/admin/users')
        for name,n in [('test_admin',200),('a',400),('bb',600)]:
            u=next(x for x in us if x['username']==name)
            call(management,'/admin/users/'+u['id']+'/chips','POST',dict(mode='SET',amount=str(n),reason='浏览器边池验收',requestId=str(uuid.uuid4()),expectedBalanceVersion=u['balanceVersion']))
        call(management,'/admin/room/resume','POST',{});wait_until(lambda:state(admin)['phase']=='PLAYING')
        call(management,'/admin/room/pause','POST',{})
        while state(admin)['phase']=='PLAYING':
            s=state(admin)
            if s['hand']['status']=='VOTING':
                cmd(admin,'VOTE_RUNS',{'count':1})
                wait_until(lambda:state(admin)['phase']=='RESULT',24)
                break
            page=players[s['hand']['actor']];cmd(page,'ACT',{'action':'ALL_IN'})
        s=state(admin);h=s['hand'];assert [int(x['amount']) for x in h['pots']]==[600,400],h
        assert sorted(int(x['refund']) for x in h['players'].values())==[0,0,200]
        assert sum(int(x['stack']) for x in h['players'].values())==1200 and h['pot']=='0'
        screenshot(viewer,'side-pots-result');report.append('固定牌序全下：主池600、边池400、未跟注退款200，原子结算通过')
        wait_until(lambda:state(admin)['phase']=='WAITING')
        # Re-enter, spectator intent and real ready expiry.
        cmd(b,'SPECTATE');assert not any(x['userId']==state(b)['me']['id'] for x in state(b)['seats'])
        cmd(b,'LEAVE_ROOM');b.get_by_role('heading',name='已退出房间').wait_for();b.reload();b.get_by_role('heading',name='已退出房间').wait_for();b.get_by_role('button',name='重新进入房间',exact=True).click();connected(b)
        assert state(b)['me']['inRoom'];report.append('持续观战、明确退出持久化、刷新与重新进入通过')
        # Set short ready timer through admin. No game is running.
        cfg=call(management,'/admin/room');config=cfg['config'];config['readyTimeoutSeconds']=5
        call(management,'/admin/room/config','PATCH',{'config':config,'expectedVersion':cfg['version']})
        cmd(viewer,'TAKE_SEAT',{'seatNo':4})
        wait_until(lambda:all(x['userId']!=state(viewer)['me']['id'] for x in state(viewer)['seats']),9)
        report.append('真实服务端未准备超时自动释放座位通过')
        # Refill and prepare three seats for server-authoritative action timeout.
        cfg=call(management,'/admin/room');config=cfg['config'];config.update(readyTimeoutSeconds=60,actionTimeoutSeconds=10)
        call(management,'/admin/room/config','PATCH',{'config':config,'expectedVersion':cfg['version']})
        for i,page in enumerate(pages[:3]):
            us=call(management,'/admin/users');u=next(x for x in us if x['id']==state(page)['me']['id'])
            call(management,'/admin/users/'+u['id']+'/chips','POST',dict(mode='SET',amount='1000',reason='超时测试',requestId=str(uuid.uuid4()),expectedBalanceVersion=u['balanceVersion']))
            if not any(x['userId']==u['id'] for x in state(page)['seats']):cmd(page,'TAKE_SEAT',{'seatNo':i+1})
            cmd(page,'READY')
        call(management,'/admin/room/resume','POST',{});wait_until(lambda:state(admin)['phase']=='PLAYING');call(management,'/admin/room/pause','POST',{})
        s=state(admin);actor=s['hand']['actor'];token=s['hand']['turnToken'];deadline=s['hand']['actionDeadline']
        wait_until(lambda:state(admin)['hand']['turnToken']!=token,14)
        assert state(admin)['hand']['players'][actor]['folded']
        report.append('真实行动截止超时自动弃牌通过（测试环境10秒，生产默认30秒）')
        while state(admin)['phase']=='PLAYING':
            s=state(admin);cmd(players[s['hand']['actor']],'ACT',{'action':'FOLD'})
        wait_until(lambda:state(admin)['phase']=='WAITING')
        # Twelve real online players, live layouts at every required count.
        for i,page in enumerate(pages[:3]):
            if not any(x['userId']==state(page)['me']['id'] for x in state(page)['seats']):cmd(page,'TAKE_SEAT',{'seatNo':i+1})
            if not next(x for x in state(page)['seats'] if x['userId']==state(page)['me']['id'])['ready']:cmd(page,'READY')
        for w,h in [(1440,900),(1024,768),(390,844)]:screenshot(viewer,f'layout-3-{w}',w,h)
        for seat in range(4,13):
            name='layout_'+str(seat)
            call(management,'/admin/users','POST',{'username':name,'nickname':str(seat)+'号朋友','password':'LayoutTest!987'})
            client=httpx.Client(base_url=BASE,headers={'Origin':BASE});res=client.post('/api/v1/auth/login',json={'username':name,'password':'LayoutTest!987'}).json();csrf=res['data']['csrfToken']
            ws=connect(BASE.replace('http','ws')+'/ws/room',origin=BASE,additional_headers={'Cookie':'; '.join(k+'='+v for k,v in client.cookies.items())})
            json.loads(ws.recv());threading.Thread(target=keep_socket,args=(ws,),daemon=True).start();extra.append((ws,client))
            def rawcmd(name,payload):
                s=client.get('/api/v1/room/state').json()['data'];res=client.post('/api/v1/room/commands',headers={'X-CSRF-Token':csrf},json=dict(requestId=str(uuid.uuid4()),command=name,expectedVersion=s['version'],connectionEpoch=s['me']['connectionEpoch'],payload=payload)).json();assert res['ok'],res
            rawcmd('BUY_IN',{'amount':'1000'});rawcmd('TAKE_SEAT',{'seatNo':seat});rawcmd('READY',{})
            if seat in (6,9,12):
                for w,h in [(1440,900),(1024,768),(390,844)]:screenshot(viewer,f'layout-{seat}-{w}',w,h)
        # Actual 12-player hand for frozen card layout / public payload validation.
        call(management,'/admin/room/resume','POST',{});wait_until(lambda:state(admin)['phase']=='PLAYING')
        call(management,'/admin/room/pause','POST',{})
        assert len(state(viewer)['hand']['players'])==12
        for w,h in [(1440,900),(1024,768),(390,844)]:
            screenshot(viewer,f'twelve-playing-{w}',w,h)
            # No seats overlap one another. Mobile table intentionally scrolls.
            boxes=viewer.locator('.seat').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}})')
            for i,x in enumerate(boxes):
                for y in boxes[i+1:]:assert not(x['x']<y['x']+y['w'] and x['x']+x['w']>y['x'] and x['y']<y['y']+y['h'] and x['y']+x['h']>y['y']),('overlap',w,x,y)
            assert viewer.locator('.action-dock').bounding_box()['y']<h
        report.append('3/6/9/12真人座位和1440×900、1024×768、390×844截图通过；12人真实发牌，无座位重叠')
        assert not errors,errors
        (ART/'browser-report.json').write_text(json.dumps({'passed':report,'pageErrors':errors},ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False,indent=2))
        for ws,client in extra:ws.close();client.close()
        browser.close()
if __name__=='__main__':
    try:main()
    except Exception:
        (ART/'browser-partial.json').write_text(json.dumps({'passed':report,'errors':errors},ensure_ascii=False,indent=2));raise
