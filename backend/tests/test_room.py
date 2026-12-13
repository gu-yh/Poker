from types import SimpleNamespace
from app.game import *
from app.room import *

def fixture(n=3):
    r=new_room();users={str(i):SimpleNamespace(balance=500,nickname='玩家'+str(i),disabled=False,deleted=False) for i in range(1,n+1)}
    for i in range(1,n+1):
        uid=str(i);m=member(r,uid,0);m.update(online=True,lastSeen=0)
        command(r,users,uid,'TAKE_SEAT',{'seatNo':i},0)
    return r,users

def test_two_start_three_once_and_cancel():
    r,us=fixture(2)
    for uid in us:command(r,us,uid,'READY',{},0)
    tick(r,us,3);assert r['phase']=='PLAYING'
    assert r['hand']['sbSeat'] is None and r['hand']['pot']==10
    r,us=fixture()
    for uid in us:command(r,us,uid,'READY',{},0)
    assert r['phase']=='STARTING'
    command(r,us,'1','CANCEL_READY',{},1);assert r['phase']=='WAITING'
    command(r,us,'1','READY',{},1);tick(r,us,4);assert r['phase']=='PLAYING'
    hid=r['hand']['id'];tick(r,us,4.5);assert r['hand']['id']==hid and r['sequence']==1

def test_ready_timeout_seat_race_and_one_seat():
    import pytest
    r,us=fixture()
    with pytest.raises(RuleError):command(r,us,'2','TAKE_SEAT',{'seatNo':1},1)
    with pytest.raises(RuleError):command(r,us,'2','TAKE_SEAT',{'seatNo':4},1)
    command(r,us,'1','READY',{},0);tick(r,us,11)
    assert len(r['seats'])==1 and seat_for(r,'1')

def test_midhand_waiter_and_spectate_identity():
    r,us=fixture(4)
    command(r,us,'4','SPECTATE',{},0)
    for uid in ['1','2','3']:command(r,us,uid,'READY',{},0)
    tick(r,us,3);command(r,us,'4','TAKE_SEAT',{'seatNo':4},4)
    assert '4' not in r['hand']['players'] and seat_for(r,'4')['waiting']
    assert all(p['hole']==[None,None] for p in filtered_hand(r['hand'],'4')['players'].values())
    command(r,us,'1','SPECTATE',{},4)
    assert seat_for(r,'1')['sitOut'] and filtered_hand(r['hand'],'1')['players']['2']['hole']==[None,None]

def test_explicit_exit_fold_and_no_reenter_auto():
    r,us=fixture()
    for uid in us:command(r,us,uid,'READY',{},0)
    tick(r,us,3);command(r,us,'1','LEAVE_ROOM',{},4)
    assert not r['members']['1']['inRoom'] and r['hand']['players']['1']['folded']
    assert r['members']['1']['leaveRequested']

def test_timeout_and_offline_seat_retention():
    r,us=fixture()
    for uid in us:command(r,us,uid,'READY',{},0)
    tick(r,us,3);uid=r['hand']['actor'];tick(r,us,r['hand']['actionDeadline'])
    assert r['hand']['players'][uid]['folded'] and seat_for(r,uid)
    assert not r['members'][uid]['online']

def test_config_ranges():
    import pytest
    for change in [{'bigBlind':11},{'minBuyIn':199},{'maxSeats':1},{'actionTimeoutSeconds':9}]:
        with pytest.raises(RuleError):validate_config({**DEFAULT_CONFIG,**change})

def test_spectator_does_not_delay_and_log_keeps_closing_call():
    table,users=fixture(3)
    command(table,users,'3','SPECTATE',{},0)
    for uid in ['1','2']: command(table,users,uid,'READY',{},0)
    command(table,users,'3','SPECTATE',{},2)
    assert table['deadline']==3
    tick(table,users,3)
    hand=table['hand']
    command(table,users,hand['actor'],'ACT',dict(action='RAISE_TO',targetTotal='30'),6)
    command(table,users,hand['actor'],'ACT',dict(action='CALL'),7)
    assert hand['status']=='FLOP'
    assert '跟注 · 本次 20 · 本轮 30' in table['logs'][-1]

def test_away_skips_hand_and_holds_seat_through_disconnect():
    table,users=fixture(3)
    command(table,users,'3','AWAY',{},0)
    for uid in ['1','2']: command(table,users,uid,'READY',{},0)
    tick(table,users,3)
    assert set(table['hand']['players'])=={'1','2'}
    command(table,users,'3','RETURN',{},4)
    assert seat_for(table,'3')['waiting'] and not seat_for(table,'3')['ready']
    command(table,users,'3','AWAY',{},5)
    table['paused']=True
    tick(table,users,100)
    assert seat_for(table,'3')['awayUntil']==305
    tick(table,users,305)
    assert not seat_for(table,'3')

def test_scheduled_away_does_not_fold_or_remove_current_player():
    table,users=fixture(2)
    for uid in users: command(table,users,uid,'READY',{},0)
    tick(table,users,3)
    actor=table['hand']['actor']
    command(table,users,actor,'AWAY',{},5)
    assert table['hand']['actor']==actor and not table['hand']['players'][actor]['folded']
    command(table,users,actor,'ACT',dict(action='FOLD'),6)
    tick(table,users,15)
    assert seat_for(table,actor)['awayUntil']==306
    assert table['phase']=='WAITING'

def test_result_cancel_ready_survives_and_show_does_not_delay_start():
    r,us=fixture(2)
    for uid in us: command(r,us,uid,'READY',{},0)
    tick(r,us,3)
    command(r,us,r['hand']['actor'],'ACT',{'action':'FOLD'},6)
    command(r,us,'1','CANCEL_READY',{},7)
    command(r,us,'1','SHOW_CARDS',{},7.5)
    tick(r,us,r['deadline'])
    assert r['phase']=='WAITING' and not seat_for(r,'1')['ready']
    command(r,us,'1','READY',{},16)
    deadline=r['deadline']
    command(r,us,'2','SHOW_CARDS',{},17)
    assert r['deadline']==deadline
