"""Final image check: public cards and all enlarged controls fit the mobile pane."""
from run_upgrade import *

def main():
    def available():
        try:return httpx.get(BASE+'/health/ready',timeout=2).status_code==200
        except httpx.HTTPError:return False
    wait_until(available,30)
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=CHROME,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        contexts=[browser.new_context(viewport={'width':1440,'height':900}) for _ in range(3)]
        pages=[c.new_page() for c in contexts]
        for page in pages:page.on('pageerror',lambda e:errors.append(str(e)))
        admin=pages[0]
        signin(admin,'test_admin','BootstrapTest!987');admin.get_by_label('原密码',exact=True).fill('BootstrapTest!987');admin.get_by_label('新密码（8～128位）').fill('MobileCheck!987');admin.get_by_role('button',name='保存新密码').click();connected(admin);close_buy(admin)
        cfg=call(admin,'/admin/room');config=cfg['config'];config.update(actionTimeoutSeconds=120,readyTimeoutSeconds=60,startCountdownSeconds=1)
        call(admin,'/admin/room/config','PATCH',{'config':config,'expectedVersion':cfg['version']})
        for i,name in [(1,'a'),(2,'bb')]:
            call(admin,'/admin/users','POST',{'username':name,'password':'MobileCheck!987','nickname':'好友'+name})
            signin(pages[i],name,'MobileCheck!987');connected(pages[i]);close_buy(pages[i])
        for i,page in enumerate(pages):
            cmd(page,'BUY_IN',{'amount':'1000'});cmd(page,'TAKE_SEAT',{'seatNo':i+1});cmd(page,'READY')
        wait_until(lambda:state(admin)['phase']=='PLAYING');call(admin,'/admin/room/pause','POST',{})
        for w,h in [(1440,900),(1024,768),(390,844)]:
            admin.set_viewport_size({'width':w,'height':h});wait_ui(admin);admin.wait_for_timeout(500)
            assert admin.locator('.your-turn-banner').is_visible()
            assert admin.locator('.my-hand .card').first.evaluate('(e)=>parseFloat(getComputedStyle(e.querySelector("b")).fontSize)')>=20
            if w==390:
                pane=admin.locator('.table-scroll').bounding_box();board=admin.locator('.board').bounding_box()
                assert board['x']>=pane['x'] and board['x']+board['width']<=pane['x']+pane['width'],(pane,board)
                assert board['y']>=pane['y'] and board['y']+board['height']<=pane['y']+pane['height'],(pane,board)
                assert admin.locator('.your-turn-banner').bounding_box()['height']<60
                assert admin.locator('.activity-label').bounding_box()['height']>=50
            confirm=admin.get_by_role('button',name='确认加注',exact=True).bounding_box()
            assert confirm['y']+confirm['height']<=h
            screenshot(admin,f'final-controls-{w}',w,h)
        assert not errors,errors
        (ART/'mobile-controls-report.json').write_text(json.dumps({'publicBoardVisibleOnMobile':True,'largeCardsAndControlsVisible':True,'bannerSingleLine':True,'pageErrors':errors},ensure_ascii=False,indent=2))
        browser.close()
    print('Final image mobile and desktop controls passed')
if __name__=='__main__':main()
