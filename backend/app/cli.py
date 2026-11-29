"""Maintenance requires exclusive PostgreSQL room ownership (stop app first)."""
import argparse
import copy
import sys
from sqlalchemy import text,select,func
from .db import engine,DB,Hand,Room,Audit,User,Ledger
from .persistence import load,save,audit_ledger,move,account
from .game import require,RuleError,log

def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('check-ledger')
    p=sub.add_parser('void-hand');p.add_argument('--hand-id',required=True);p.add_argument('--reason',required=True)
    args=parser.parse_args()
    try:
        with engine.connect() as owner:
            require(owner.execute(text('SELECT pg_try_advisory_lock(82744501)')).scalar(),'INSTANCE_RUNNING','请先停止 app 服务后执行维护',503)
            with DB.begin() as db:
                if args.command=='check-ledger':
                    audit_ledger(db);print('账本、余额及托管校验通过');return
                require(1<=len(args.reason.strip())<=500,'REASON_REQUIRED','必须提供原因')
                row,r=load(db);h=db.get(Hand,args.hand_id)
                require(h is not None and r['hand'] and r['hand']['id']==h.id,'HAND_NOT_FOUND','仅可作废当前活动手牌')
                require(h.status not in ('SETTLED','VOID'),'ALREADY_SETTLED','已结算/作废，拒绝再次退款')
                # Trust paired durable ledger, never guess from a broken snapshot.
                rows=db.execute(select(Ledger.user_id,func.sum(Ledger.delta)).where(Ledger.hand_id==h.id,Ledger.account.like('player:%')).group_by(Ledger.user_id)).all()
                rows=[(uid,int(n)) for uid,n in rows]
                require(bool(rows),'NO_TRUSTED_CONTRIBUTIONS','无可信持久投入，拒绝自动退款')
                require(all(n<=0 for uid,n in rows),'INVALID_CONTRIBUTIONS','投入记录异常，保留现场')
                total=-sum(n for uid,n in rows);pot=account(db,'pot:'+h.id)
                require(pot.balance==total and total>0,'LEDGER_MISMATCH','投入与托管不符，保留现场')
                for uid,n in rows:move(db,uid,-n,'pot:'+h.id,'HAND_VOID_REFUND',h.id,'terminal',args.reason)
                original=copy.deepcopy(h.snapshot)
                ps=original.get('players',{})
                require(isinstance(ps,dict) and all(uid in ps for uid,n in rows),'INVALID_PARTICIPANTS','参与者记录不足，保留现场')
                snap=copy.deepcopy(original)
                # Preserve the original secret snapshot for forensic recovery; never included in filtering.
                snap.update(status='VOID',pot=0,actor=None,actionDeadline=None,transfers=[],deck=[],cursor=0,burn=[],board=[],pots=[],voidOriginal=original)
                for key in ('secondBoard','secondBoardDealtAt','sharedCount','votes','voteDeadline','nextCardAt'):
                    snap.pop(key,None)
                for uid,p in snap['players'].items():
                    p.pop('showdown',None)
                    p.pop('topUp',None)
                    gross=-int(db.scalar(select(func.sum(Ledger.delta)).where(Ledger.hand_id==h.id,Ledger.account=='player:'+uid,Ledger.type.in_(['POST_BLIND','BET']))) or 0)
                    refunded=db.get(User,uid).balance
                    p.update(stack=refunded,initial=refunded,committed=0,street=0,gross=gross,refund=gross,payout=0,net=0,revealed=False,hole=p.get('hole',[None,None]))
                r.update(hand=snap,phase='RESULT',deadline=0,paused=True,maintenance=None,recoveryUntil=0)
                for s in r['seats'].values():s.update(ready=False,sitOut=True)
                log(r,'手牌已由终端作废并退回实际净投入；等待管理员恢复')
                save(db,row,r,'HAND_VOID')
                db.add(Audit(actor_id='terminal',operation='VOID_HAND',target_id=h.id,data={'reason':args.reason,'refunded':str(total)}))
                audit_ledger(db)
                print('已原子作废并退款；房间保持暂停')
    except RuleError as e:
        print(f'{e.code}: {e.message}',file=sys.stderr);sys.exit(1)
if __name__=='__main__':main()
