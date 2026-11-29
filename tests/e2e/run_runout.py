"""Full-table regression on a fresh disposable server. Uses the run_upgrade environment."""
import os
import time
from pathlib import Path
import uuid

from playwright.sync_api import sync_playwright

import run_upgrade as q


def main():
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=q.CHROME, args=['--no-sandbox'])
        pages = []
        for _ in range(4):
            context = browser.new_context(viewport={'width': 390, 'height': 844})
            context.grant_permissions(['notifications'], origin=q.BASE)
            context.add_init_script("""{
              if(!localStorage.getItem('table-notify')) localStorage.setItem('table-notify','off');
              window.notes=[];window.plays=0;window.forTestHidden=false;
              window.payoutFlights=[];
              const animate=Element.prototype.animate;
              Element.prototype.animate=function(frames,options){
                if(this.classList.contains('payout-flight')){
                  window.payoutFlights.push({seat:Number(this.dataset.seat),end:frames.at(-1).transform});
                }
                return animate.call(this,frames,options);
              };
              Object.defineProperty(document,'hidden',{get:()=>window.forTestHidden});
              document.hasFocus=()=>!window.forTestHidden;
              window.Notification=new Proxy(Notification,{construct(cls,args){
                const note=Reflect.construct(cls,args);window.notes.push(args[1].tag);return note;
              }});
              const start=AudioBufferSourceNode.prototype.start;
              AudioBufferSourceNode.prototype.start=function(...args){
                if(this.buffer) window.plays++;return start.apply(this,args);
              };
            }""")
            page = context.new_page()
            page.set_default_timeout(7000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            pages.append(page)
        admin, a, b, observer = pages
        q.signin(admin, 'test_admin', 'BootstrapTest!987')
        admin.get_by_label('原密码',exact=True).fill('BootstrapTest!987')
        admin.get_by_label('新密码（8～128位）').fill('BrowserRunout!987')
        admin.get_by_role('button',name='保存新密码').click()
        q.connected(admin)
        q.close_buy(admin)
        for page, name, nick in zip(pages[1:], ['run_a','run_b','observer'], ['小林','阿舟','观战席']):
            q.call(admin,'/admin/users','POST',dict(username=name,nickname=nick,password='RunoutPlayer!987'))
            q.signin(page,name,'RunoutPlayer!987')
            q.connected(page)
            q.close_buy(page)
        room=q.call(admin,'/admin/room')
        cfg=room['config']
        cfg.update(startCountdownSeconds=1, readyTimeoutSeconds=60, actionTimeoutSeconds=90, resultDisplaySeconds=12)
        q.call(admin,'/admin/room/config','PATCH',dict(config=cfg,expectedVersion=room['version']))
        q.call(admin,'/admin/room/pause','POST',{})
        balances=q.call(admin,'/admin/chips/bulk-preview')
        q.call(admin,'/admin/chips/bulk-set','POST',dict(amount='500',requestId=str(uuid.uuid4()),
               expectedBalances={u['id']:u['balanceVersion'] for u in balances['users']}))
        q.wait_until(lambda:q.state(admin)['recoveryUntil']<=time.time(),45)
        players={}
        for i,page in enumerate(pages[:3]):
            q.cmd(page,'TAKE_SEAT',{'seatNo':1+i*4})
            q.cmd(page,'READY')
            players[q.state(page)['me']['id']]=page
        # A user gesture unlocks Web Audio. The observer has no betting controls.
        observer.locator('.user-button').click()
        observer.get_by_role('button',name='牌桌音效 · 开').wait_for()
        observer.locator('.user-button').click()
        q.call(admin,'/admin/room/resume','POST',{})
        q.wait_until(lambda:q.state(admin)['phase']=='PLAYING')
        q.call(admin,'/admin/room/pause','POST',{})
        hand=q.state(observer)['hand']
        assert all(p['hole']==[None,None] for p in hand['players'].values())
        assert observer.locator('.fit-seat').count()==12
        observer.locator('.seat-detail-button').first.click()
        observer.get_by_role('dialog').wait_for()
        assert observer.get_by_role('dialog').get_by_label('隐藏手牌').count()==2
        observer.get_by_role('dialog').get_by_role('button').first.click()
        assert observer.evaluate('document.documentElement.scrollWidth<=innerWidth')
        folded=hand['actor']
        first=players[folded]
        first.locator('.turn-notice').wait_for()
        first.locator('.user-button').click()
        first.get_by_role('button',name='系统回合通知 · 关').click()
        first.get_by_role('button',name='系统回合通知 · 开').wait_for()
        first.locator('.user-button').click()
        capture=os.getenv('E2E_CAPTURE_DIR')
        if capture:
            first.screenshot(path=str(Path(capture)/'poker-turn-mobile.png'))
        assert '轮到你' in first.title() and not first.evaluate('window.notes.length')
        first.evaluate("window.forTestHidden=true; document.dispatchEvent(new Event('visibilitychange'))")
        first.wait_for_function('window.notes.length===1')
        first.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        assert first.evaluate('window.notes.length')==1
        first.evaluate("window.forTestHidden=false; document.dispatchEvent(new Event('visibilitychange'))")
        first.get_by_role('button',name='弃牌',exact=True).click()
        first.get_by_role('button',name='＋ 补码').click()
        first.get_by_label('买入数量',exact=True).fill('200')
        first.get_by_role('button',name='确认买入',exact=True).click()
        first.get_by_text('已补 200',exact=False).first.wait_for()
        assert q.state(first)['hand']['players'][folded]['topUp']=='200'
        for _ in range(2):
            state=q.state(admin)
            q.cmd(players[state['hand']['actor']],'ACT',{'action':'ALL_IN'})
        assert q.state(observer)['hand']['status']=='VOTING'
        assert not observer.get_by_role('button',name='同意发两次').count()
        for uid,page in players.items():
            if uid!=folded:
                page.get_by_role('button',name='同意发两次').click()
        q.wait_until(lambda:q.state(observer)['hand']['status']=='RUNOUT')
        hand=q.state(observer)['hand']
        assert hand['status']=='RUNOUT' and hand['board']==hand['secondBoard']==[]
        assert hand['players'][folded]['hole']==[None,None]
        assert all(None not in p['hole'] for uid,p in hand['players'].items() if uid!=folded)
        observer.reload()
        q.connected(observer)
        # No future cards should be sent, including on reconnect.
        assert len(q.state(observer)['hand']['board']) in (0,3)
        q.wait_until(lambda:len(q.state(observer)['hand']['board'])==3,6)
        assert observer.get_by_text('下一张',exact=False).count()==0
        q.wait_until(lambda:q.state(observer)['phase']=='RESULT',32)
        result=q.state(observer)['hand']
        assert len(set(result['board']+result['secondBoard']))==10
        for key in ('boardDealtAt','secondBoardDealtAt'):
            a,b,c,turn,river=result[key]
            assert a==b==c and turn-c>=2.99 and river-turn>=2.99
        assert result['secondBoardDealtAt'][0]-result['boardDealtAt'][-1]>=2.99
        assert sum(int(p['stack']) for p in result['players'].values())==1700
        observer.locator('.result-summary').wait_for()
        expected_seats=sorted(p['seat'] for p in result['players'].values() if int(p['payout'])>0)
        flights=observer.evaluate('window.payoutFlights')
        assert sorted(f['seat'] for f in flights)==expected_seats,flights
        assert all(f['end']!='translate(0px,0px)' for f in flights)
        assert observer.locator('.best-five .card').count()==5
        assert observer.locator('.pot-list').inner_text().count('主池')==2
        assert observer.locator('.best-card').count()==5
        own=first.locator('.phase-control button')
        own.click()
        first.get_by_role('button',name='准备下一局',exact=True).wait_for()
        first.get_by_role('button',name='亮出手牌').wait_for()
        own.click()
        assert q.state(observer)['hand']['players'][folded]['hole']==[None,None]
        assert q.call(observer,'/room/hands/'+result['id'])['players'][folded]['hole']==[None,None]
        first.get_by_role('button',name='亮出手牌').click()
        q.wait_until(lambda:None not in q.state(observer)['hand']['players'][folded]['hole'])
        assert any(page.evaluate('window.plays')>=5 for page in pages[:3])
        assert observer.request.get(q.BASE+'/turn-notifications.js').status==200
        for width,height in [(320,568),(390,844),(844,390),(1440,900)]:
            observer.set_viewport_size({'width':width,'height':height})
            assert observer.evaluate('document.documentElement.scrollWidth<=innerWidth')
            box=observer.locator('.result-summary').bounding_box()
            assert box and box['width']>200 and box['y']+box['height']<=height+1
            if capture and width in (390,1440):
                observer.screenshot(path=str(Path(capture)/f'poker-showdown-{width}.png'))
        assert not errors,errors
        browser.close()
    print('PASS: private cards, mobile + desktop, background turn notification, Web Audio, folded buy-in, unanimous double runout, showdown, independent reveal/ready')


if __name__=='__main__':
    main()
