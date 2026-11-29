import copy
import time
import uuid
from sqlalchemy import select, delete, func
from .db import User,Room,Hand,Action,Account,Ledger,Seat,Outbox,utcnow
from .game import require, new_room, active

def load(db):
    row=db.execute(select(Room).where(Room.id==1).with_for_update()).scalar_one()
    # A preceding auth read must not cache an old balance while waiting for the row.
    db.expire_all()
    return row,copy.deepcopy(row.snapshot)

def account(db,key):
    a=db.get(Account,key)
    if not a:
        a=Account(id=key,balance=0); db.add(a); db.flush()
    return a

def move(db,uid,delta,other,kind,hand_id=None,actor=None,reason='',request_id=None):
    u=db.get(User,uid); p=account(db,'player:'+uid); o=account(db,other)
    require(u.balance==p.balance,'LEDGER_MISMATCH','账本与余额不一致',503)
    group=str(uuid.uuid4())
    for a,d in [(p,delta),(o,-delta)]:
        before=a.balance; a.balance+=d
        require(a.id=='system' or a.balance>=0,'NEGATIVE_ACCOUNT','账户余额不足',422)
        db.add(Ledger(transfer_group_id=group,account=a.id,user_id=uid,hand_id=hand_id,type=kind,
                      delta=d,before=before,after=a.balance,actor_id=actor,reason=reason,request_id=request_id))
    u.balance+=delta; u.balance_version+=1

def assert_hand(db,h):
    if not h: return
    require(isinstance(h,dict) and {'id','status','deck','cursor','burn','board','players','pot'}<=set(h),'CORRUPT_SNAPSHOT','手牌快照字段缺失',503)
    require(isinstance(h['players'],dict) and all(isinstance(p,dict) and {'initial','stack','hole'}<=set(p) for p in h['players'].values()),'CORRUPT_SNAPSHOT','参与者快照字段缺失',503)
    require(h['status'] in ('PREFLOP','FLOP','TURN','RIVER','VOTING','RUNOUT','SETTLED','VOID'),'CORRUPT_SNAPSHOT','手牌阶段异常',503)
    if h['status']=='VOID':
        require(h['pot']==0 and account(db,'pot:'+h['id']).balance==0,'LEDGER_MISMATCH','作废手牌底池未清空',503)
        require(sum(p['initial'] for p in h['players'].values())==sum(p['stack'] for p in h['players'].values()),'CONSERVATION','作废退款不守恒',503)
        return
    require(len(h['deck'])==52 and len(set(h['deck']))==52 and 0<=h['cursor']<=52,'CORRUPT_DECK','牌序快照损坏',503)
    used=h['burn']+h['board']+[c for p in h['players'].values() for c in p['hole']]
    if 'secondBoard' in h:
        shared=h['sharedCount']
        require(shared in (0,3,4) and h['secondBoard'][:shared]==h['board'][:shared],
                'CORRUPT_DECK','公共牌前缀不一致',503)
        used+=h['secondBoard'][shared:]
    require(len(used)==len(set(used)) and len(used)==h['cursor'] and set(used)==set(h['deck'][:h['cursor']]),'CORRUPT_DECK','发牌游标损坏',503)
    require(sum(p['initial']+p.get('topUp',0) for p in h['players'].values())==sum(p['stack'] for p in h['players'].values())+h['pot'],'CONSERVATION','手牌筹码不守恒',503)
    pot=account(db,'pot:'+h['id'])
    require(pot.balance==h['pot'],'LEDGER_MISMATCH','托管余额不匹配',503)
    if h['status'] not in ('SETTLED','VOID'):
        for uid,p in h['players'].items():
            require(db.get(User,uid).balance==p['stack'],'LEDGER_MISMATCH','在桌余额不匹配',503)

def save(db,row,r,kind='ROOM_UPDATED',actor=None,request_id=None):
    h=r.get('hand')
    if h and not r.get('maintenance') and (h.get('transfers') or not db.get(Hand,h['id']) or db.get(Hand,h['id']).snapshot!=h):
        transfers=h.pop('transfers',[])
        for t in transfers:
            require(db.get(User,t['userId']).balance==t['before'],'LEDGER_MISMATCH','下注余额版本不匹配',503)
            move(db,t['userId'],t['delta'],'pot:'+h['id'],t['type'],h['id'],actor,t['type'],request_id)
        h['transfers']=[]
        old=db.get(Hand,h['id'])
        if h['status']=='SETTLED' and (not old or old.status!='SETTLED'):
            for uid,p in h['players'].items():
                db.get(User,uid).profit+=p['net']
        if old:
            require(not(old.status in ('SETTLED','VOID') and h['status'] not in ('SETTLED','VOID')),'ALREADY_SETTLED','手牌已结算')
            previous=len(old.snapshot.get('actions',[]))
            old.status=h['status']; old.snapshot=copy.deepcopy(h)
            if h['status'] in ('SETTLED','VOID') and not old.settled_at: old.settled_at=utcnow()
        else:
            old=Hand(id=h['id'],sequence_no=r['sequence'],status=h['status'],snapshot=copy.deepcopy(h))
            previous=0; db.add(old); db.flush()
        for i,a in enumerate(h['actions'][previous:],previous): db.add(Action(hand_id=h['id'],action_index=i,data=a))
        assert_hand(db,h)
    seats_changed=row.snapshot.get('seats')!=r['seats']
    r['version']=row.version+1; row.version=r['version']; row.snapshot=copy.deepcopy(r); row.updated_at=utcnow()
    if seats_changed:
        db.execute(delete(Seat))
        for no,s in r['seats'].items(): db.add(Seat(seat_no=int(no),user_id=s['userId'],data=s))
    db.add(Outbox(room_version=r['version'],event_type=kind)); db.flush()

def audit_ledger(db):
    from .db import Base
    require((db.scalar(select(func.sum(Account.balance))) or 0)==0,'LEDGER_MISMATCH','总账不平',503)
    for uid,balance in db.execute(select(User.id,User.balance)):
        require(account(db,'player:'+uid).balance==balance,'LEDGER_MISMATCH','用户余额与账本不一致',503)
    for key,balance in db.execute(select(Account.id,Account.balance)):
        require(key=='system' or balance>=0,'LEDGER_MISMATCH','非系统账户出现负值',503)
        previous=0
        for before,delta,after in db.execute(select(Ledger.before,Ledger.delta,Ledger.after).where(Ledger.account==key).order_by(Ledger.id)):
            require(before==previous and before+delta==after,'LEDGER_MISMATCH','流水前后余额断链',503)
            previous=after
        total=db.scalar(select(func.sum(Ledger.delta)).where(Ledger.account==key)) or 0
        require(total==balance,'LEDGER_MISMATCH','流水与账户不一致',503)
    for group,total,count in db.execute(select(Ledger.transfer_group_id,func.sum(Ledger.delta),func.count()).group_by(Ledger.transfer_group_id)):
        require(total==0 and count==2,'LEDGER_MISMATCH','转账分录不平',503)
    row=db.get(Room,1)
    if row:
        require(row.snapshot.get('phase') in ('WAITING','STARTING','PLAYING','RESULT'),'CORRUPT_SNAPSHOT','房间阶段异常',503)
        h=row.snapshot.get('hand')
        for key,balance in db.execute(select(Account.id,Account.balance).where(Account.id.like('pot:%'),Account.balance!=0)):
            require(h and key=='pot:'+h['id'] and h['status'] not in ('SETTLED','VOID') and balance==h['pot'],'LEDGER_MISMATCH','非活动手牌仍有托管余额',503)
        assert_hand(db,h)
