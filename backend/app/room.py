import secrets
from .game import *

AWAY_SECONDS = 300

def playing_seats(r):
    return [seat for seat in r['seats'].values() if not seat.get('awayUntil')]

def reserve(seat, now):
    seat.update(awayUntil=now+AWAY_SECONDS,ready=False,readyDeadline=None,sitOut=False)

def member(r,uid,now):
    if uid not in r['members']:
        r['members'][uid]=dict(inRoom=True,epoch=0,online=False,lastSeen=now,disconnectedAt=now,leaveRequested=False)
    return r['members'][uid]

def cancel_start(r):
    if r['phase']=='STARTING': r.update(phase='WAITING',deadline=None)

def reevaluate(r,users,now):
    if r['phase'] not in ('WAITING','STARTING'): return
    seats=playing_seats(r)
    eligible=len(seats)>=2 and all(s['ready'] and r['members'][s['userId']]['online'] and
                r['members'][s['userId']]['inRoom'] and not s['sitOut'] and
                users[s['userId']].balance>=r['config']['bigBlind'] and not users[s['userId']].disabled and not users[s['userId']].deleted for s in seats)
    if not eligible or r['paused'] or r.get('maintenance') or now<r.get('recoveryUntil',0): cancel_start(r); return
    if r['phase']=='WAITING': r.update(phase='STARTING',deadline=now+r['config']['startCountdownSeconds'])

def on_settled(r,now):
    if r['phase']=='PLAYING' and r['hand']['status']=='SETTLED':
        h=r['hand']
        start=max(now,h.get('boardUntil',0),h.get('dealUntil',0))
        pages=sum(len(p.get('showdown',[])) for p in h['players'].values())
        h['resultStartedAt']=start
        r.update(phase='RESULT',deadline=start+max(r['config']['resultDisplaySeconds'],pages*2))
        for seat in r['seats'].values():
            uid=seat['userId']
            if uid in h['players']:
                if seat.pop('awayAfterHand',False):
                    reserve(seat,now)
                    continue
                member_state=r['members'][uid]
                seat['ready']=bool(member_state['online'] and member_state['inRoom'] and
                                   not seat['sitOut'] and h['players'][uid]['stack']>=r['config']['bigBlind'])
                seat['readyDeadline']=None
        log(r,'本手结算完成，展示结果')

def command(r,users,uid,c,payload,now):
    u=users[uid]; m=member(r,uid,now); s=seat_for(r,uid); c=c.upper()
    if c=='ENTER_ROOM':
        require(sum(m['online'] and m['inRoom'] for m in r['members'].values())<50 or m['inRoom'],'ROOM_FULL','房间已满（50人）')
        m.update(inRoom=True,leaveRequested=False)
    else:
        require(m['inRoom'],'NOT_IN_ROOM','请先重新进入房间')
        if c=='TAKE_SEAT':
            require(not involved(r,uid),'HAND_IN_PROGRESS','本手参与者不能换座')
            no=payload.get('seatNo')
            require(type(no) is int and 1<=no<=r['config']['maxSeats'],'INVALID_SEAT','座位号无效',422)
            require(str(no) not in r['seats'],'SEAT_TAKEN','该座位已被占用')
            require(not s,'ALREADY_SEATED','你已有座位')
            cancel_start(r)
            r['seats'][str(no)]=dict(userId=uid,seatNo=no,ready=False,readyDeadline=now+r['config']['readyTimeoutSeconds'],waiting=r['phase'] in ('PLAYING','RESULT'),sitOut=False)
        elif c in ('AWAY','RETURN'):
            require(s is not None,'NO_SEAT','请先选择空座')
            away=bool(s.get('awayUntil') or s.get('awayAfterHand'))
            require(away == (c=='RETURN'),'AWAY_CONFLICT','暂离状态已变化')
            if involved(r,uid):
                s['awayAfterHand']=c=='AWAY'
                if c=='AWAY': s['sitOut']=False
            elif c=='AWAY':
                cancel_start(r)
                reserve(s,now)
            else:
                s.pop('awayUntil')
                deadline=max(now,r['deadline']) if r['phase']=='RESULT' else now
                s.update(ready=False,readyDeadline=deadline+r['config']['readyTimeoutSeconds'],
                         waiting=r['phase'] in ('PLAYING','RESULT'))
        elif c in ('READY','CANCEL_READY'):
            require(s is not None,'NO_SEAT','请先选择空座')
            require(not s.get('awayUntil'),'AWAY','请先返回牌桌')
            require(not involved(r,uid),'HAND_IN_PROGRESS','对局中不能更改准备')
            if c=='READY':
                require(u.balance>=r['config']['bigBlind'],'INSUFFICIENT_CHIPS','筹码不足，请买入或观战',422)
                s.update(ready=True,readyDeadline=None,sitOut=False)
            else:
                deadline=max(now,r['deadline'] or now) if r['phase']=='RESULT' else now
                s.update(ready=False,readyDeadline=deadline+r['config']['readyTimeoutSeconds'])
        elif c in ('LEAVE_SEAT','SPECTATE','LEAVE_ROOM'):
            if s and not s.get('awayUntil'): cancel_start(r)
            if involved(r,uid):
                if s: s.update(sitOut=True,awayAfterHand=False)
                if c=='LEAVE_ROOM': force_fold(r['hand'],uid,now)
            elif s: del r['seats'][str(s['seatNo'])]
            if c=='LEAVE_ROOM': m.update(inRoom=False,leaveRequested=True)
        elif c=='SHOW_CARDS':
            reveal_player(r.get('hand'),uid)
            log(r,f'{u.nickname} 选择亮出手牌')
        elif c=='VOTE_RUNS':
            require(active(r),'NO_ACTIVE_HAND','牌局已结束')
            vote_runs(r['hand'],uid,payload.get('count'),now)
        elif c=='ACT':
            require(involved(r,uid),'NO_ACTIVE_HAND','你未参与当前手牌')
            act(r['hand'],uid,payload.get('action'),payload.get('targetTotal'),now)
            action=r['hand']['actions'][-1]
            label=r['hand']['players'][uid]['lastAction']
            log(r,f'{u.nickname} {label} · 本次 {action["amount"]} · 本轮 {action["targetTotal"]}')
        else: raise RuleError('UNKNOWN_COMMAND','不支持的命令',422)
    on_settled(r,now)
    reevaluate(r,users,now)

def tick(r,users,now):
    if now<r.get('recoveryUntil',0) or r.get('maintenance'): return False
    changed=False
    if r.get('recoveryUntil'):
        r['recoveryUntil']=0; changed=True
    for uid,m in r['members'].items():
        if m['online'] and now-m['lastSeen']>=30:
            m.update(online=False,disconnectedAt=now); s=seat_for(r,uid)
            if s and not involved(r,uid): s['ready']=False
            changed=True
    for no,s in list(r['seats'].items()):
        uid=s['userId']; m=r['members'][uid]
        if involved(r,uid): continue
        if s.get('awayUntil'):
            if now>=s['awayUntil'] or m['leaveRequested'] or users[uid].disabled or users[uid].deleted:
                del r['seats'][no]
                changed=True
            continue
        if (not m['online'] and now-(m.get('disconnectedAt') or now)>=60) or m['leaveRequested'] or users[uid].disabled or users[uid].deleted or (m['online'] and not s['ready'] and s['readyDeadline'] and now>=s['readyDeadline']):
            del r['seats'][no]; cancel_start(r); changed=True
    if active(r):
        h=r['hand']
        if tick_runout(h,now):
            on_settled(r,now); changed=True
        elif h['actor'] and now>=h['actionDeadline']:
            uid=h['actor']; l=legal(h,uid)
            act(h,uid,'CHECK' if 'CHECK' in l['actions'] else 'FOLD',None,now,True)
            if h['players'][uid]['timeouts']>=2:
                s=seat_for(r,uid)
                if s: s['sitOut']=True
            log(r,f'{users[uid].nickname} 行动超时，自动'+('过牌' if 'CHECK' in l['actions'] else '弃牌'))
            on_settled(r,now); changed=True
    elif r['phase']=='RESULT' and now>=r['deadline']:
        h=r['hand']; r.update(phase='WAITING',deadline=None)
        for no,s in list(r['seats'].items()):
            uid=s['userId']; m=r['members'][uid]; u=users[uid]
            if s.get('awayUntil'): continue
            if s['sitOut'] or m['leaveRequested'] or u.disabled or u.deleted or (not m['online'] and now-(m.get('disconnectedAt') or now)>=60):
                del r['seats'][no]; continue
            if uid in h['players']:
                s['ready']=s['ready'] and m['online'] and m['inRoom'] and u.balance>=r['config']['bigBlind']
                s['readyDeadline']=None if s['ready'] else now+r['config']['readyTimeoutSeconds']
            s['waiting']=False
        changed=True
    before=(r['phase'],r['deadline']); reevaluate(r,users,now)
    if before!=(r['phase'],r['deadline']): changed=True
    if r['phase']=='STARTING' and now>=r['deadline']:
        seats=sorted(playing_seats(r),key=lambda x:x['seatNo'])
        previous=r['previousButton']
        button=secrets.choice(seats)['seatNo'] if previous is None else min(seats,key=lambda s:(s['seatNo']-previous-1)%12)['seatNo']
        h=start_hand([(s['userId'],s['seatNo'],users[s['userId']].balance) for s in seats],button,r['config'],now)
        r.update(phase='PLAYING',deadline=None,hand=h,previousButton=button,sequence=r['sequence']+1)
        log(r,f'第 {r["sequence"]} 手开始 · 庄家 {button} 号位')
        on_settled(r,now); changed=True
    return changed
