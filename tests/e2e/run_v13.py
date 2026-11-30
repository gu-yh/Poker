"""v1.3 browser acceptance, only against the disposable e2e server."""
import json,time,uuid
from pathlib import Path
from playwright.sync_api import sync_playwright
import run_upgrade as q
import run_viewport as viewport
BASE=q.BASE
ART=Path(__file__).resolve().parents[2]/'artifacts'/'v1.3';ART.mkdir(parents=True,exist_ok=True)
q.ART=ART
report=[];errors=[]
original_cmd=q.cmd

def cmd(page,name,payload=None):
    if name=='ACT':
        s=q.state(page);page.wait_for_timeout(max(0,s['hand'].get('actionStartsAt',0)-time.time())*1000+30)
    return original_cmd(page,name,payload)

def main():
    q.wait_until(viewport.available,30)
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=q.CHROME,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        contexts=[browser.new_context(viewport={'width':1440,'height':900}) for _ in range(4)]
        for context in contexts:
            context.add_init_script('''window.cardAnimations=[];document.addEventListener('animationstart',e=>{if(e.animationName==='deal-card'&&e.target.classList.contains('dealt-card'))window.cardAnimations.push({at:performance.now(),elapsed:e.elapsedTime,delay:parseFloat(getComputedStyle(e.target).animationDelay),dealAt:Number(e.target.dataset.dealAt),seat:e.target.closest('.fit-seat')?.dataset.seat??'board'})},true);''')
        admin,a,b,viewer=[c.new_page() for c in contexts]
        for page in [admin,a,b,viewer]:page.on('pageerror',lambda e:errors.append(str(e)))
        q.signin(admin,'test_admin','BootstrapTest!987');admin.get_by_label('原密码',exact=True).fill('BootstrapTest!987');admin.get_by_label('新密码（8～128位）').fill('V13Admin!987');admin.get_by_role('button',name='保存新密码').click();q.connected(admin);q.close_buy(admin)
        for name in ['a','b','viewer']:q.call(admin,'/admin/users','POST',dict(username=name,nickname='好友'+name,password='V13Player!987'))
        cfg=q.call(admin,'/admin/room');config=cfg['config'];config.update(actionTimeoutSeconds=120,readyTimeoutSeconds=60,startCountdownSeconds=1,resultDisplaySeconds=3)
        q.call(admin,'/admin/room/config','PATCH',dict(config=config,expectedVersion=cfg['version']));q.call(admin,'/admin/room/pause','POST',{})
        for page,name in [(a,'a'),(b,'b'),(viewer,'viewer')]:q.signin(page,name,'V13Player!987');q.connected(page);q.close_buy(page)
        management=contexts[0].new_page();management.goto(BASE+'/admin');management.get_by_role('heading',name='牌桌管理').wait_for()
        management.get_by_role('button',name='同步所有人筹码',exact=True).click();dialog=management.get_by_role('dialog',name='统一设置所有人筹码')
        dialog.get_by_label('统一余额',exact=True).fill('1000');dialog.get_by_role('button',name='确认统一设置',exact=False).click();dialog.wait_for(state='hidden')
        assert all(u['balance']=='1000' for u in q.call(admin,'/admin/users'))
        row=management.locator('tbody tr').filter(has_text='好友viewer');row.get_by_role('button',name='筹码',exact=True).click()
        dialog=management.get_by_role('dialog',name='调整筹码');dialog.get_by_role('combobox').select_option('ADD');dialog.get_by_label('筹码数量',exact=True).fill('100')
        reason=dialog.get_by_label('调整原因（选填）');assert reason.input_value()=='' and reason.get_attribute('required') is None
        assert dialog.get_by_role('button',name='确认修改').is_enabled()
        dialog.get_by_role('button',name='确认修改',exact=True).click();dialog.wait_for(state='hidden')
        assert q.state(viewer)['me']['balance']=='1100'
        assert q.state(viewer)['me']['profit']=='0'
        q.screenshot(management,'admin-user-actions')
        report.append('用户列表旁同步所有人筹码弹框、空原因确认改码、管理改码不计输赢通过')
        for page,seat in [(admin,1),(a,2)]:cmd(page,'TAKE_SEAT',{'seatNo':seat});cmd(page,'READY')
        admin.bring_to_front()
        q.call(admin,'/admin/room/resume','POST',{});q.wait_until(lambda:q.state(admin)['phase']=='PLAYING');q.call(admin,'/admin/room/pause','POST',{})
        s=q.state(admin);h=s['hand'];assert len(h['players'])==2 and h['sbSeat'] is None and h['sb']=='0' and h['bbSeat']==2 and h['pot']=='10'
        assert len(h['dealOrder'])==2 and h['actionDeadline']-h['actionStartsAt']==120
        try:admin.wait_for_function('()=>window.cardAnimations.filter(x=>x.seat!=="board").length===4',timeout=8000)
        except Exception:
            print(admin.evaluate('()=>({events:window.cardAnimations,reduced:matchMedia("(prefers-reduced-motion:reduce)").matches,now:Date.now()/1000,cards:[...document.querySelectorAll(".dealt-card")].map(e=>({cls:e.className,at:e.dataset.dealAt,anim:getComputedStyle(e).animation,opacity:getComputedStyle(e).opacity}))})'),flush=True)
            q.screenshot(admin,'animation-debug');raise
        # Late network frames may start several already-in-flight animations together;
        # validate CSS schedule and real animation events without assuming zero transport lag.
        animations=sorted(admin.evaluate('window.cardAnimations.filter(x=>x.seat!=="board")'),key=lambda x:x['dealAt'])
        assert [x['seat'] for x in animations]==['2','1','2','1'],animations
        assert all(abs((b['delay']-a['delay'])-.16)<.02 for a,b in zip(animations,animations[1:])),animations
        admin.wait_for_timeout(550)
        assert admin.locator('.fit-seat.is-self .fit-hole .card').count()==2
        assert admin.locator('.action-dock .card').count()==0
        for page in [admin,a]:q.wait_ui(page)
        viewport.capture(admin,'two-player-controls',2)
        assert admin.locator('.fit-seat.is-self .fit-hole .card').first.bounding_box()['width']>=40
        cmd(admin,'ACT',{'action':'CALL'});cmd(a,'ACT',{'action':'CHECK'})
        st=q.state(a);assert st['hand']['status']=='FLOP' and len(st['hand']['boardDealtAt'])==3
        # An action cannot jump ahead of the dealing animation.
        res=a.request.post(BASE+'/api/v1/room/commands',headers={'Origin':BASE,'X-CSRF-Token':q.call(a,'/auth/me')['csrfToken']},data=dict(command='ACT',requestId=str(uuid.uuid4()),connectionEpoch=st['me']['connectionEpoch'],expectedVersion=st['version'],handId=st['hand']['id'],payload={'action':'CHECK','turnToken':st['hand']['turnToken']}))
        assert res.json()['error']['code']=='DEALING',res.text()
        admin.wait_for_function('()=>window.cardAnimations.filter(x=>x.seat==="board").length===3')
        flop=sorted(admin.evaluate('window.cardAnimations.filter(x=>x.seat==="board")'),key=lambda x:x['dealAt'])
        assert all(abs(b['delay']-a['delay'])<.02 for a,b in zip(flop,flop[1:])),flop
        cmd(a,'ACT',{'action':'CHECK'});cmd(admin,'ACT',{'action':'CHECK'})
        assert q.state(admin)['hand']['status']=='TURN'
        cmd(a,'ACT',{'action':'CHECK'});cmd(admin,'ACT',{'action':'CHECK'})
        assert q.state(admin)['hand']['status']=='RIVER'
        cmd(a,'ACT',{'action':'BET_TO','targetTotal':'20'});cmd(admin,'ACT',{'action':'FOLD'})
        q.wait_ui(admin);assert q.state(admin)['phase']=='RESULT'
        s=q.state(admin);aid=s['me']['id'];uid=q.state(a)['me']['id']
        assert s['me']['profit']=='-10' and q.state(a)['me']['profit']=='10'
        assert admin.locator('.fit-seat.is-self .player-profit.below').inner_text()=='水下 −10'
        assert admin.locator('.player-profit.above').inner_text()=='水上 +10'
        q.screenshot(admin,'profit-and-folded-reveal')
        admin.get_by_role('button',name='亮出手牌',exact=True).click();q.wait_until(lambda:q.state(a)['hand']['players'][aid]['revealed'])
        assert None not in q.state(a)['hand']['players'][aid]['hole']
        q.wait_until(lambda:q.state(admin)['phase']=='WAITING')
        # Profit persists across page refresh and excludes personal chip adjustments.
        admin.reload();q.connected(admin);q.close_buy(admin);assert q.state(admin)['me']['profit']=='-10'
        cmd(admin,'BUY_IN',{'amount':'200'});cmd(admin,'REDUCE_CHIPS',{'amount':'100'})
        assert q.state(admin)['me']['profit']=='-10'
        before={u['id']:u['balance'] for u in q.call(admin,'/admin/users')}
        management.reload();management.get_by_role('button',name='清零所有人盈亏',exact=True).click()
        dialog=management.get_by_role('dialog',name='清零所有人盈亏');dialog.get_by_role('button',name='确认清零所有人盈亏',exact=True).click();dialog.wait_for(state='hidden')
        admin.wait_for_function('()=>document.querySelector(".fit-seat.is-self .player-profit").textContent==="平水 0"')
        users=q.call(admin,'/admin/users');assert all(u['profit']=='0' for u in users) and before=={u['id']:u['balance'] for u in users}
        report.append('两人仅大盲、轮流逐张发4张手牌、翻牌3张同时发出、转牌河牌动画、发完再计时及禁止提前行动通过')
        report.append('自己的手牌仅头像旁显示、累计水上绿色/水下红色、刷新保留、不计补减码、一键清零并实时同步、弃牌自选亮牌通过')
        # Three-player all-in: the flop appears together, followed by turn and river.
        cmd(b,'TAKE_SEAT',{'seatNo':3});cmd(b,'READY')
        for page in [admin,a]:
            st=q.state(page);seat=next(x for x in st['seats'] if x['userId']==st['me']['id'])
            if not seat['ready']:cmd(page,'READY')
        admin.evaluate('window.cardAnimations=[]')
        admin.bring_to_front()
        q.call(admin,'/admin/room/resume','POST',{});q.wait_until(lambda:q.state(admin)['phase']=='PLAYING');q.call(admin,'/admin/room/pause','POST',{})
        players={q.state(page)['me']['id']:page for page in [admin,a,b]}
        while q.state(admin)['phase']=='PLAYING':
            st=q.state(admin)
            if st['hand']['status']=='VOTING':
                cmd(admin,'VOTE_RUNS',{'count':1})
                q.wait_until(lambda:q.state(admin)['phase']=='RESULT',24)
                break
            actor=st['hand']['actor'];own=q.state(players[actor]);legal=own['hand']['legalActions'];cmd(players[actor],'ACT',{'action':'ALL_IN' if 'ALL_IN' in legal['actions'] else 'CALL' if 'CALL' in legal['actions'] else 'CHECK'})
        h=q.state(admin)['hand'];assert len(h['board'])==5 and h['boardDealtAt'][0]==h['boardDealtAt'][1]==h['boardDealtAt'][2]<h['boardDealtAt'][3]<h['boardDealtAt'][4]
        admin.wait_for_function('()=>window.cardAnimations.filter(x=>x.seat==="board").length===5')
        board=sorted(admin.evaluate('window.cardAnimations.filter(x=>x.seat==="board")'),key=lambda x:x['dealAt']);assert all(b['dealAt']-a['dealAt']>=2.99 for a,b in zip(board[2:],board[3:])),board
        admin.wait_for_timeout(550);q.screenshot(admin,'all-in-result');viewport.capture(admin,'three-player',3)
        report.append('三人全下连发公共牌：翻牌同时展示，再分开发转牌和河牌，结算展示时限从发完开始，通过')
        (ART/'animation-timings.json').write_text(json.dumps(dict(hole=animations,flop=flop,allInBoard=board),ensure_ascii=False,indent=2))
        assert not errors,errors
        (ART/'browser-report.json').write_text(json.dumps(dict(passed=report,pageErrors=errors),ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
        browser.close()
if __name__=='__main__':
    try:main()
    except Exception:
        (ART/'partial-report.json').write_text(json.dumps(dict(passed=report,pageErrors=errors),ensure_ascii=False,indent=2));raise
