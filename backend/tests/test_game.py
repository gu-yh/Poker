import copy
import random
import pytest
from app.game import *

def cards(s): return s.split()
def h3(stacks=(1000,1000,1000),button=1):
    return start_hand([(str(i+1),i+1,n) for i,n in enumerate(stacks)],button,DEFAULT_CONFIG,100)
def choose(h,action,target=None): act(h,h['actor'],action,target,101)
def finish_runout(h):
    if h['status']=='VOTING':
        assert tick_runout(h,h['voteDeadline'])
    while h['status']=='RUNOUT':
        assert tick_runout(h,h['nextCardAt'])

def drain(h,rng):
    steps=0
    while h['status']!='SETTLED':
        if h['status']=='VOTING':
            finish_runout(h)
            break
        u=h['actor']; l=legal(h,u); a=rng.choice(l['actions'])
        if a in ('BET_TO','RAISE_TO'):
            lo=int(l['minRaiseTo']); hi=int(l['maxRaiseTo']); target=str(rng.randint(lo,hi))
        else: target=None
        choose(h,a,target); steps+=1
        assert steps<300
        assert all(p['stack']>=0 for p in h['players'].values())
        assert sum(p['stack'] for p in h['players'].values())+h['pot']==sum(p['initial'] for p in h['players'].values())
    return h

@pytest.mark.parametrize('a,b',[
('As 2d 3h 4c 5s','2s 3d 4h 5c 6s'),
('As Ad Kc Qh Js','As Ad Kc Qh Ts'),
('As Ks 9s 5s 2s','Ah Kh 8h 7h 6h'),
('As Ad Ks Kd Qh','Ah Ac Kh Kc Jh'),
('As Ad Ac Ks Kd','Ks Kd Kc As Ad'),
('As Ks Qs Js Ts','9h Th Jh Qh Kh'),
])
def test_rank_comparison(a,b):
    ra,rb=rank5(cards(a)),rank5(cards(b))
    if a.startswith('As 2d'): assert ra<rb
    else: assert ra>rb

def test_best_seven_and_board_tie():
    assert evaluate(cards('As Ad Ac Ks Kd Kc 2h'))==(6,14,13)
    board=cards('As Ks Qs Js Ts')
    assert evaluate(board+cards('2c 3h'))==evaluate(board+cards('Ad Ah'))==(8,14)

def test_raise_to_deducts_only_difference_and_minimum():
    h=h3(); assert h['actor']=='1'
    choose(h,'RAISE_TO','30')
    assert legal(h,'2')['minRaiseTo']=='50'
    choose(h,'RAISE_TO','50')
    assert h['players']['2']['stack']==950
    assert h['players']['2']['street']==50

def test_bb_option_and_reset_street():
    h=h3();choose(h,'CALL');choose(h,'CALL')
    assert h['actor']=='3' and h['status']=='PREFLOP'
    choose(h,'CHECK')
    assert h['status']=='FLOP' and h['actor']=='2'
    assert all(p['street']==0 for p in h['players'].values())
    assert [h['players'][u]['committed'] for u in ['1','2','3']]==[10,10,10]
    assert h['cursor']==10 and len(h['burn'])==1

def test_illegal_actions_have_no_changes():
    for uid,action,target in [('2','CALL',None),('1','CHECK',None),('1','RAISE_TO','15'),('1','RAISE_TO','1001'),('1','RAISE_TO','1e3')]:
        h=h3(); before=copy.deepcopy(h)
        with pytest.raises(RuleError):act(h,uid,action,target,101)
        assert h==before

def test_short_raises_and_individual_reopening():
    h=start_hand([(str(i),i,1000) for i in range(1,6)],1,DEFAULT_CONFIG,0)
    # Set independent postflop state for explicit TDA examples.
    h['status']='FLOP';h['currentBet']=100;h['lastRaise']=100
    for p in h['players'].values(): p.update(street=100,committed=100,gross=100,actedAt=100,reopen=100,stack=900)
    h['players']['2'].update(street=0,committed=0,gross=0,actedAt=None,stack=140)
    set_actor(h,'2',0);choose(h,'ALL_IN')
    set_actor(h,'1',0)
    assert not legal(h,'1')['raiseAllowed']
    h['players']['3'].update(street=0,actedAt=None,stack=180);set_actor(h,'3',0);choose(h,'ALL_IN')
    set_actor(h,'1',0);assert not legal(h,'1')['raiseAllowed']
    h['players']['4'].update(street=0,actedAt=None,stack=200);set_actor(h,'4',0);choose(h,'ALL_IN')
    set_actor(h,'1',0);assert legal(h,'1')['raiseAllowed'] and legal(h,'1')['minRaiseTo']=='300'

def test_short_first_bet_checker_and_unacted():
    h=h3();h.update(status='FLOP',currentBet=0,lastRaise=10)
    for p in h['players'].values():p.update(street=0,actedAt=None,reopen=10)
    set_actor(h,'1',0);choose(h,'CHECK')
    h['players']['2']['stack']=5;set_actor(h,'2',0);choose(h,'ALL_IN')
    set_actor(h,'3',0);assert legal(h,'3')['minRaiseTo']=='15' and legal(h,'3')['raiseAllowed']
    set_actor(h,'1',0);assert not legal(h,'1')['raiseAllowed']
    set_actor(h,'3',0);choose(h,'RAISE_TO','15')
    assert legal(h,'1')['raiseAllowed'] and legal(h,'1')['minRaiseTo']=='25'

def test_side_pots_refund_and_no_folded_eligibility():
    h=h3();h['transfers']=[]
    for u,n in zip(['1','2','3'],[100,300,500]):h['players'][u].update(committed=n,street=n,gross=n,stack=1000-n)
    h['pot']=900;refund_excess(h)
    assert h['players']['3']['refund']==200
    pots=build_pots(h)
    assert [(p['amount'],p['eligible']) for p in pots]==[(300,['1','2','3']),(400,['2','3'])]
    h['players']['1']['folded']=True
    assert build_pots(h)[0]['eligible']==['2','3']

def test_different_winners_each_pot_and_odd_chip():
    h=h3();h['board']=cards('2c 3d 7h 8s 9c')
    for u,hole,n in [('1','As Ad',100),('2','Ks Kd',300),('3','Qs Qd',500)]:
        h['players'][u].update(hole=cards(hole),committed=n,gross=n,street=n,stack=1000-n)
    h['pot']=900;settle(h)
    assert h['players']['1']['payout']==300 and h['players']['2']['payout']==400 and h['players']['3']['refund']==200
    before=copy.deepcopy(h);settle(h);assert before==h
    h=h3();h['board']=cards('As Ks Qs Js Ts')
    for p in h['players'].values():p.update(committed=5,gross=5,stack=995,street=5)
    h['players']['1']['folded']=True;h['pot']=15;settle(h)
    assert h['players']['2']['payout']==8 and h['players']['3']['payout']==7

def test_fold_winner_not_revealed_and_exit_allin_preserves():
    h=h3();choose(h,'FOLD');choose(h,'FOLD')
    assert h['status']=='SETTLED' and not h['board'] and not h['players']['3']['revealed']
    assert filtered_hand(h,'1')['players']['3']['hole']==[None,None]
    assert filtered_hand(h,'observer')['players']['3']['hole']==[None,None]
    h=h3((10,10,10));choose(h,'ALL_IN')
    p=h['players']['1'];force_fold(h,'1',100)
    assert not p['folded']

def test_allin_runout_does_not_skip_owing_stack():
    h=h3((20,10,10));choose(h,'ALL_IN')
    assert h['status']=='PREFLOP' and h['actor']=='2'
    choose(h,'ALL_IN')
    assert h['status']=='VOTING' and not h['board']
    finish_runout(h)
    assert h['status']=='SETTLED' and len(h['board'])==5 and len(h['burn'])==3
    assert all(p['revealed'] for p in h['players'].values())

def test_visibility_and_no_secret_keys():
    h=h3();out=filtered_hand(h,'1')
    assert 'deck' not in out and 'burn' not in out and 'cursor' not in out
    assert out['players']['1']['hole']==h['players']['1']['hole']
    assert out['players']['2']['hole']==[None,None]
    h['players']['1']['folded']=True
    assert filtered_hand(h,'1')['players']['2']['hole']==[None,None]
    assert all(p['hole']==[None,None] for p in filtered_hand(h,'viewer')['players'].values())

def test_bigint_natural_award():
    h=h3((1_000_000_000,)*3)
    h['board']=cards('2c 3d 7h 8s 9c')
    for u,hole in [('1','As Ad'),('2','Ks Kd'),('3','Qs Qd')]:h['players'][u].update(hole=cards(hole),stack=0,committed=LIMIT,gross=LIMIT,street=LIMIT)
    h['pot']=LIMIT*3;settle(h)
    assert h['players']['1']['stack']==3_000_000_000

def test_10000_random_hands_conserve_and_unique():
    for seed in range(10000):
        rng=random.Random(seed);count=rng.randint(2,12)
        deck=[r+s for r in RANKS for s in SUITS];rng.shuffle(deck)
        h=start_hand([(str(i),i,rng.randint(10,3000)) for i in range(1,count+1)],rng.randint(1,count),DEFAULT_CONFIG,0,deck)
        try:
            drain(h,rng)
            used=[c for p in h['players'].values() for c in p['hole']]+h['board']+h['burn']
            assert len(used)==len(set(used))==h['cursor']
            assert h['pot']==0 and sum(p['net'] for p in h['players'].values())==0
        except Exception as exc: raise AssertionError(f'失败种子 {seed}: {exc}') from exc

def test_winner_can_choose_reveal_without_revealing_folders_or_changing_chips():
    h=h3()
    with pytest.raises(RuleError): reveal_player(h,'1')
    choose(h,'FOLD');choose(h,'FOLD')
    assert can_reveal_player(h,'3') and can_reveal_player(h,'1')
    assert filtered_hand(h,'1')['players']['3']['hole']==[None,None]
    with pytest.raises(RuleError):reveal_player(h,'observer')
    before=[p['stack'] for p in h['players'].values()];transfers=copy.deepcopy(h['transfers'])
    reveal_player(h,'3')
    assert not can_reveal_player(h,'3')
    assert filtered_hand(h,'1')['players']['3']['hole']==h['players']['3']['hole']
    assert filtered_hand(h,'3')['players']['1']['hole']==[None,None]
    reveal_player(h,'1')
    assert filtered_hand(h,'3')['players']['1']['hole']==h['players']['1']['hole']
    assert before==[p['stack'] for p in h['players'].values()] and transfers==h['transfers']
    h=h3();drain(h,random.Random(42))
    if sum(not p['folded'] for p in h['players'].values())>1:
        assert all(not can_reveal_player(h,u) for u,p in h['players'].items() if not p['folded'])


def test_heads_up_only_big_blind_and_full_action_clock():
    h=start_hand([('a',2,500),('b',9,500)],2,DEFAULT_CONFIG,100)
    assert h['sbSeat'] is None and h['sb']==0 and h['bbSeat']==9
    assert h['players']['a']['gross']==0 and h['players']['b']['gross']==10 and h['pot']==10
    assert h['actor']=='a' and h['actionStartsAt']==h['dealUntil']
    assert h['actionDeadline']-h['actionStartsAt']==pytest.approx(30)
    assert h['dealUntil']>100 and h['dealOrder']==['b','a']
    act(h,'a','CALL',None,102)
    act(h,'b','CHECK',None,102)
    assert h['status']=='FLOP' and h['actor']=='b'
    assert len(h['boardDealtAt'])==3 and len(set(h['boardDealtAt']))==1
    assert h['actionStartsAt']==h['boardUntil'] and h['actionDeadline']-h['actionStartsAt']==pytest.approx(30)
    while h['status']!='SETTLED':
        l=legal(h,h['actor']);act(h,h['actor'],'CHECK' if 'CHECK' in l['actions'] else 'CALL',None,110)
    assert sum(p['net'] for p in h['players'].values())==0

def test_all_in_runout_deals_flop_together_then_turn_and_river():
    h=start_hand([('a',1,10),('b',8,10)],1,DEFAULT_CONFIG,100)
    act(h,'a','ALL_IN',None,102)
    finish_runout(h)
    assert h['status']=='SETTLED' and len(h['board'])==5
    flop1,flop2,flop3,turn,river=h['boardDealtAt']
    assert flop1==flop2==flop3 and turn-flop3==3 and river-turn==3
    assert h['boardDealtAt'][0]>=h['dealUntil']
    assert h['boardUntil']>h['boardDealtAt'][-1]
    assert sum(p['stack'] for p in h['players'].values())==20

@pytest.mark.parametrize('seen',[1,2])
def test_resume_partial_flop_from_previous_version(seen):
    h=start_hand([('a',1,10),('b',8,10)],1,DEFAULT_CONFIG,100)
    act(h,'a','ALL_IN',None,102)
    vote_runs(h,'a',1,103)
    h['burn'].extend(draw(h,1))
    h['board'].extend(draw(h,seen))
    h['boardDealtAt'].extend([106]*seen)
    prefix=h['board'][:]
    assert tick_runout(h,109)
    assert h['board'][:seen]==prefix and len(h['board'])==3 and len(h['burn'])==1
    assert h['boardDealtAt'][seen:]==[109]*(3-seen)
    finish_runout(h)
    assert h['status']=='SETTLED' and len(h['burn'])==3

@pytest.mark.parametrize('shared',[0,3,4])
def test_unanimous_two_boards_paced_and_private(shared):
    h=h3((100,100,100))
    while len(h['board'])<shared:
        choose(h,'CALL' if 'CALL' in legal(h,h['actor'])['actions'] else 'CHECK')
    while h['actor']:
        choose(h,'ALL_IN')
    assert h['status']=='VOTING'
    prefix=list(h['board'])
    for p in filtered_hand(h,'viewer')['players'].values():
        assert p['hole']==[None,None]
    with pytest.raises(RuleError): vote_runs(h,'viewer',2,105)
    vote_runs(h,'1',2,105)
    with pytest.raises(RuleError): vote_runs(h,'1',2,106)
    vote_runs(h,'2',2,106); vote_runs(h,'3',2,107)
    assert h['status']=='RUNOUT' and all(p['revealed'] for p in h['players'].values())
    assert h['nextCardAt']==110 and not tick_runout(h,109.99)
    while len(h['board'])<5:
        before=len(h['board'])
        assert tick_runout(h,h['nextCardAt'])
        assert len(h['board'])==(3 if before==0 else before+1) and h['secondBoard']==prefix
    tick_runout(h,h['nextCardAt'])
    assert len(h['secondBoard'])==(3 if shared==0 else shared+1)
    finish_runout(h)
    assert h['secondBoard'][:shared]==prefix
    used=h['burn']+h['board']+h['secondBoard'][shared:]+[c for p in h['players'].values() for c in p['hole']]
    assert len(used)==h['cursor']==len(set(used))
    assert sum(p['stack'] for p in h['players'].values())==300
    assert [run['amount'] for run in h['pots'][0]['runs']]==[150,150]
    for p in h['players'].values():
        for board,show in zip([h['board'],h['secondBoard']],p['showdown']):
            assert len(show['cards'])==5 and rank5(show['cards'])==evaluate(board+p['hole'])

def test_single_vote_ends_ballot_and_odd_split():
    h=h3((15,15,15))
    while h['actor']: choose(h,'ALL_IN')
    vote_runs(h,'1',1,105)
    assert h['status']=='RUNOUT' and 'secondBoard' not in h
    finish_runout(h)
    h=h3((15,15,15))
    while h['actor']: choose(h,'ALL_IN')
    for u in h['players']: vote_runs(h,u,2,105)
    finish_runout(h)
    assert [r['amount'] for r in h['pots'][0]['runs']]==[23,22]


def test_two_runs_split_each_side_pot_and_can_play_the_board():
    # Button at seat one: deal two rounds to b, c, a, then burn before each street.
    fixed = ('Kc Qc Ac Kd Qd Ad '
             '2c 2h 4s 6d 3c 8h 4c Th '
             '5c Ts Js Qs 6c Ks 7c As').split()
    deck = fixed + [r+s for r in RANKS for s in SUITS if r+s not in fixed]
    h = start_hand([('a',1,100), ('b',2,200), ('c',3,250)], 1, DEFAULT_CONFIG, 100, deck)
    while h['actor']:
        actions=legal(h,h['actor'])['actions']
        choose(h,'ALL_IN' if 'ALL_IN' in actions else 'CALL')
    for uid in h['players']:
        vote_runs(h,uid,2,105)
    finish_runout(h)
    main, side = h['pots']
    assert [r['awards'] for r in main['runs']] == [{'a':150},{'b':50,'c':50,'a':50}]
    assert [r['awards'] for r in side['runs']] == [{'b':100},{'b':50,'c':50}]
    assert all(p['showdown'][1] == {'cards':h['secondBoard'], 'name':'皇家同花顺'}
               for p in h['players'].values())
    assert h['players']['c']['stack'] == 150
    assert sum(p['net'] for p in h['players'].values()) == 0


def test_vote_deadline_defaults_to_one_even_after_partial_consent():
    h=h3()
    while h['actor']:
        choose(h,'ALL_IN')
    deadline=h['voteDeadline']
    vote_runs(h,'1',2,deadline-1)
    assert not tick_runout(h,deadline-.1)
    with pytest.raises(RuleError):
        vote_runs(h,'2',2,deadline)
    assert tick_runout(h,deadline)
    assert h['status']=='RUNOUT' and h['board']==[] and 'secondBoard' not in h
    assert not tick_runout(h,deadline+2.9)
