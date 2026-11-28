"""Real-user v1.3 density regression checks: no scrolling, simultaneous chip requests and folded reveal."""
import asyncio,json,time,uuid,threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx
import run_upgrade as q
from playwright.sync_api import sync_playwright
from websockets.sync.client import connect
BASE=q.BASE
ART=Path(__file__).resolve().parents[2]/'artifacts'/'v1.3'/'density'
ART.mkdir(parents=True,exist_ok=True);q.ART=ART
sizes=[(1440,900),(1024,768),(390,844),(844,390)]
report=[]

def available():
    try:return httpx.get(BASE+'/health/ready',timeout=2).status_code==200
    except httpx.HTTPError:return False

def capture(page,name,count):
    st=q.state(page);hand=st.get('hand') or {}
    page.wait_for_timeout(max(0,max(hand.get('dealUntil',0),hand.get('boardUntil',0))-time.time())*1000+50)
    for w,h in sizes:
        page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(250)
        # The entire page AND its table must fit without a scroll container.
        dimensions=page.evaluate('''()=>({w:innerWidth,h:innerHeight,sw:document.documentElement.scrollWidth,sh:document.documentElement.scrollHeight})''')
        assert dimensions['sw']<=w+1 and dimensions['sh']<=h+1,dimensions
        pane=page.locator('.table-viewport').bounding_box();board=page.locator('.board').bounding_box()
        assert pane['height']>0
        assert board['x']>=pane['x']-1 and board['x']+board['width']<=pane['x']+pane['width']+1,(w,h,pane,board)
        assert board['y']>=pane['y']-1 and board['y']+board['height']<=pane['y']+pane['height']+1,(w,h,pane,board)
        seats=page.locator('.fit-seat').evaluate_all('(els)=>els.map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}})')
        assert len(seats)==count,(count,len(seats))
        for i,a in enumerate(seats):
            assert a['x']>=pane['x']-1 and a['x']+a['w']<=pane['x']+pane['width']+1,(w,h,a,pane)
            assert a['y']>=pane['y']-1 and a['y']+a['h']<=pane['y']+pane['height']+1,(w,h,a,pane)
            for b in seats[i+1:]:assert not(a['x']<b['x']+b['w']-.5 and a['x']+a['w']>b['x']+.5 and a['y']<b['y']+b['h']-.5 and a['y']+a['h']>b['y']+.5),('overlap',w,h,a,b)
        for label in ['弃牌','确认加注','确认下注','确认全下']:
            button=page.get_by_role('button',name=label,exact=True)
            if button.count():
                r=button.bounding_box();assert r['y']>=0 and r['y']+r['height']<=h+1 and r['x']+r['width']<=w+1,(w,h,label,r)
        assert page.locator('.round-bet').count()==count
        assert page.locator('.action-dock .card').count()==0
        # After dealing, no hole card crosses its own seat or obscures the status row.
        if page.locator('.fit-seat .fit-hole .card').count():
            for seat in page.locator('.fit-seat').all():
                box=seat.bounding_box()
                for card in seat.locator('.fit-hole .card').all():
                    cb=card.bounding_box()
                    assert cb['x']>=box['x']-1 and cb['x']+cb['width']<=box['x']+box['width']+1,(w,h,box,cb)
                    assert cb['y']>=box['y']-1 and cb['y']+cb['height']<=box['y']+box['height']+1,(w,h,box,cb)

        q.screenshot(page,f'{name}-{w}x{h}',w,h)
    page.set_viewport_size({'width':1440,'height':900})

async def simultaneous(records,command,amount):
    async with httpx.AsyncClient(base_url=BASE,timeout=20) as client:
        return await asyncio.gather(*[client.post('/api/v1/room/commands',headers=record['headers'],json=dict(requestId=str(uuid.uuid4()),command=command,expectedVersion=-100,expectedBalanceVersion=record['state']['me']['balanceVersion'],connectionEpoch=record['state']['me']['connectionEpoch'],payload={'amount':amount})) for record in records])

def run_simultaneous(records,command,amount):
    with ThreadPoolExecutor(max_workers=1) as pool:return pool.submit(lambda:asyncio.run(simultaneous(records,command,amount))).result()

def main():
    q.wait_until(available,30);errors=[];extra=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=q.CHROME,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        contexts=[browser.new_context(viewport={'width':1440,'height':900}) for _ in range(4)];pages=[c.new_page() for c in contexts]
        for page in pages:page.on('pageerror',lambda e:errors.append(str(e)))
        admin,a,b,viewer=pages
        q.signin(admin,'test_admin','BootstrapTest!987');admin.get_by_label('原密码',exact=True).fill('BootstrapTest!987');admin.get_by_label('新密码（8～128位）').fill('ViewportAdmin!987');admin.get_by_role('button',name='保存新密码').click();q.connected(admin);q.close_buy(admin)
        for name in ['a','bb','viewer']:q.call(admin,'/admin/users','POST',dict(username=name,password='ViewportPlayer!987',nickname='好友'+name))
        config=q.call(admin,'/admin/room');cfg=config['config'];cfg.update(actionTimeoutSeconds=120,readyTimeoutSeconds=60,startCountdownSeconds=1,resultDisplaySeconds=3)
        q.call(admin,'/admin/room/config','PATCH',dict(config=cfg,expectedVersion=config['version']))
        q.call(admin,'/admin/room/pause','POST',{})
        for page,name in [(a,'a'),(b,'bb'),(viewer,'viewer')]:q.signin(page,name,'ViewportPlayer!987');q.connected(page);q.close_buy(page)
        def records():
            return [dict(headers={'Origin':BASE,'Cookie':'; '.join(c['name']+'='+c['value'] for c in page.context.cookies()),'X-CSRF-Token':q.call(page,'/auth/me')['csrfToken']},state=q.state(page)) for page in pages]
        results=run_simultaneous(records(),'BUY_IN','1000')
        assert all(r.status_code==200 for r in results),[r.text for r in results]
        for page in pages:page.wait_for_function('()=>document.querySelector(".app").dataset.selfBalance==="1000"')
        results=run_simultaneous(records(),'REDUCE_CHIPS','50')
        assert all(r.status_code==200 for r in results),[r.text for r in results]
        for page in pages:page.wait_for_function('()=>document.querySelector(".app").dataset.selfBalance==="950"')
        report.append('四个独立浏览器账号同时补码、同时减码，使用过期整桌版本全部成功，UI通过WebSocket更新，无刷新')
        for i,page in enumerate(pages[:3]):q.cmd(page,'TAKE_SEAT',{'seatNo':i+1});q.cmd(page,'READY')
        capture(admin,'waiting-3',3)
        q.call(admin,'/admin/room/resume','POST',{});q.wait_until(lambda:q.state(admin)['phase']=='PLAYING');q.call(admin,'/admin/room/pause','POST',{})
        assert q.state(admin)['hand']['actor']==q.state(admin)['me']['id']
        capture(admin,'playing-3-controls',3)
        players={q.state(page)['me']['id']:page for page in pages[:3]}
        q.cmd(admin,'ACT',{'action':'RAISE_TO','targetTotal':'30'})
        q.wait_ui(a)
        assert a.locator('.fit-seat[data-seat="1"] .round-bet b').inner_text()=='30'
        q.screenshot(a,'large-round-bets')
        while q.state(admin)['phase']=='PLAYING':
            hand=q.state(admin)['hand'];q.cmd(players[hand['actor']],'ACT',{'action':'FOLD'})
        hand=q.state(admin)['hand'];folded=[u for u,p in hand['players'].items() if p['folded']]
        folded_page=players[folded[0]];other=players[folded[1]]
        q.wait_ui(folded_page);assert q.state(folded_page)['hand']['canShowCards']
        assert q.state(other)['hand']['players'][folded[0]]['hole']==[None,None]
        folded_page.get_by_role('button',name='亮出手牌',exact=True).click()
        q.wait_until(lambda:q.state(other)['hand']['players'][folded[0]]['revealed'])
        assert None not in q.state(other)['hand']['players'][folded[0]]['hole']
        assert not q.state(folded_page)['hand']['players'][folded[1]]['revealed']
        assert None not in q.call(other,'/room/hands/'+hand['id'])['players'][folded[0]]['hole']
        q.screenshot(folded_page,'folded-player-revealed')
        report.append('弃牌玩家在本手结束后自行亮牌，同步到他人和历史；未选择亮牌者仍隐藏')
        q.wait_until(lambda:q.state(admin)['phase']=='WAITING')
        for seat in range(4,13):
            name='fit'+str(seat);q.call(admin,'/admin/users','POST',dict(username=name,nickname=str(seat)+'号朋友',password='FitPlayer!987'))
            client=httpx.Client(base_url=BASE,headers={'Origin':BASE});res=client.post('/api/v1/auth/login',json=dict(username=name,password='FitPlayer!987')).json();csrf=res['data']['csrfToken']
            ws=connect(BASE.replace('http','ws')+'/ws/room',origin=BASE,additional_headers={'Cookie':'; '.join(k+'='+v for k,v in client.cookies.items())});json.loads(ws.recv());threading.Thread(target=q.keep_socket,args=(ws,),daemon=True).start();extra.append((ws,client))
            for command,payload in [('BUY_IN',{'amount':'1000'}),('TAKE_SEAT',{'seatNo':seat}),('READY',{})]:
                st=client.get('/api/v1/room/state').json()['data'];res=client.post('/api/v1/room/commands',headers={'X-CSRF-Token':csrf},json=dict(requestId=str(uuid.uuid4()),command=command,expectedVersion=st['version'],expectedBalanceVersion=st['me']['balanceVersion'],connectionEpoch=st['me']['connectionEpoch'],payload=payload)).json();assert res['ok'],res
            if seat in (6,9,12):q.wait_ui(admin);capture(admin,'waiting-'+str(seat),seat)
        q.call(admin,'/admin/room/resume','POST',{});q.wait_until(lambda:q.state(admin)['phase']=='PLAYING');q.call(admin,'/admin/room/pause','POST',{})
        hand=q.state(admin)['hand'];actor=hand['actor'];seat=hand['players'][actor]['seat'];assert seat>=4
        viewer.context.clear_cookies();q.signin(viewer,'fit'+str(seat),'FitPlayer!987');q.connected(viewer);capture(viewer,'playing-12-controls',12)
        report.append('3/6/9/12真实玩家，1440×900、1024×768、390×844及844×390均一屏完整显示，无页面滚动、座位越界或重叠；公共牌和操作按钮可见')
        assert not errors,errors
        (ART/'browser-report.json').write_text(json.dumps(dict(passed=report,pageErrors=errors),ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
        for ws,client in extra:ws.close();client.close()
        browser.close()
if __name__=='__main__':
    try:main()
    except Exception:
        (ART/'partial-report.json').write_text(json.dumps(dict(passed=report),ensure_ascii=False,indent=2));raise
