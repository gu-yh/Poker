import asyncio
import copy
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import threading
from functools import wraps
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select, text, update, func, delete
from sqlalchemy.exc import SQLAlchemyError
from .db import DB, engine, User, Session, Room, Hand, Action, Account, Ledger, Command, Outbox, Audit, utcnow
from .persistence import load, save, move, audit_ledger
from . import game, room
from .bootstrap import ensure_admin
from .avatars import parse_avatar
from .game import require, RuleError

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s %(message)s')
logger=logging.getLogger('holdem')
lock=asyncio.Lock()
chip_locks={}
publish_lock=asyncio.Lock()
publish_task=None
publish_pending=False
ph=PasswordHasher(time_cost=2,memory_cost=19456,parallelism=1)
connections={}
ready=False
owner=None
last_command=None
rates=defaultdict(deque)
buckets={}
SECRET=os.environ.get('SESSION_SECRET','development-only-change-me')
COOKIE='holdem_session'

def sid_hash(s): return hmac.new(SECRET.encode(),s.encode(),hashlib.sha256).hexdigest()
def ok(data=None,version=None):
    out=dict(ok=True,data=data)
    if version is not None: out['roomVersion']=version
    return out

def fail(e): return JSONResponse(dict(ok=False,error=dict(code=e.code,message=e.message)),status_code=e.status)
def serialize(x):
    if hasattr(x,'isoformat'): return x.isoformat()
    raise TypeError(type(x).__name__)

def money_json(v,key=''):
    """Amounts on the wire are strings; identifiers/versions/timestamps stay numbers."""
    money_keys={'balance','stack','initial','street','committed','gross','payout','refund','net','pot','currentBet','lastRaise','bb','sb','amount','delta','before','after','smallBlind','bigBlind','minBuyIn','targetTotal','topUp'}
    if isinstance(v,dict):
        return {k:({u:str(n) for u,n in val.items()} if k=='awards' else money_json(val,k)) for k,val in v.items()}
    if isinstance(v,list): return [money_json(x,key) for x in v]
    return str(v) if type(v) is int and key in money_keys else v

def public_user(u):
    return dict(id=u.id,username=u.username,nickname=u.nickname,avatar=u.avatar,role=u.role,balance=str(u.balance),balanceVersion=u.balance_version,profit=str(u.profit),mustChangePassword=u.must_change_password,disabled=u.disabled,deleted=u.deleted,createdAt=u.created_at.isoformat())

def origin_allowed(origin,host,scheme):
    if not origin: return False
    p=urlparse(origin)
    extra=os.environ.get('ALLOWED_ORIGINS','').split(',')
    return origin in extra or (p.netloc==host and p.scheme==scheme and not p.path)

rate_lock=threading.RLock()
def rate_guard(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        with rate_lock:return fn(*args,**kwargs)
    return wrapped

@rate_guard
def throttle(key,limit,window):
    q=rates[key]; now=time.monotonic()
    while q and q[0]<now-window: q.popleft()
    require(len(q)<limit,'RATE_LIMITED','请求过于频繁，请稍后重试',429)
    q.append(now)

@rate_guard
def command_limit(uid):
    now=time.monotonic(); rate=int(os.environ.get('COMMAND_PER_SECOND','10'));burst=int(os.environ.get('COMMAND_BURST','20'))
    tokens,previous=buckets.get(uid,(burst,now));tokens=min(burst,tokens+(now-previous)*rate)
    require(tokens>=1,'RATE_LIMITED','操作过于频繁，请稍后重试',429)
    buckets[uid]=(tokens-1,now)

def authenticate(db,token,allow_change=False):
    require(bool(token),'AUTH_REQUIRED','请先登录',401)
    s=db.get(Session,sid_hash(token or ''))
    require(s is not None and not s.revoked and s.expires_at>utcnow(),'SESSION_REVOKED','登录已失效，请重新登录',401)
    u=db.get(User,s.user_id)
    require(u is not None and not u.disabled and not u.deleted,'SESSION_REVOKED','账号已停用',401)
    require(allow_change or not u.must_change_password,'MUST_CHANGE_PASSWORD','请先修改初始密码',403)
    return u,s

def auth_request(db,req,allow_change=False,admin=False):
    u,s=authenticate(db,req.cookies.get(COOKIE),allow_change)
    if req.method not in ('GET','HEAD'):
        require(hmac.compare_digest(req.headers.get('x-csrf-token',''),s.csrf),'CSRF_FAILED','安全校验失败，请刷新页面',403)
    if admin: require(u.role=='admin','ADMIN_REQUIRED','需要管理员权限',403)
    return u,s

def make_session(db,u):
    token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
    s=Session(id_hash=sid_hash(token),user_id=u.id,csrf=csrf,expires_at=utcnow()+timedelta(days=7))
    db.add(s); return token,s

def response_session(data,token,request):
    res=JSONResponse(ok(data))
    res.set_cookie(COOKIE,token,max_age=604800,httponly=True,samesite='lax',secure=request.url.scheme=='https' or os.environ.get('COOKIE_SECURE')=='true')
    return res

def revoke(db,uid): db.execute(update(Session).where(Session.user_id==uid).values(revoked=True))

def snapshot(db,r,uid,users=None):
    if users is None: users=all_users(db)
    seats=[]
    for no,s in sorted(r['seats'].items(),key=lambda x:int(x[0])):
        u=users[s['userId']]; m=r['members'].get(u.id,{})
        seats.append(dict(**s,nickname=u.nickname,avatar=u.avatar,balance=str(u.balance),profit=str(u.profit),online=m.get('online',False)))
    m=r['members'].get(uid,{})
    return money_json(dict(phase=r['phase'],version=r['version'],config=r['config'],paused=r['paused'],deadline=r['deadline'],
           resetVersion=r.get('resetVersion',0),sequence=r['sequence'],seats=seats,onlineCount=sum(x['online'] and x['inRoom'] for x in r['members'].values()),
           spectatorCount=sum(x['online'] and x['inRoom'] and not room.seat_for(r,u) for u,x in r['members'].items()),
           logs=r['logs'],hand=None if r.get('maintenance') else game.filtered_hand(r['hand'],uid),me=dict(**public_user(users[uid]),inRoom=m.get('inRoom',True),connectionEpoch=m.get('epoch',0),leaveRequested=m.get('leaveRequested',False)),
           recoveryUntil=r.get('recoveryUntil',0),maintenance=r.get('maintenance'),serverTime=time.time()))

def all_users(db): return {u.id:u for u in db.scalars(select(User))}

def tick_transaction():
    """Caller owns process lock. Reload committed state on every tick; no mutable cache."""
    global last_command
    with DB.begin() as db:
        row,r=load(db); users=all_users(db)
        if room.tick(r,users,time.time()):
            save(db,row,r,'ROOM_UPDATED'); last_command=time.time(); return True
    return False

async def advance_tick():
    return await asyncio.to_thread(tick_transaction)

async def send_one(uid,ws,epoch,token,kind='ROOM_UPDATED',event_id=None):
    try:
        def frame():
            with DB() as db:
                db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
                u,session=authenticate(db,token)
                r=db.get(Room,1).snapshot
                require(r['members'].get(uid,{}).get('epoch')==epoch,'SESSION_REVOKED','牌桌已在其他窗口打开',401)
                data=snapshot(db,r,uid)
            return dict(type=kind,eventId=event_id or f'snapshot-{r["version"]}',roomVersion=r['version'],handId=r['hand']['id'] if r.get('hand') else None,serverTime=time.time(),payload=data)
        msg=await asyncio.to_thread(frame)
        await asyncio.wait_for(ws.send_json(msg),3)
    except RuleError as e:
        try: await ws.send_json(dict(type='SESSION_REVOKED',payload=dict(message=e.message)))
        except Exception: pass
        try: await ws.close(code=4401)
        except Exception: pass
    except Exception:
        try: await ws.close(code=1011)
        except Exception: pass

def broadcast_frames(peers):
    with DB() as db:
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
        event=db.scalar(select(Outbox).order_by(Outbox.id.desc()).limit(1))
        r=db.get(Room,1).snapshot; users=all_users(db)
        sessions={s.id_hash:s for s in db.scalars(select(Session).where(Session.id_hash.in_([sid_hash(conn[2]) for _,conn in peers])))}
        frames=[]
        for uid,(ws,epoch,token) in peers:
            session=sessions.get(sid_hash(token));u=users.get(uid)
            valid=session and session.user_id==uid and not session.revoked and session.expires_at>utcnow() and u and not u.deleted and not u.disabled and not u.must_change_password and r['members'].get(uid,{}).get('epoch')==epoch
            if not valid:
                frames.append((ws,None));continue
            frames.append((ws,dict(type=event.event_type if event else 'ROOM_UPDATED',eventId=str(event.id) if event else f'snapshot-{r["version"]}',roomVersion=r['version'],handId=r['hand']['id'] if r.get('hand') else None,serverTime=time.time(),payload=snapshot(db,r,uid,users))))
        return event.id if event else None,frames

async def deliver_frame(ws,msg):
    try:
        if msg is None:
            await asyncio.wait_for(ws.send_json(dict(type='SESSION_REVOKED',payload=dict(message='登录或牌桌连接已失效，请重新登录'))),1)
            await ws.close(code=4401)
        else: await asyncio.wait_for(ws.send_json(msg),3)
    except Exception:
        try: await ws.close(code=1011)
        except Exception: pass

def mark_published(eid):
    if eid:
        with DB.begin() as db:
            db.execute(update(Outbox).where(Outbox.id<=eid,Outbox.published_at.is_(None)).values(published_at=utcnow()))

async def flush_broadcasts():
    global publish_pending
    try:
        while publish_pending:
            publish_pending=False
            # Coalesce bursts of committed changes into the newest authorized state.
            await asyncio.sleep(.015)
            eid,frames=await asyncio.to_thread(broadcast_frames,list(connections.items()))
            async with publish_lock:
                if frames: await asyncio.gather(*(deliver_frame(ws,msg) for ws,msg in frames))
            await asyncio.to_thread(mark_published,eid)
    except asyncio.CancelledError: raise
    except Exception: logger.exception('broadcast_failed; clients can resync, outbox retained')

def schedule_broadcast():
    global publish_task,publish_pending
    publish_pending=True
    if publish_task is None or publish_task.done(): publish_task=asyncio.create_task(flush_broadcasts())
    return publish_task

async def broadcast():
    await asyncio.shield(schedule_broadcast())

async def recover(db,row,r):
    now=time.time()
    if r.get('maintenance'):
        save(db,row,r,'MAINTENANCE')
        return
    for uid,m in r['members'].items():
        m.update(online=False,lastSeen=now,disconnectedAt=now)
        s=room.seat_for(r,uid)
        if s and not s.get('awayUntil') and not game.involved(r,uid): s.update(ready=False,readyDeadline=now+30+r['config']['readyTimeoutSeconds'])
    if r['version']>0:
        r['recoveryUntil']=now+30
        if game.active(r) and r['hand']['status'] in ('VOTING','RUNOUT'):
            h=r['hand']
            if h['status']=='VOTING':
                h['voteDeadline']=r['recoveryUntil']+15
            else:
                h['nextCardAt']=r['recoveryUntil']+3
        elif game.active(r):
            r['hand']['actionDeadline']=now+30+r['hand']['timeout']
            r['hand']['turnToken']=secrets.token_urlsafe(20)
        elif r['phase']=='RESULT':
            h=r['hand']
            h['resultStartedAt']=r['recoveryUntil']
            pages=sum(len(p.get('showdown',[])) for p in h['players'].values())
            r['deadline']=r['recoveryUntil']+max(pages*2,r['config']['resultDisplaySeconds'])
        elif r['phase']=='STARTING': r.update(phase='WAITING',deadline=None)
    save(db,row,r,'RECOVERY_STARTED')

async def scheduler():
    global ready,owner
    heartbeat=time.monotonic()
    db_failed=False
    while True:
        await asyncio.sleep(0.4)
        try:
            # A dropped advisory-lock connection must be reacquired before advancing.
            owner.execute(text('SELECT 1'))
            async with lock:
                if db_failed:
                    audit_ok=True
                    with DB.begin() as db:
                        row,r=load(db)
                        try: audit_ledger(db)
                        except RuleError:
                            audit_ok=False; r['maintenance']='账本校验失败，请管理员检查'
                        await recover(db,row,r)
                    db_failed=False; ready=audit_ok
                changed=await advance_tick()
            if changed: await broadcast()
            if time.monotonic()-heartbeat>=15:
                heartbeat=time.monotonic()
                # Validate all sessions once per heartbeat in the shared snapshot.
                schedule_broadcast()
                async def ping(ws):
                    try: await asyncio.wait_for(ws.send_json(dict(type='PING',serverTime=time.time())),2)
                    except Exception: pass
                await asyncio.gather(*(ping(ws) for ws,_,_ in list(connections.values())))
        except asyncio.CancelledError: raise
        except SQLAlchemyError:
            ready=False; db_failed=True
            try: owner.close()
            except Exception: pass
            try:
                owner=engine.connect()
                if not owner.execute(text('SELECT pg_try_advisory_lock(82744501)')).scalar():
                    owner.close(); raise RuntimeError('房间已由其他进程接管')
            except SQLAlchemyError: pass
            logger.error('database_unavailable; authority paused')
        except RuleError as e:
            ready=False
            with DB.begin() as db:
                row,r=load(db); r['maintenance']=e.message; r['paused']=True; save(db,row,r,'MAINTENANCE')
            logger.error('room_maintenance code=%s',e.code)
        except Exception:
            ready=False; logger.exception('scheduler_failure')

@asynccontextmanager
async def lifespan(app):
    global ready,owner
    require(SECRET!='development-only-change-me','CONFIG_ERROR','必须设置 SESSION_SECRET',503)
    owner=engine.connect()
    require(owner.execute(text('SELECT pg_try_advisory_lock(82744501)')).scalar(),'INSTANCE_EXISTS','房间已有运行实例',503)
    with DB.begin() as db:
        ensure_admin(db, ph)
        if not db.get(Room,1): db.add(Room(id=1,version=0,snapshot=game.new_room()))
    with DB.begin() as db:
        row,r=load(db)
        try: audit_ledger(db)
        except RuleError as e: r['maintenance']=e.message; r['paused']=True
        await recover(db,row,r)
        ready=not bool(r.get('maintenance'))
    task=asyncio.create_task(scheduler())
    yield
    ready=False; task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    for ws,_,_ in list(connections.values()):
        try: await ws.close(code=1001)
        except Exception: pass
    if publish_task and not publish_task.done():
        publish_task.cancel()
        try: await publish_task
        except asyncio.CancelledError: pass
    owner.close(); engine.dispose()

app=FastAPI(version='1.6.0',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

@app.middleware('http')
async def security(request,call_next):
    started=time.monotonic()
    try:
        if request.method not in ('GET','HEAD','OPTIONS'):
            require(origin_allowed(request.headers.get('origin'),request.headers.get('host'),request.url.scheme),'ORIGIN_REJECTED','请求来源不被允许',403)
            require(int(request.headers.get('content-length','0'))<=65536,'BODY_TOO_LARGE','请求内容过大',413)
            data=b''
            async for chunk in request.stream():
                data+=chunk; require(len(data)<=65536,'BODY_TOO_LARGE','请求内容过大',413)
            request._body=data
            if data:
                try:
                    parsed=json.loads(data)
                    require(isinstance(parsed,dict),'INVALID_JSON','请求正文必须为 JSON 对象',422)
                except (ValueError,UnicodeDecodeError): raise RuleError('INVALID_JSON','请求必须是有效 JSON',422)
        if request.url.path.startswith('/api/v1/admin/'):
            with DB() as db: auth_request(db,request,admin=True)
        response=await call_next(request)
    except RuleError as e: response=fail(e)
    except SQLAlchemyError: response=fail(RuleError('DATABASE_UNAVAILABLE','数据库暂不可用，未提交操作不会生效',503))
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='same-origin'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if request.url.path.startswith('/api'): response.headers['Cache-Control']='no-store'
    logger.info('request method=%s path=%s status=%s ms=%d',request.method,request.url.path,response.status_code,(time.monotonic()-started)*1000)
    return response

@app.exception_handler(RequestValidationError)
async def validation_handler(req,e): return fail(RuleError('INVALID_REQUEST','请求参数格式错误',422))

@app.exception_handler(RuleError)
async def rule_handler(req,e): return fail(e)
@app.exception_handler(SQLAlchemyError)
async def sql_handler(req,e): return fail(RuleError('DATABASE_UNAVAILABLE','数据库暂不可用，请稍后刷新；未提交操作不会生效',503))
@app.exception_handler(Exception)
async def unknown_handler(req,e):
    logger.exception('request_failed')
    return fail(RuleError('INTERNAL_ERROR','服务暂时异常，请刷新后检查结果',500))

@app.get('/health/live')
def live(): return ok({'status':'alive'})
@app.get('/health/ready')
def readiness():
    require(ready,'ROOM_RECOVERING','房间尚未就绪',503)
    with DB() as db: db.execute(text('SELECT 1'))
    return ok({'status':'ready','database':'ok','workerCount':1,'version':app.version})

@app.post('/api/v1/auth/login')
async def login(req:Request):
    data=await req.json(); name=data.get('username',''); pw=data.get('password','')
    require(isinstance(name,str) and isinstance(pw,str) and 1<=len(name)<=32 and 1<=len(pw)<=128,'INVALID_CREDENTIALS','用户名或密码错误',401)
    rate_key=('login',req.client.host,name.lower()); q=rates[rate_key]; now=time.monotonic()
    while q and q[0]<now-300: q.popleft()
    require(len(q)<int(os.environ.get('LOGIN_FAILURE_LIMIT','10')),'RATE_LIMITED','登录失败次数过多，请5分钟后重试',429)
    def transaction():
        with DB.begin() as db:
            # Row locking orders password changes/disable against session creation.
            u=db.scalar(select(User).where(User.normalized_username==name.lower()).with_for_update())
            valid=False
            if u and not u.disabled and not u.deleted:
                try: valid=ph.verify(u.password_hash,pw)
                except (VerifyMismatchError,VerificationError): pass
            require(valid,'INVALID_CREDENTIALS','用户名或密码错误',401)
            token,session=make_session(db,u)
            return token,dict(user=public_user(u),csrfToken=session.csrf)
    try: token,data=await asyncio.to_thread(transaction)
    except RuleError:
        q.append(now);raise
    return response_session(data,token,req)

@app.get('/api/v1/auth/me')
def me(req:Request):
    with DB() as db:
        u,s=auth_request(db,req,True); return ok(dict(user=public_user(u),csrfToken=s.csrf))

@app.post('/api/v1/auth/logout')
async def logout(req:Request):
    async with lock:
        def transaction():
            with DB.begin() as db:
                room_row,room_state=load(db)
                u,s=auth_request(db,req,True); s.revoked=True
        await asyncio.to_thread(transaction)
    await broadcast()
    res=JSONResponse(ok()); res.delete_cookie(COOKIE); return res

@app.post('/api/v1/auth/change-password')
async def change_password(req:Request):
    data=await req.json(); old=data.get('oldPassword',''); pw=data.get('newPassword','')
    require(isinstance(old,str) and isinstance(pw,str) and len(old)<=128 and 8<=len(pw)<=128,'INVALID_PASSWORD','新密码需要8～128个字符',422)
    async with lock:
        def transaction():
            with DB.begin() as db:
                room_row,room_state=load(db)
                u,s=auth_request(db,req,True)
                try: valid=ph.verify(u.password_hash,old)
                except VerificationError: valid=False
                require(valid,'INVALID_PASSWORD','原密码错误',422)
                u.password_hash=ph.hash(pw); u.must_change_password=False; revoke(db,u.id)
                token,s=make_session(db,u); data=dict(user=public_user(u),csrfToken=s.csrf)
            return token,data
        token,data=await asyncio.to_thread(transaction)
    await broadcast()
    return response_session(data,token,req)

@app.get('/api/v1/room/state')
def state(req:Request):
    with DB() as db:
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
        u,_=auth_request(db,req); r=db.get(Room,1).snapshot
        return ok(snapshot(db,r,u.id),r['version'])

def balance_transaction(token,csrf,data,name,rid,digest):
    """Worker-thread transaction. Only commit ordering shares the room row lock."""
    require(ready,'ROOM_RECOVERING','房间维护或恢复中',503)
    with DB.begin() as db:
        row,r=load(db)
        u,session=authenticate(db,token);uid=u.id
        require(hmac.compare_digest(csrf,session.csrf),'CSRF_FAILED','安全校验失败，请重新连接',403)
        m=r['members'].get(uid,{})
        previous=db.scalar(select(Command).where(Command.user_id==uid,Command.request_id==rid))
        if previous:
            require(previous.payload_hash==digest,'IDEMPOTENCY_CONFLICT','相同 requestId 不能更改请求内容')
            return previous.response
        require(data.get('connectionEpoch')==m.get('epoch') and m.get('online'),'STALE_CONNECTION','牌桌连接已被接管或断开，请重新连接')
        require(time.time()>=r.get('recoveryUntil',0),'ROOM_RECOVERING','服务恢复中，请等待重连窗口结束',503)
        require(not r.get('maintenance'),'ROOM_MAINTENANCE','房间维护中',503)
        require(m.get('inRoom'),'NOT_IN_ROOM','请先重新进入房间')
        player=r['hand']['players'][uid] if game.involved(r,uid) else None
        require(not player or (name=='BUY_IN' and player['folded']),
                'HAND_IN_PROGRESS','弃牌后可补码；本手结算后可减码')
        expected=data.get('expectedBalanceVersion')
        require(expected is None or type(expected) is int and expected==u.balance_version,'BALANCE_CONFLICT','你的余额已变化，已同步最新余额，请重新确认金额')
        n=game.amount(data['payload'].get('amount'))
        if name=='BUY_IN':
            require(r['config']['minBuyIn']<=n<=game.LIMIT and u.balance+n<=game.LIMIT,'INVALID_AMOUNT','买入必须达到最低金额且买入后余额不超过10亿',422)
            throttle(('buyin',uid),int(os.environ.get('BUYIN_PER_MINUTE','10')),60)
            move(db,uid,n,'system','BUY_IN',actor=uid,reason='虚拟娱乐筹码买入',request_id=rid)
            if player:
                player['topUp']=player.get('topUp',0)+n
                player['stack']+=n
            game.log(r,f'{u.nickname} 买入 {n}')
        else:
            require(0<n<=u.balance,'INVALID_AMOUNT','减码数量必须大于0且不能超过自己的余额',422)
            move(db,uid,-n,'system','SELF_REDUCE',actor=uid,reason='玩家主动减少虚拟筹码',request_id=rid)
            game.log(r,f'{u.nickname} 减少筹码 {n}')
            seat=game.seat_for(r,uid)
            if seat and not seat.get('awayUntil') and u.balance<r['config']['bigBlind']:
                seat.update(ready=False,readyDeadline=time.time()+r['config']['readyTimeoutSeconds'])
        room.reevaluate(r,all_users(db),time.time())
        save(db,row,r,'BALANCE_UPDATED',uid,rid)
        result=ok(dict(requestId=rid,balance=str(u.balance),balanceVersion=u.balance_version),r['version'])
        db.add(Command(user_id=uid,request_id=rid,payload_hash=digest,response=result))
        return result

async def balance_command(req,data,name,rid,digest):
    global last_command
    def authorize():
        with DB() as db:
            u,_=auth_request(db,req)
            return u.id
    uid=await asyncio.to_thread(authorize)
    command_limit(uid)
    async with chip_locks.setdefault(uid,asyncio.Lock()):
        result=await asyncio.to_thread(balance_transaction,req.cookies.get(COOKIE),req.headers.get('x-csrf-token',''),data,name,rid,digest)
    last_command=time.time()
    logger.info('balance_command requestId=%s version=%s',rid,result.get('roomVersion'))
    schedule_broadcast()
    return result

@app.post('/api/v1/room/commands')
async def commands(req:Request):
    global last_command
    data=await req.json(); payload=data.get('payload',{}); name=data.get('command')
    require(isinstance(payload,dict) and isinstance(name,str),'INVALID_COMMAND','命令格式错误',422)
    name=name.upper()
    rid=data.get('requestId'); require(isinstance(rid,str) and re.fullmatch(r'[A-Za-z0-9_-]{8,100}',rid) is not None,'INVALID_REQUEST_ID','requestId 无效',422)
    digest=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if name in ('BUY_IN','REDUCE_CHIPS'):
        return await balance_command(req,data,name,rid,digest)
    async with lock:
        require(ready,'ROOM_RECOVERING','房间维护或恢复中',503)
        await advance_tick()
        def transaction():
            global last_command
            with DB.begin() as db:
                u,_=auth_request(db,req); uid=u.id
                command_limit(uid)
                row,r=load(db); m=r['members'].get(uid,{})
                old=db.scalar(select(Command).where(Command.user_id==uid,Command.request_id==rid))
                if old:
                    require(old.payload_hash==digest,'IDEMPOTENCY_CONFLICT','相同 requestId 不能更改请求内容')
                    return old.response,None,None
                require(data.get('connectionEpoch')==m.get('epoch') and m.get('online'),'STALE_CONNECTION','牌桌连接已被接管或断开，请重新连接')
                require(time.time()>=r.get('recoveryUntil',0),'ROOM_RECOVERING','服务恢复中，请等待重连窗口结束',503)
                require(not r.get('maintenance'),'ROOM_MAINTENANCE','房间维护中',503)
                require(name=='VOTE_RUNS' or data.get('expectedVersion')==r['version'],'STATE_CONFLICT','牌桌状态已更新，请查看后重新确认')
                users=all_users(db)
                if name in ('SHOW_CARDS','VOTE_RUNS'):
                    require(r.get('hand') and data.get('handId')==r['hand']['id'],'STALE_HAND','手牌已变化')
                if name=='ACT':
                    require(game.active(r) and data.get('handId')==r['hand']['id'],'STALE_HAND','手牌已变化')
                    require(payload.get('turnToken')==r['hand']['turnToken'],'STALE_TURN','行动回合已变化')
                    require(time.time()>=r['hand'].get('actionStartsAt',0),'DEALING','正在逐张发牌，请稍候行动')
                room.command(r,users,uid,name,payload,time.time())
                save(db,row,r,'PLAYER_ACTED' if name=='ACT' else 'ROOM_UPDATED',uid,rid)
                result=ok({'requestId':rid},r['version'])
                db.add(Command(user_id=uid,request_id=rid,payload_hash=digest,response=result))
                last_command=time.time()
                return result,r['hand']['id'] if r['hand'] else None,r['version']
        result,hand_id,room_version=await asyncio.to_thread(transaction)
    logger.info('command requestId=%s handId=%s version=%s',rid,hand_id,room_version)
    await broadcast(); return result

@app.put('/api/v1/me/avatar')
async def change_avatar(req:Request):
    data=await req.json()
    require('avatar' in data,'INVALID_AVATAR','请选择头像',422)
    def transaction():
        with DB.begin() as db:
            user,_=auth_request(db,req)
            throttle(('avatar',user.id),12,60)
            avatar,png=parse_avatar(data['avatar'])
            row,r=load(db)
            user.avatar=avatar
            user.avatar_png=png
            save(db,row,r,'MEMBERS_CHANGED')
            return ok(dict(avatar=avatar))
    result=await asyncio.to_thread(transaction)
    schedule_broadcast()
    return result

@app.get('/api/v1/avatars/{uid}/{digest}')
def avatar_image(req:Request,uid:str,digest:str):
    with DB() as db:
        auth_request(db,req)
        image=db.scalar(select(User.avatar_png).where(User.id==uid,User.avatar==digest,User.deleted==False))
        require(image is not None,'AVATAR_NOT_FOUND','头像不存在',404)
        return Response(image,media_type='image/png')

@app.get('/api/v1/room/standings')
def standings(req:Request,days:int=0):
    require(days in (0,1,7,30),'INVALID_RANGE','时间范围无效',422)
    with DB() as db:
        auth_request(db,req)
        rows=db.execute(text("""
            SELECT users.id, users.nickname, users.avatar, count(*) AS hands,
                   count(*) FILTER (WHERE net > 0) AS wins, sum(net) AS profit,
                   greatest(max(net),0) AS best
            FROM hands
            CROSS JOIN LATERAL json_each(hands.snapshot->'players') AS player
            CROSS JOIN LATERAL (SELECT CAST(player.value->>'net' AS bigint) AS net) AS score
            JOIN users ON users.id=player.key
            WHERE hands.status='SETTLED' AND NOT users.deleted
              AND (:days=0 OR hands.created_at >= now() - :days * interval '1 day')
            GROUP BY users.id ORDER BY profit DESC, wins DESC, users.id
        """),dict(days=days))
        return ok([dict(id=row.id,nickname=row.nickname,avatar=row.avatar,hands=row.hands,
                        wins=row.wins,profit=str(row.profit),best=str(row.best)) for row in rows])

@app.get('/api/v1/room/hands')
def hands(req:Request,page:int=1,before:int|None=None,mine:bool=False,sequence:int|None=None):
    with DB() as db:
        user,_=auth_request(db,req)
        query=select(Hand.id,Hand.sequence_no,Hand.status,Hand.created_at)
        if mine: query=query.where(Hand.snapshot['players'][user.id]['id'].as_string()==user.id)
        if sequence is not None: query=query.where(Hand.sequence_no==sequence)
        if before is not None: query=query.where(Hand.sequence_no<before)
        hs=db.execute(query.order_by(Hand.sequence_no.desc()).offset(max(0,page-1)*20).limit(20))
        return ok([dict(id=h.id,sequence=h.sequence_no,status=h.status,createdAt=h.created_at.isoformat()) for h in hs])
@app.get('/api/v1/room/hands/{hid}')
def hand_detail(hid:str,req:Request):
    with DB() as db:
        u,_=auth_request(db,req); h=db.get(Hand,hid)
        require(h is not None,'HAND_NOT_FOUND','手牌不存在',404)
        return ok(money_json(game.filtered_hand(h.snapshot,u.id)))

@app.get('/api/v1/me/ledger')
def my_ledger(req:Request,page:int=1,beforeId:int|None=None):
    with DB() as db:
        u,_=auth_request(db,req)
        own_hole = Hand.snapshot[('players', u.id, 'hole')]
        query = (select(Ledger, Hand.sequence_no, own_hole)
                 .outerjoin(Hand, Hand.id == Ledger.hand_id)
                 .where(Ledger.account == 'player:' + u.id)
                 .order_by(Ledger.id.desc()))
        if beforeId is not None:
            query = query.where(Ledger.id < beforeId)
        else:
            query = query.offset(max(0, page - 1) * 50)
        result = []
        for entry, sequence, cards in db.execute(query.limit(50)):
            valid_cards = (isinstance(cards, list) and len(cards) == 2
                           and all(isinstance(c, str) and re.fullmatch(r'[2-9TJQKA][cdhs]', c) for c in cards)
                           and cards[0] != cards[1])
            result.append(dict(ledger_json(entry), handSequence=sequence, holeCards=cards if valid_cards else None))
        return ok(result)

def ledger_json(x):
    return dict(id=x.id,group=x.transfer_group_id,userId=x.user_id,handId=x.hand_id,type=x.type,delta=str(x.delta),before=str(x.before),after=str(x.after),reason=x.reason,requestId=x.request_id,createdAt=x.created_at.isoformat())

@app.get('/api/v1/admin/users')
def admin_users(req:Request,search:str='',page:int=1):
    with DB() as db:
        auth_request(db,req,admin=True); r=db.get(Room,1).snapshot
        query=select(User).where(User.deleted==False)
        if search: query=query.where((User.username.ilike('%'+search[:32]+'%'))|(User.nickname.ilike('%'+search[:32]+'%')))
        out=[]
        for u in db.scalars(query.order_by(User.created_at).offset(max(0,page-1)*50).limit(50)):
            m=r['members'].get(u.id,{}); s=game.seat_for(r,u.id)
            out.append(dict(**public_user(u),online=m.get('online',False),seat=s['seatNo'] if s else None,participating=game.involved(r,u.id)))
        return ok(out)

@app.post('/api/v1/admin/users')
async def create_user(req:Request):
    data=await req.json(); name=data.get('username',''); pw=data.get('password',''); nick=data.get('nickname',name)
    require(isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9_]{1,32}',name),'INVALID_USERNAME','用户名需为1～32位字母、数字或下划线',422)
    require(isinstance(pw,str) and 8<=len(pw)<=128,'INVALID_PASSWORD','密码需要8～128个字符',422)
    require(isinstance(nick,str) and 1<=len(nick)<=20,'INVALID_NICKNAME','昵称需要1～20个字符',422)
    async with lock:
        def transaction():
            with DB.begin() as db:
                admin,_=auth_request(db,req,admin=True)
                require(not db.scalar(select(User).where(User.normalized_username==name.lower())),'USERNAME_TAKEN','用户名已存在（含历史删除账号）')
                u=User(username=name,normalized_username=name.lower(),nickname=nick,password_hash=ph.hash(pw)); db.add(u); db.flush()
                db.add(Audit(actor_id=admin.id,operation='CREATE_USER',target_id=u.id,data={'username':name}))
                result=public_user(u)
            return result
        result=await asyncio.to_thread(transaction)
    return ok(result)

@app.api_route('/api/v1/admin/users/{uid}',methods=['PATCH','DELETE'])
async def edit_user(uid:str,req:Request):
    data=await req.json() if req.method=='PATCH' else {}
    async with lock:
        def transaction():
            with DB.begin() as db:
                room_row,room_state=load(db)
                admin,_=auth_request(db,req,admin=True); u=db.get(User,uid)
                require(u is not None,'USER_NOT_FOUND','用户不存在',404)
                protected=u.role=='admin'
                if req.method=='DELETE':
                    require(not protected,'PROTECTED_ADMIN','初始管理员不能删除',403); u.deleted=True; revoke(db,uid)
                else:
                    require(set(data)<={'nickname','disabled'},'INVALID_FIELDS','不支持的修改字段',422)
                    if 'nickname' in data:
                        require(isinstance(data['nickname'],str) and 1<=len(data['nickname'])<=20,'INVALID_NICKNAME','昵称需要1～20个字符',422)
                        u.nickname=data['nickname']
                    if 'disabled' in data:
                        require(type(data['disabled']) is bool,'INVALID_FIELDS','disabled 必须为布尔值',422)
                        require(not protected,'PROTECTED_ADMIN','初始管理员不能禁用',403)
                        u.disabled=data['disabled']
                        if u.disabled: revoke(db,uid)
                row,r=room_row,room_state
                if u.disabled or u.deleted:
                    m=r['members'].get(uid)
                    if m: m.update(leaveRequested=True,inRoom=False,online=False,disconnectedAt=time.time())
                    s=game.seat_for(r,uid)
                    if s:
                        if game.involved(r,uid): s['sitOut']=True
                        else: del r['seats'][str(s['seatNo'])]
                    if s and not s.get('awayUntil'): room.cancel_start(r)
                save(db,row,r,'MEMBERS_CHANGED')
                db.add(Audit(actor_id=admin.id,operation='DELETE_USER' if u.deleted else 'EDIT_USER',target_id=uid,data=data))
        await asyncio.to_thread(transaction)
    await broadcast(); return ok()

@app.post('/api/v1/admin/users/{uid}/reset-password')
async def reset_password(uid:str,req:Request):
    data=await req.json(); pw=data.get('password','')
    require(isinstance(pw,str) and 8<=len(pw)<=128,'INVALID_PASSWORD','密码需要8～128个字符',422)
    async with lock:
        def transaction():
            with DB.begin() as db:
                room_row,room_state=load(db)
                admin,_=auth_request(db,req,admin=True); u=db.get(User,uid)
                require(u is not None and not u.deleted,'USER_NOT_FOUND','用户不存在',404)
                u.password_hash=ph.hash(pw); u.must_change_password=False; revoke(db,uid)
                db.add(Audit(actor_id=admin.id,operation='RESET_PASSWORD',target_id=uid,data={'password':'[REDACTED]'}))
        await asyncio.to_thread(transaction)
    await broadcast(); return ok()

@app.post('/api/v1/admin/users/{uid}/chips')
async def chips(uid:str,req:Request):
    data=await req.json(); n=game.amount(data.get('amount')); mode=data.get('mode'); reason=data.get('reason','')
    rid=data.get('requestId'); require(isinstance(rid,str) and re.fullmatch(r'[A-Za-z0-9_-]{8,100}',rid) is not None,'INVALID_REQUEST_ID','requestId 无效',422)
    require(isinstance(reason,str) and len(reason)<=500,'INVALID_REASON','调整原因最多500字',422)
    reason=reason.strip() or '管理员调整筹码'
    digest=hashlib.sha256(json.dumps({'uid':uid,'data':data},sort_keys=True).encode()).hexdigest()
    async with lock:
        require(ready,'ROOM_RECOVERING','房间未就绪',503)
        def transaction():
            with DB.begin() as db:
                row,r=load(db)
                admin,_=auth_request(db,req,admin=True)
                old=db.scalar(select(Command).where(Command.user_id==admin.id,Command.request_id==rid))
                if old:
                    require(old.payload_hash==digest,'IDEMPOTENCY_CONFLICT','requestId 内容冲突'); return old.response
                u=db.get(User,uid); require(u is not None and not u.deleted,'USER_NOT_FOUND','用户不存在',404)
                require(not game.involved(r,uid),'HAND_IN_PROGRESS','本局参与者（包括弃牌及全下者）结算前不能改码')
                require(data.get('expectedBalanceVersion')==u.balance_version,'BALANCE_CONFLICT','余额版本已变化，请重新确认')
                require(mode in ('ADD','SUBTRACT','SET'),'INVALID_MODE','改码方式无效',422)
                target=u.balance+n if mode=='ADD' else u.balance-n if mode=='SUBTRACT' else n
                require(0<=target<2**63,'INVALID_AMOUNT','不能产生负余额或溢出',422)
                require(target<=u.balance or target<=game.LIMIT,'INVALID_AMOUNT','增资后余额不得超过10亿',422)
                before=u.balance; move(db,uid,target-u.balance,'system','ADMIN_ADJUST',actor=admin.id,reason=reason,request_id=rid)
                room.reevaluate(r,all_users(db),time.time()); save(db,row,r,'ROOM_UPDATED',admin.id,rid)
                result=ok(dict(before=str(before),after=str(target),balanceVersion=u.balance_version))
                db.add(Command(user_id=admin.id,request_id=rid,payload_hash=digest,response=result))
                db.add(Audit(actor_id=admin.id,operation='CHIPS',target_id=uid,data=dict(before=str(before),after=str(target),reason=reason,requestId=rid)))
            return result
        result=await asyncio.to_thread(transaction)
    await broadcast(); return result

@app.get('/api/v1/admin/chips/bulk-preview')
def bulk_chips_preview(req:Request):
    with DB() as db:
        auth_request(db,req,admin=True)
        users=list(db.scalars(select(User).where(User.deleted==False).order_by(User.created_at)))
        return ok(dict(users=[public_user(u) for u in users],handInProgress=game.active(db.get(Room,1).snapshot)))

@app.post('/api/v1/admin/chips/bulk-set')
async def bulk_set_chips(req:Request):
    data=await req.json(); target=game.amount(data.get('amount')); rid=data.get('requestId')
    require(target<=game.LIMIT,'INVALID_AMOUNT','统一余额范围为0～10亿',422)
    require(isinstance(rid,str) and re.fullmatch(r'[A-Za-z0-9_-]{8,100}',rid) is not None,'INVALID_REQUEST_ID','requestId 无效',422)
    expected=data.get('expectedBalances')
    require(isinstance(expected,dict),'INVALID_REQUEST','请先获取全部账号余额预览',422)
    reason=data.get('reason','')
    require(isinstance(reason,str) and len(reason)<=500,'INVALID_REASON','调整原因最多500字',422)
    reason=reason.strip() or '管理员批量设置余额'
    digest=hashlib.sha256(json.dumps({'operation':'BULK_SET','data':data},sort_keys=True).encode()).hexdigest()
    async with lock:
        require(ready,'ROOM_RECOVERING','房间未就绪',503)
        def transaction():
            with DB.begin() as db:
                row,r=load(db)
                admin,_=auth_request(db,req,admin=True)
                old=db.scalar(select(Command).where(Command.user_id==admin.id,Command.request_id==rid))
                if old:
                    require(old.payload_hash==digest,'IDEMPOTENCY_CONFLICT','requestId 内容冲突'); return old.response
                require(not game.active(r),'HAND_IN_PROGRESS','当前手牌结算后才能统一设置所有人的筹码')
                users=list(db.scalars(select(User).where(User.deleted==False).order_by(User.created_at).with_for_update()))
                require(set(expected)=={u.id for u in users} and all(type(expected[u.id]) is int and expected[u.id]==u.balance_version for u in users),'BALANCE_CONFLICT','账号或余额已变化，请刷新预览并重新确认')
                changes=[]
                for u in users:
                    before=u.balance
                    move(db,u.id,target-before,'system','ADMIN_ADJUST',actor=admin.id,reason=reason,request_id=rid)
                    changes.append(dict(userId=u.id,before=str(before),after=str(target)))
                now=time.time()
                for seat in room.playing_seats(r):
                    if target<r['config']['bigBlind']:
                        seat.update(ready=False,readyDeadline=now+r['config']['readyTimeoutSeconds'])
                room.reevaluate(r,all_users(db),now)
                game.log(r,f'管理员将全部 {len(users)} 个账号的筹码统一设置为 {target}')
                save(db,row,r,'ROOM_UPDATED',admin.id,rid)
                result=ok(dict(count=len(users),amount=str(target),changes=changes),r['version'])
                db.add(Command(user_id=admin.id,request_id=rid,payload_hash=digest,response=result))
                db.add(Audit(actor_id=admin.id,operation='BULK_SET_CHIPS',data=dict(changes=changes,reason=reason,requestId=rid)))
            return result
        result=await asyncio.to_thread(transaction)
    await broadcast();return result

@app.post('/api/v1/admin/profits/reset')
async def reset_profits(req:Request):
    data=await req.json();rid=data.get('requestId')
    require(isinstance(rid,str) and re.fullmatch(r'[A-Za-z0-9_-]{8,100}',rid),'INVALID_REQUEST_ID','requestId 无效',422)
    digest=hashlib.sha256(json.dumps({'operation':'RESET_PROFITS','data':data},sort_keys=True).encode()).hexdigest()
    def transaction():
        require(ready,'ROOM_RECOVERING','房间未就绪',503)
        with DB.begin() as db:
            row,r=load(db);admin,_=auth_request(db,req,admin=True)
            old=db.scalar(select(Command).where(Command.user_id==admin.id,Command.request_id==rid))
            if old:
                require(old.payload_hash==digest,'IDEMPOTENCY_CONFLICT','requestId 内容冲突');return old.response
            users=list(db.scalars(select(User)))
            before={u.id:str(u.profit) for u in users}
            for u in users:u.profit=0
            game.log(r,'管理员已清零全部玩家的累计盈亏')
            save(db,row,r,'PROFITS_RESET',admin.id,rid)
            result=ok(dict(count=len(users)),r['version'])
            db.add(Command(user_id=admin.id,request_id=rid,payload_hash=digest,response=result))
            db.add(Audit(actor_id=admin.id,operation='RESET_PROFITS',data=dict(before=before,requestId=rid)))
            return result
    result=await asyncio.to_thread(transaction)
    schedule_broadcast();return result

@app.get('/api/v1/admin/ledger')
def admin_ledger(req:Request,userId:str|None=None,handId:str|None=None,page:int=1,fromTime:float|None=None,toTime:float|None=None):
    from datetime import datetime,timezone
    with DB() as db:
        auth_request(db,req,admin=True); q=select(Ledger).where(Ledger.account.like('player:%'))
        if userId: q=q.where(Ledger.user_id==userId)
        if handId: q=q.where(Ledger.hand_id==handId)
        if fromTime: q=q.where(Ledger.created_at>=datetime.fromtimestamp(fromTime,timezone.utc))
        if toTime: q=q.where(Ledger.created_at<=datetime.fromtimestamp(toTime,timezone.utc))
        return ok([ledger_json(x) for x in db.scalars(q.order_by(Ledger.id.desc()).offset(max(0,page-1)*50).limit(50))])
@app.get('/api/v1/admin/audit')
def admin_audit(req:Request,page:int=1):
    with DB() as db:
        auth_request(db,req,admin=True)
        return ok([dict(id=x.id,actorId=x.actor_id,operation=x.operation,targetId=x.target_id,data=x.data,createdAt=x.created_at.isoformat()) for x in db.scalars(select(Audit).order_by(Audit.id.desc()).offset(max(0,page-1)*50).limit(50))])
@app.get('/api/v1/admin/room')
def admin_room(req:Request):
    with DB() as db:
        auth_request(db,req,admin=True); row=db.get(Room,1); r=row.snapshot
        return ok(money_json(dict(phase=r['phase'],sequence=r['sequence'],version=r['version'],paused=r['paused'],config=r['config'],maintenance=r.get('maintenance'),recoveryUntil=r.get('recoveryUntil'),onlineCount=sum(m['online'] and m['inRoom'] for m in r['members'].values()),handId=r['hand']['id'] if r['hand'] else None,lastCommandAt=last_command,database='ok')))
@app.patch('/api/v1/admin/room/config')
async def config(req:Request):
    data=await req.json(); c=data.get('config'); require(isinstance(c,dict),'INVALID_CONFIG','配置格式错误',422)
    for k in ('smallBlind','bigBlind','minBuyIn'):
        if k in c: c[k]=game.amount(c[k])
    game.validate_config(c)
    async with lock:
        def transaction():
            with DB.begin() as db:
                admin,_=auth_request(db,req,admin=True); row,r=load(db)
                require(r['phase'] in ('WAITING','STARTING') and not game.active(r),'HAND_IN_PROGRESS','请在等待状态修改配置')
                require(data.get('expectedVersion')==r['version'],'STATE_CONFLICT','配置版本已变化')
                require(all(int(no)<=c['maxSeats'] for no in r['seats']),'SEATS_OCCUPIED','缩减的座位仍有人占用')
                before=r['config']; room.cancel_start(r); r['config']=c
                for s in room.playing_seats(r): s.update(ready=False,readyDeadline=time.time()+c['readyTimeoutSeconds'])
                save(db,row,r); db.add(Audit(actor_id=admin.id,operation='CONFIG',data={'before':before,'after':c}))
        await asyncio.to_thread(transaction)
    await broadcast(); return ok()
@app.post('/api/v1/admin/room/reset')
async def reset_table(req:Request):
    data=await req.json()
    rid=data.get('requestId')
    require(isinstance(rid,str) and re.fullmatch(r'[A-Za-z0-9_-]{8,100}',rid),'INVALID_REQUEST_ID','requestId 无效',422)
    require(data.get('confirmation')=='重置牌桌','CONFIRM_REQUIRED','请输入“重置牌桌”',422)
    digest=hashlib.sha256(json.dumps(['RESET_TABLE',data],sort_keys=True).encode()).hexdigest()
    def transaction():
        with DB.begin() as db:
            row,r=load(db)
            admin,_=auth_request(db,req,admin=True)
            previous=db.scalar(select(Command).where(Command.user_id==admin.id,Command.request_id==rid))
            if previous:
                require(previous.payload_hash==digest,'IDEMPOTENCY_CONFLICT','请求内容冲突')
                return previous.response
            require(ready and not r.get('maintenance') and time.time()>=r.get('recoveryUntil',0),
                    'ROOM_RECOVERING','维护或恢复期间不可重置',503)
            require(r['phase'] in ('WAITING','STARTING','RESULT') and not game.active(r),
                    'HAND_IN_PROGRESS','请等待本手结算后再重置')
            require(type(data.get('expectedVersion')) is int and data['expectedVersion']==row.version,
                    'STATE_CONFLICT','牌桌状态已变化，请重新确认')
            require(not db.scalar(select(Hand.id).where(Hand.status.notin_(['SETTLED','VOID'])).limit(1))
                    and not db.scalar(select(Account.id).where(Account.id.like('pot:%'),Account.balance!=0).limit(1)),
                    'HAND_IN_PROGRESS','存在未结算的手牌或底池，不能重置')
            db.execute(delete(Action))
            count=db.execute(delete(Hand)).rowcount
            fresh=game.new_room()
            fresh.update(config=r['config'],members=r['members'],paused=r['paused'],resetVersion=row.version+1)
            save(db,row,fresh,'TABLE_RESET',admin.id,rid)
            result=ok(dict(deletedHands=count),row.version)
            db.add(Command(user_id=admin.id,request_id=rid,payload_hash=digest,response=result))
            db.add(Audit(actor_id=admin.id,operation='RESET_TABLE',data=dict(deletedHands=count,requestId=rid)))
            return result
    async with lock:
        result=await asyncio.to_thread(transaction)
    await broadcast()
    return result

@app.post('/api/v1/admin/room/{op}')
async def pause_resume(op:str,req:Request):
    require(op in ('pause','resume'),'NOT_FOUND','接口不存在',404)
    async with lock:
        def transaction():
            with DB.begin() as db:
                admin,_=auth_request(db,req,admin=True); row,r=load(db); r['paused']=op=='pause'
                if r['paused']: room.cancel_start(r)
                else: room.reevaluate(r,all_users(db),time.time())
                save(db,row,r); db.add(Audit(actor_id=admin.id,operation=op.upper(),data={}))
        await asyncio.to_thread(transaction)
    await broadcast(); return ok()

@app.websocket('/ws/room')
async def ws_room(ws:WebSocket):
    uid=None; epoch=None; token=ws.cookies.get(COOKIE)
    try:
        require(origin_allowed(ws.headers.get('origin'),ws.headers.get('host'),'https' if ws.url.scheme=='wss' else 'http'),'ORIGIN_REJECTED','来源不允许',403)
        async with lock:
            def connect_transaction():
                with DB.begin() as db:
                    u,_=authenticate(db,token); uid=u.id; row,r=load(db)
                    m=room.member(r,uid,time.time())
                    require(sum(x['online'] and x['inRoom'] for x in r['members'].values())<50 or m['online'],'ROOM_FULL','在线人数达到50人上限')
                    m['epoch']+=1; epoch=m['epoch']; m.update(online=True,lastSeen=time.time(),disconnectedAt=None)
                    seat=game.seat_for(r,uid)
                    if seat and not seat.get('awayUntil') and not seat['ready'] and not game.involved(r,uid): seat['readyDeadline']=max(time.time(),r.get('recoveryUntil',0))+r['config']['readyTimeoutSeconds']
                    room.reevaluate(r,all_users(db),time.time()); save(db,row,r,'MEMBERS_CHANGED')
                return uid,epoch
            uid,epoch=await asyncio.to_thread(connect_transaction)
            old=connections.get(uid)
            await ws.accept()
            connections[uid]=(ws,epoch,token)
        if old:
            try: await old[0].close(code=4001,reason='牌桌已在新窗口打开')
            except Exception: pass
        await send_one(uid,ws,epoch,token,'SNAPSHOT'); await broadcast()
        while True:
            raw=await ws.receive_text()
            require(len(raw.encode())<=16384,'BODY_TOO_LARGE','消息过大',413)
            data=json.loads(raw)
            throttle(('ws',uid),30,10)
            if data.get('type')=='PONG':
                async with lock:
                    def heartbeat_transaction():
                        with DB.begin() as db:
                            authenticate(db,token)
                            row,r=load(db); m=r['members'].get(uid)
                            require(m and m['epoch']==epoch,'STALE_CONNECTION','连接失效')
                            m['lastSeen']=time.time()
                            # Heartbeat timestamps are internal, not room events.
                            row.snapshot=r
                    await asyncio.to_thread(heartbeat_transaction)
            elif data.get('type')=='SYNC': await send_one(uid,ws,epoch,token,'SNAPSHOT')
    except (WebSocketDisconnect,RuntimeError): pass
    except (RuleError,ValueError):
        try: await ws.close(code=4401)
        except Exception: pass
    finally:
        if uid and connections.get(uid,(None,))[0] is ws:
            connections.pop(uid,None)
            try:
                async with lock:
                    def disconnect_transaction():
                        with DB.begin() as db:
                            row,r=load(db); m=r['members'].get(uid)
                            if m and m['epoch']==epoch:
                                m.update(online=False,disconnectedAt=time.time())
                                s=game.seat_for(r,uid)
                                if s and not game.involved(r,uid): s['ready']=False
                                room.reevaluate(r,all_users(db),time.time()); save(db,row,r,'MEMBERS_CHANGED')
                    await asyncio.to_thread(disconnect_transaction)
                await broadcast()
            except Exception: pass

STATIC=Path(os.environ.get('STATIC_DIR',Path(__file__).resolve().parents[2]/'frontend'/'dist'))
if (STATIC/'assets').exists(): app.mount('/assets',StaticFiles(directory=STATIC/'assets'),name='assets')
@app.get('/turn-notifications.js')
def turn_notifications():
    return FileResponse(STATIC/'turn-notifications.js',media_type='application/javascript',headers={'Cache-Control':'no-cache'})

@app.get('/{path:path}')
def frontend(path:str):
    require(not path.startswith(('api/','ws/','health/')),'NOT_FOUND','接口不存在',404)
    require(path in ('','admin'),'NOT_FOUND','页面不存在',404)
    if (STATIC/'index.html').exists(): return FileResponse(STATIC/'index.html',headers={'Cache-Control':'no-store'})
    return fail(RuleError('FRONTEND_MISSING','前端尚未构建',503))
