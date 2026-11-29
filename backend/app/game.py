"""Deterministic no-limit Hold'em. All chips are Python integers; no I/O here."""
from itertools import combinations
from collections import Counter
import secrets
import uuid

LIMIT = 1_000_000_000
DEFAULT_CONFIG = dict(smallBlind=5, bigBlind=10, minBuyIn=200, actionTimeoutSeconds=30,
                      readyTimeoutSeconds=10, resultDisplaySeconds=8, startCountdownSeconds=3, maxSeats=12)
RANKS = '23456789TJQKA'
SUITS = 'cdhs'
NAMES = ['高牌', '一对', '两对', '三条', '顺子', '同花', '葫芦', '四条', '同花顺']

class RuleError(Exception):
    def __init__(self, code, message, status=409):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)

def require(ok, code, message, status=409):
    if not ok: raise RuleError(code, message, status)

def amount(v):
    require(isinstance(v, str) and v.isascii() and v.isdecimal() and len(v) <= 19,
            'INVALID_AMOUNT', '金额必须为十进制整数字符串', 422)
    return int(v)

def shuffled():
    cards = [r+s for r in RANKS for s in SUITS]
    for i in range(51, 0, -1):
        j = secrets.randbelow(i+1)
        cards[i], cards[j] = cards[j], cards[i]
    cut = 1 + secrets.randbelow(51)
    return cards[cut:] + cards[:cut]

def rank5(cards):
    vals = sorted((RANKS.index(c[0])+2 for c in cards), reverse=True)
    groups = sorted(((n, v) for v, n in Counter(vals).items()), reverse=True)
    flush = len({c[1] for c in cards}) == 1
    unique = sorted(set(vals), reverse=True)
    straight = 5 if unique == [14,5,4,3,2] else (unique[0] if len(unique)==5 and unique[0]-unique[-1]==4 else 0)
    if flush and straight: return (8, straight)
    if groups[0][0] == 4: return (7, groups[0][1], groups[1][1])
    if [g[0] for g in groups] == [3,2]: return (6, groups[0][1], groups[1][1])
    if flush: return (5, *vals)
    if straight: return (4, straight)
    if groups[0][0] == 3: return (3, groups[0][1], *sorted((v for n,v in groups[1:]), reverse=True))
    if groups[0][0] == 2 and groups[1][0] == 2: return (2, *sorted([groups[0][1],groups[1][1]], reverse=True), groups[2][1])
    if groups[0][0] == 2: return (1, groups[0][1], *sorted((v for n,v in groups[1:]), reverse=True))
    return (0, *vals)

def evaluate(cards): return max(rank5(c) for c in combinations(cards, 5))

def new_room():
    return dict(phase='WAITING', version=0, previousButton=None, config=DEFAULT_CONFIG.copy(), paused=False,
                deadline=None, hand=None, members={}, seats={}, logs=[], recoveryUntil=0, maintenance=None, sequence=0)

def log(r, message): r['logs'] = (r['logs'] + [message])[-50:]

def active(r): return r['phase']=='PLAYING' and r.get('hand') and r['hand']['status'] not in ('SETTLED','VOID')
def involved(r, uid): return bool(active(r) and uid in r['hand']['players'])
def seat_for(r, uid): return next((s for s in r['seats'].values() if s['userId']==uid), None)
def movable(p): return not p['folded'] and p['stack']>0

def circular(h, after):
    return sorted(h['players'], key=lambda uid: (h['players'][uid]['seat']-after-1)%12)

def transfer(h, p, delta, kind):
    before = p['stack']; p['stack'] += delta
    require(p['stack']>=0, 'INSUFFICIENT_CHIPS', '筹码不足', 422)
    h['transfers'].append(dict(userId=p['id'], delta=delta, before=before, after=p['stack'], type=kind))

def pay(h, p, n, kind='BET'):
    transfer(h,p,-n,kind)
    p['street']+=n; p['committed']+=n; p['gross']+=n
    h['pot']+=n

def draw(h, n):
    c = h['deck'][h['cursor']:h['cursor']+n]; h['cursor']+=n
    return c

def legal(h, uid):
    p = h['players'].get(uid)
    blank = dict(actions=[],toCall='0',minRaiseTo='0',maxRaiseTo='0',raiseAllowed=False)
    if h['status'] in ('SETTLED','VOID') or not p or h['actor']!=uid or not movable(p): return blank
    call = max(0,h['currentBet']-p['street'])
    allowed = p['actedAt'] is None or h['currentBet']-p['actedAt'] >= p['reopen']
    # A sole player with chips cannot bet into an all-in field.
    allowed = allowed and sum(movable(x) for x in h['players'].values())>1
    maximum = p['street']+p['stack']; minimum = h['currentBet']+h['lastRaise'] if h['currentBet'] else h['bb']
    actions=['FOLD', 'CALL' if call else 'CHECK']
    if allowed and maximum>h['currentBet']:
        if maximum>=minimum: actions.append('RAISE_TO' if h['currentBet'] else 'BET_TO')
        actions.append('ALL_IN')
    elif maximum<=h['currentBet']: actions.append('ALL_IN')
    return dict(actions=actions,toCall=str(call),minRaiseTo=str(minimum),maxRaiseTo=str(maximum),raiseAllowed=allowed)

def set_actor(h, uid, now):
    h['actionStartsAt']=max(now,h.get('dealUntil',0),h.get('boardUntil',0))
    h['actor']=uid; h['turnToken']=str(uuid.uuid4()); h['actionDeadline']=h['actionStartsAt']+h['timeout']

def needs_action(h,p):
    return movable(p) and (p['actedAt'] is None or p['street']<h['currentBet'])

def refund_excess(h):
    ps=sorted(h['players'].values(),key=lambda p:p['committed'],reverse=True)
    if len(ps)<2: return
    excess=ps[0]['committed']-ps[1]['committed']
    if excess>0:
        p=ps[0]; p['committed']-=excess; p['street']=max(0,p['street']-excess)
        p['refund']+=excess; h['pot']-=excess; transfer(h,p,excess,'UNCALLED_RETURN')

def build_pots(h):
    ps=h['players']; levels=sorted({p['committed'] for p in ps.values() if p['committed']})
    pots=[]; prev=0
    for level in levels:
        contributors=[uid for uid,p in ps.items() if p['committed']>=level]
        pots.append(dict(amount=(level-prev)*len(contributors),eligible=[uid for uid in contributors if not ps[uid]['folded']]))
        prev=level
    return pots

def settle(h):
    if h['status'] in ('SETTLED','VOID'): return
    refund_excess(h)
    alive=[uid for uid,p in h['players'].items() if not p['folded']]
    boards = [h['board']]
    if 'secondBoard' in h:
        boards.append(h['secondBoard'])
    ranks = []
    for board in boards:
        scores = {}
        if len(alive) > 1:
            for uid in alive:
                p = h['players'][uid]
                # Board-first order prefers the board when equivalent five-card hands tie.
                best = max(combinations(board + p['hole'], 5), key=rank5)
                score = rank5(best)
                name = '皇家同花顺' if score == (8,14) else NAMES[score[0]]
                p.setdefault('showdown', []).append(dict(cards=list(best), name=name))
                p.update(revealed=True, rankName=p['showdown'][0]['name'])
                scores[uid] = score
        ranks.append(scores)
    pots = build_pots(h)
    for pot in pots:
        eligible = pot['eligible']
        require(bool(eligible),'POT_INVARIANT','底池资格异常，停止结算',503)
        pot.update(runs=[], awards={}, winners=[])
        half, remainder = divmod(pot['amount'], len(boards))
        for index, scores in enumerate(ranks):
            share = half + (index < remainder)
            if not share:
                continue
            best_score = max((scores.get(u, ()) for u in eligible))
            winners = [u for u in circular(h,h['button']) if u in eligible and scores.get(u, ()) == best_score]
            base, odd = divmod(share, len(winners))
            awards = {u: base + (i < odd) for i,u in enumerate(winners)}
            pot['runs'].append(dict(amount=share, winners=winners, awards=awards))
            for u,n in awards.items():
                if u not in pot['winners']:
                    pot['winners'].append(u)
                pot['awards'][u] = pot['awards'].get(u,0) + n
        for u,n in pot['awards'].items():
            if n:
                transfer(h,h['players'][u],n,'POT_AWARD')
                h['players'][u]['payout'] += n
                h['pot'] -= n
    h['pots']=pots
    for p in h['players'].values(): p['net']=p['payout']+p['refund']-p['gross']
    require(h['pot']==0 and sum(p['net'] for p in h['players'].values())==0,'CONSERVATION','结算守恒异常',503)
    h.update(status='SETTLED',actor=None,actionDeadline=None)

def next_street(h,now):
    refund_excess(h)
    h['burn'].extend(draw(h,1))
    count=3 if h['status']=='PREFLOP' else 1
    deal_from=max(now,h.get('dealUntil',0),h.get('boardUntil',0))
    h.setdefault('boardDealtAt',[]).extend(deal_from+i*.38 for i in range(count))
    h['boardUntil']=deal_from+(count-1)*.38+.48
    h['board'].extend(draw(h,count))
    h['status']={'PREFLOP':'FLOP','FLOP':'TURN','TURN':'RIVER'}[h['status']]
    h['currentBet']=0; h['lastRaise']=h['bb']
    for p in h['players'].values(): p.update(street=0,actedAt=None,reopen=h['bb'])

def advance(h, after_seat, now):
    while True:
        alive=[p for p in h['players'].values() if not p['folded']]
        if len(alive)==1: settle(h); return
        actors=[p for p in alive if movable(p)]
        # One stack still owes a decision when facing an all-in bet.
        pending=[u for u in circular(h,after_seat) if needs_action(h,h['players'][u])]
        if len(actors)<=1:
            pending=[u for u in pending if h['players'][u]['street']<h['currentBet']]
        if pending:
            set_actor(h,pending[0],now); return
        if h['status']=='RIVER': settle(h); return
        if len(actors)<=1:
            refund_excess(h)
            h.update(status='VOTING', actor=None, actionDeadline=None,
                     votes={}, voteDeadline=max(now,h.get('dealUntil',0),h.get('boardUntil',0))+15)
            return
        next_street(h,now); after_seat=h['button']

def begin_runout(h, count, now):
    for p in h['players'].values():
        if not p['folded']:
            p['revealed'] = True
    if count == 2:
        h['secondBoard'] = list(h['board'])
        h['secondBoardDealtAt'] = list(h['boardDealtAt'])
    h.update(status='RUNOUT', sharedCount=len(h['board']), nextCardAt=now+3)


def vote_runs(h, uid, count, now):
    require(h['status']=='VOTING' and now<h['voteDeadline'], 'VOTE_CLOSED','投票已结束')
    require(uid in h['players'] and not h['players'][uid]['folded'], 'NOT_ELIGIBLE','仅争池玩家可投票')
    require(type(count) is int and count in (1,2), 'INVALID_VOTE','请选择发一次或两次',422)
    require(uid not in h['votes'], 'ALREADY_VOTED','已投票')
    h['votes'][uid] = count
    if count == 1 or len(h['votes']) == sum(not p['folded'] for p in h['players'].values()):
        begin_runout(h,count,now)


def tick_runout(h, now):
    if h['status']=='VOTING' and now>=h['voteDeadline']:
        begin_runout(h,1,now)
        return True
    if h['status']!='RUNOUT' or now<h['nextCardAt']:
        return False
    second = len(h['board']) == 5
    board = h['secondBoard'] if second else h['board']
    times = h['secondBoardDealtAt'] if second else h['boardDealtAt']
    if len(board) in (0,3,4):
        h['burn'].extend(draw(h,1))
    count = 3 if second and not board else 1
    board.extend(draw(h,count))
    times.extend([now]*count)
    h.update(boardUntil=now+.48, nextCardAt=now+3)
    if len(board)==5 and (second or 'secondBoard' not in h):
        settle(h)
    return True


def start_hand(stacks, button, config, now, deck=None, hand_id=None):
    """stacks: (user id, fixed seat, stack). Deck injection exists only in Python tests."""
    require(2<=len(stacks)<=12,'INVALID_PLAYERS','需要2～12名玩家',422)
    ordered=sorted(stacks,key=lambda x:x[1])
    h=dict(id=hand_id or str(uuid.uuid4()),status='PREFLOP',button=button,bb=config['bigBlind'],
           sb=config['smallBlind'],timeout=config['actionTimeoutSeconds'],deck=deck or shuffled(),cursor=0,
           burn=[],board=[],players={},pot=0,pots=[],transfers=[],actions=[],actor=None,
           currentBet=config['bigBlind'],lastRaise=config['bigBlind'],turnToken=None,actionDeadline=None)
    for uid,seat,stack in ordered:
        h['players'][uid]=dict(id=uid,seat=seat,stack=stack,initial=stack,hole=[],street=0,committed=0,
                               gross=0,folded=False,actedAt=None,reopen=h['bb'],timeouts=0,payout=0,refund=0,net=0,revealed=False,rankName='',lastAction='')
    order=circular(h,button)
    h.update(cutStartedAt=now,dealStartedAt=now+.7,dealOrder=order,dealInterval=.16,dealUntil=now+.7+(len(order)*2-1)*.16+.48,boardDealtAt=[],boardUntil=0)
    for _ in range(2):
        for uid in order: h['players'][uid]['hole'].extend(draw(h,1))
    if len(ordered)==2:
        sb=None; bb=order[0]; h['sb']=0
    else: sb,bb=order[:2]
    h['sbSeat']=h['players'][sb]['seat'] if sb else None; h['bbSeat']=h['players'][bb]['seat']
    for uid,n in ((sb,h['sb']),(bb,h['bb'])):
        if uid is None: continue
        p=h['players'][uid]; pay(h,p,min(n,p['stack']),'POST_BLIND'); p['lastAction']='小盲' if uid==sb else '大盲'
    advance(h,h['bbSeat'],now)
    return h

def act(h, uid, action, target, now, automatic=False):
    require(h['actor']==uid,'NOT_YOUR_TURN','还没轮到你行动')
    p=h['players'][uid]; l=legal(h,uid)
    require(action in l['actions'],'ILLEGAL_ACTION','当前不允许此操作',422)
    call=int(l['toCall']); invested=0
    if action=='FOLD': p['folded']=True
    elif action=='CHECK': pass
    elif action=='CALL': invested=min(call,p['stack'])
    else:
        total=p['street']+p['stack'] if action=='ALL_IN' else amount(target)
        require(total>p['street'] and total<=int(l['maxRaiseTo']),'INVALID_AMOUNT','下注超出可用余额',422)
        if total>h['currentBet']:
            require(l['raiseAllowed'],'ILLEGAL_RAISE','不足额全下尚未重新开放你的加注权',422)
            require(total>=int(l['minRaiseTo']) or total==int(l['maxRaiseTo']),'ILLEGAL_RAISE','加注低于最小加注额',422)
            increment=total-h['currentBet']
            if increment>=h['lastRaise']: h['lastRaise']=increment
            h['currentBet']=total
        else:
            require(action=='ALL_IN' and total<=h['currentBet'],'ILLEGAL_RAISE','下注必须超过当前注额',422)
        invested=total-p['street']
    if invested: pay(h,p,invested)
    p['actedAt']=h['currentBet']; p['reopen']=h['lastRaise']
    p['timeouts']=p['timeouts']+1 if automatic else 0
    p['lastAction']={'FOLD':'弃牌','CHECK':'过牌','CALL':'跟注','BET_TO':'下注','RAISE_TO':'加注','ALL_IN':'全下'}[action]+(' · 超时' if automatic else '')
    h['actions'].append(dict(userId=uid,action=action,amount=invested,targetTotal=p['street'],automatic=automatic,allIn=bool(invested and not p['stack'])))
    advance(h,p['seat'],now)
    return h

def force_fold(h,uid,now):
    p=h['players'][uid]
    if h['status'] in ('VOTING','RUNOUT') or p['folded'] or not p['stack']: return
    if h['actor']==uid: act(h,uid,'FOLD',None,now); return
    p['folded']=True; p['lastAction']='退出弃牌'
    h['actions'].append(dict(userId=uid,action='FOLD',amount=0,targetTotal=p['street'],automatic=True))
    if sum(not x['folded'] for x in h['players'].values())==1: settle(h)
    elif sum(movable(x) for x in h['players'].values())<=1: advance(h,p['seat'],now)

def can_reveal_player(h, uid):
    if not h or h['status']!='SETTLED': return False
    return uid in h['players'] and not h['players'][uid]['revealed']

def reveal_player(h, uid):
    require(can_reveal_player(h,uid),'REVEAL_NOT_ALLOWED','只能在本手结束后选择展示自己的手牌')
    h['players'][uid]['revealed']=True

def filtered_hand(h, uid):
    if not h: return None
    out={k:h[k] for k in ('id','status','button','bb','sb','sbSeat','bbSeat','board','pot','pots','actor','currentBet','lastRaise','turnToken','actionDeadline')}
    for k in ('cutStartedAt','dealStartedAt','dealOrder','dealInterval','dealUntil','boardDealtAt','boardUntil','actionStartsAt'):
        if k in h: out[k]=h[k]
    for key in ('secondBoard','secondBoardDealtAt','sharedCount','resultStartedAt'):
        if key in h:
            out[key]=h[key]
    if h['status']=='RUNOUT':
        out['nextCardAt']=h['nextCardAt']
    if h['status']=='VOTING':
        out['vote']=dict(deadline=h['voteDeadline'], cast=len(h['votes']),
                         eligible=sum(not p['folded'] for p in h['players'].values()),
                         mine=h['votes'].get(uid))
    out['actionCount']=len(h['actions'])
    last = h['actions'][-1] if h['actions'] else {}
    out['latestAction']='ALL_IN' if last.get('allIn') else last.get('action')
    out['players']={}
    for u,p in h['players'].items():
        q={k:v for k,v in p.items() if k not in ('actedAt','reopen','hole')}
        visible = u==uid or p['revealed']
        q['hole']=p['hole'] if visible else [None,None]
        if not visible:
            q.pop('showdown',None)
        out['players'][u]=q
    out['legalActions']=legal(h,uid)
    out['canShowCards']=can_reveal_player(h,uid)
    out['actionTimeoutSeconds']=h['timeout']
    return out

def validate_config(c):
    require(set(c)==set(DEFAULT_CONFIG),'INVALID_CONFIG','配置字段不完整',422)
    require(all(type(v) is int for v in c.values()),'INVALID_CONFIG','配置必须为整数',422)
    require(0<c['smallBlind']<=LIMIT//40 and c['bigBlind']==2*c['smallBlind'] and
            20*c['bigBlind']<=c['minBuyIn']<=LIMIT,'INVALID_CONFIG','大盲须为小盲两倍，最低买入须至少为20倍大盲',422)
    for k,lo,hi in [('actionTimeoutSeconds',10,120),('readyTimeoutSeconds',5,60),('resultDisplaySeconds',3,20),('startCountdownSeconds',1,10),('maxSeats',2,12)]:
        require(lo<=c[k]<=hi,'INVALID_CONFIG',f'{k} 范围 {lo}～{hi}',422)
