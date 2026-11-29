import React,{useEffect,useState,useRef,useCallback} from 'react';
import {createRoot} from 'react-dom/client';
import {fmt,integer,shortcut,stages,fitTable,seatSlots,seatPosition,type User,type State} from './model';
import {useTableFeedback} from './tableFeedback';
import {ChipPayout,PotChips} from './PotChips';
import './style.css';

let csrf='';
class ApiError extends Error {constructor(public code:string,message:string){super(message)}}
async function api(path:string,method='GET',body?:unknown) {
  const res=await fetch('/api/v1'+path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:body===undefined?undefined:JSON.stringify(body)});
  const data=await res.json();
  if(!data.ok) throw new ApiError(data.error.code,data.error.message);
  return data.data;
}
const symbols:Record<string,string>={c:'♣',d:'♦',h:'♥',s:'♠'};
function Card({value,small=false,empty=false}:{value?:string|null;small?:boolean;empty?:boolean}){
  if(empty) return <div className={'card empty '+(small?'small':'')}>+</div>;
  if(!value) return <div className={'card back '+(small?'small':'')} aria-label="隐藏手牌"><span>♠</span></div>;
  return <div className={'card '+(small?'small ':'')+('dh'.includes(value[1])?'red':'black')} aria-label={value}><b>{value[0]==='T'?'10':value[0]}</b><span>{symbols[value[1]]}</span></div>;
}
// CSS timing is captured once per card: room broadcasts never restart a deal.
function DealtCard({value,at,now,fromX=0,fromY=-60,small=false,empty=false,highlight=false}:{highlight?:boolean;value?:string|null;at?:number;now:number;fromX?:number;fromY?:number;small?:boolean;empty?:boolean}){
  const [timing]=useState(()=>({delay:(at??0)-now,animate:!!at&&at+.48>now}));
  if(empty)return <Card empty/>;
  return <span className={'dealt-card '+(timing.animate?'dealing ':'')+(highlight?'best-card':'')} data-deal-at={at??0} style={{'--deal-x':fromX+'px','--deal-y':fromY+'px',animationDelay:timing.delay+'s'} as React.CSSProperties}><Card value={value} small={small}/></span>;
}
function Profit({value='0'}:{value?:string}){
  const n=BigInt(value);return <span className={'player-profit '+(n>0n?'above':n<0n?'below':'even')} title="累计牌局盈亏，补码减码不计入">{n>0n?'水上 +':n<0n?'水下 −':'平水 '}{fmt(n<0n?-n:n)}</span>;
}
function TurnClock({deadline,duration,now,compact=false}:{deadline:number;duration:number;now:number;compact?:boolean}){
  const seconds=Math.max(0,Math.ceil(deadline-now));
  const percent=Math.max(0,Math.min(100,(deadline-now)/duration*100));
  return <div className={'turn-clock '+(seconds<=5?'urgent ':'')+(compact?'compact':'')} role="progressbar" aria-label="行动倒计时" aria-valuemin={0} aria-valuemax={duration} aria-valuenow={Math.min(duration,seconds)}><div className="clock-track"><div className="clock-fill" style={{width:percent+'%'}}/></div><span className="clock-text">{compact?'剩余':'行动倒计时'} <b>{seconds}</b> 秒</span></div>;
}
function Modal({title,children,onClose}:{title:string;children:React.ReactNode;onClose:()=>void}){
  return <div className="overlay" onClick={onClose}><section className="modal" role="dialog" aria-modal="true" aria-label={title} onClick={e=>e.stopPropagation()}><button className="x" onClick={onClose} aria-label="关闭">×</button><h2>{title}</h2>{children}</section></div>;
}
function App(){
  const [user,setUser]=useState<User|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const [name,setName]=useState(''),[password,setPassword]=useState(''),[old,setOld]=useState(''),[busy,setBusy]=useState(false),[change,setChange]=useState(false);
  useEffect(()=>{api('/auth/me').then(d=>{csrf=d.csrfToken;setUser(d.user)}).catch(()=>{}).finally(()=>setLoading(false))},[]);
  async function login(e:React.FormEvent){e.preventDefault();setBusy(true);setError('');try{const d=await api('/auth/login','POST',{username:name,password});csrf=d.csrfToken;setUser(d.user);setPassword('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function changePassword(e:React.FormEvent){e.preventDefault();setBusy(true);setError('');try{const d=await api('/auth/change-password','POST',{oldPassword:old,newPassword:password});csrf=d.csrfToken;setUser(d.user);setChange(false);setPassword('');setOld('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function logout(){try{await api('/auth/logout','POST',{});}finally{csrf='';setUser(null)}}
  if(loading) return <div className="loading">正在连接同桌…</div>;
  if(!user) return <main className="login"><div className="login-art"><div className="eyebrow">FRIENDS · HOLD’EM CLUB</div><h1>好牌，<br/>留给同桌的人。</h1><p>一张牌桌，几个老朋友。<br/>今晚的下一手，等你入座。</p><div className="art-cards"><Card value="As"/><Card value="Ah"/></div><span className="art-footer">PRIVATE TABLE / NO LIMIT / 12 SEATS</span></div><div className="login-panel"><div className="brand">♠ <span>同桌</span><small>私人德州扑克</small></div><form onSubmit={login}><h2>欢迎回到牌桌</h2><p className="muted">使用房主为你创建的账号登录</p><label>用户名<input autoComplete="username" value={name} onChange={e=>setName(e.target.value)} required maxLength={32}/></label><label>密码<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required maxLength={128}/></label>{error&&<p className="error" role="alert">{error}</p>}<button className="primary wide" disabled={busy}>{busy?'正在登录…':'登录并进入牌桌 →'}</button><p className="fine">仅供朋友间娱乐 · 使用虚拟筹码 · 无需支付</p></form><p className="privacy-note">观战仅显示已公开的手牌</p></div></main>;
  if(user.mustChangePassword||change) return <div className="password-page"><div className="brand">♠ 同桌</div><form className="modal" onSubmit={changePassword}><h2>{user.mustChangePassword?'设置你的新密码':'修改密码'}</h2><p className="muted">{user.mustChangePassword?'首次登录需先修改初始密码，之后即可进入牌桌。':'修改后其他登录会话会失效，牌桌将重新连接。'}</p><label>原密码<input type="password" autoComplete="current-password" required value={old} onChange={e=>setOld(e.target.value)} maxLength={128}/></label><label>新密码（8～128位）<input type="password" autoComplete="new-password" required minLength={8} maxLength={128} value={password} onChange={e=>setPassword(e.target.value)}/></label>{error&&<p className="error">{error}</p>}<button className="primary wide" disabled={busy}>保存新密码</button><button type="button" className="text-button" onClick={()=>user.mustChangePassword?logout():setChange(false)}>{user.mustChangePassword?'退出登录':'返回牌桌'}</button></form></div>;
  if(location.pathname==='/admin') return user.role==='admin'?<Admin user={user} logout={logout}/>:<div className="password-page"><h2>需要管理员权限</h2><a href="/">返回牌桌</a></div>;
  return <Table user={user} logout={logout} changePassword={()=>{setError('');setChange(true)}} expired={()=>setUser(null)}/>;
}
function Table({user,logout,changePassword,expired}:{user:User;logout:()=>void;changePassword:()=>void;expired:()=>void}){
  const [state,setState]=useState<State|null>(null),[tableSize,setTableSize]=useState({width:1000,height:550}),[connected,setConnected]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false),[buy,setBuy]=useState(false),[reduce,setReduce]=useState(false),[reduceAmount,setReduceAmount]=useState(''),[logOpen,setLogOpen]=useState(false),[buyAmount,setBuyAmount]=useState('200'),[target,setTarget]=useState(''),[tick,setTick]=useState(Date.now()),[history,setHistory]=useState<any[]|null>(null),[detail,setDetail]=useState<any>(null),[ledger,setLedger]=useState<any[]|null>(null),[retry,setRetry]=useState<any>(null),[menu,setMenu]=useState(false);
  const stateRef=useRef<State|null>(null),socket=useRef<WebSocket|null>(null),clockOffset=useRef(0),busyRef=useRef(false),buyShown=useRef(false),epoch=useRef(0),version=useRef(-1);
  const apply=useCallback((d:State)=>{
    if(d.version<version.current)return;
    version.current=d.version; epoch.current=d.me.connectionEpoch; stateRef.current=d;setState(d);clockOffset.current=d.serverTime*1000-Date.now();
    if(!buyShown.current && d.me.balance==='0' && d.me.inRoom && !(d.phase==='PLAYING' && d.hand?.players[d.me.id] && !d.hand.players[d.me.id].folded)){buyShown.current=true;setBuyAmount(d.config.minBuyIn);setBuy(true)}
  },[]);
  useEffect(()=>{
    let stopped=false,timer:ReturnType<typeof setTimeout>;
    const connect=()=>{
      const ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws/room');socket.current=ws;
      ws.onmessage=e=>{const d=JSON.parse(e.data);if(d.type==='PING'){ws.send(JSON.stringify({type:'PONG'}));clockOffset.current=d.serverTime*1000-Date.now();return}if(d.type==='SESSION_REVOKED'){setError(d.payload.message);return}if(d.payload?.me){apply(d.payload);setConnected(true)}};
      ws.onclose=e=>{setConnected(false);if(stopped)return;if(e.code===4001){setError('牌桌已在另一个窗口打开。请关闭旧窗口。');return}if(e.code===4401){api('/auth/me').then(()=>setError('连接被拒绝，请刷新页面')).catch(()=>expired());return}timer=setTimeout(connect,1800)};
    };connect();const interval=setInterval(()=>setTick(Date.now()),250);
    return()=>{stopped=true;clearTimeout(timer);clearInterval(interval);socket.current?.close()};
  },[apply,expired]);
  useEffect(()=>{
    const viewport=document.querySelector('.table-viewport');if(!viewport)return;
    const update=()=>{const r=viewport.getBoundingClientRect();setTableSize(old=>old.width===r.width&&old.height===r.height?old:{width:r.width,height:r.height})};
    update();const observer=new ResizeObserver(update);observer.observe(viewport);return()=>observer.disconnect();
  },[!!state,state?.me?.inRoom]);
  async function sendRaw(body:any){
    if(busyRef.current)return;busyRef.current=true;setBusy(true);setError('');
    try{await api('/room/commands','POST',body);setRetry(null);const d=await api('/room/state');apply(d);return true}
    catch(e){if(e instanceof ApiError){setRetry(null);setError(e.message);if(e.code==='STATE_CONFLICT'||e.code==='STALE_TURN'||e.code==='BALANCE_CONFLICT') {setTarget('');api('/room/state').then(apply)}}else{setRetry(body);setError('网络请求未确认。可用原请求重试，请勿重复买入或下注。')}return false}
    finally{busyRef.current=false;setBusy(false)}
  }
  async function cmd(command:string,payload:any={}){
    const s=stateRef.current;if(!s||!connected)return false;
    const requestId=globalThis.crypto?.randomUUID?.() ?? 'r-'+Date.now().toString(36)+'-'+Array.from(crypto.getRandomValues(new Uint32Array(3)),n=>n.toString(36)).join('');
    return sendRaw({requestId,command,expectedVersion:s.version,connectionEpoch:epoch.current,handId:s.hand?.id,expectedBalanceVersion:['BUY_IN','REDUCE_CHIPS'].includes(command)?s.me.balanceVersion:undefined,payload:command==='ACT'?{...payload,turnToken:s.hand?.turnToken}:payload});
  }
  const [seatDetail,setSeatDetail]=useState<string|null>(null);
  const [receipt,setReceipt]=useState('');
  useEffect(()=>{
    if(!receipt)return;
    const timeout=window.setTimeout(()=>setReceipt(''),4500);
    return ()=>window.clearTimeout(timeout);
  },[receipt]);
  const now=(Math.max(tick,Date.now())+clockOffset.current)/1000;
  const live=state?.me.inRoom && state.phase==='PLAYING' && !state.maintenance && now>=state.recoveryUntil;
  const turn=live && state.hand?.actor===user.id && now>=state.hand.actionStartsAt && now<state.hand.actionDeadline
    ? state.hand.turnToken : null;
  const feedback=useTableFeedback(state?.hand,!!(connected && state?.me.inRoom),turn,now);
  if(!state) return <div className="loading"><span className="brand">♠ 同桌</span><p>{error||'正在同步牌桌…'}</p><button onClick={logout}>退出登录</button></div>;
  const s=state,h=s.hand,mySeat=s.seats.find((x:any)=>x.userId===user.id),myPlayer=h?.players[user.id],participating=s.phase==='PLAYING'&&!!myPlayer;
  const legal=h?.legalActions??{actions:[],toCall:'0',minRaiseTo:'0',maxRaiseTo:'0',raiseAllowed:false};
  const dealing=now<Math.max(h?.dealUntil??0,h?.boardUntil??0);
  const myTurn=!!turn && connected;
  const buyBlocked=participating && !myPlayer.folded;
  const voting=h?.status==='VOTING', running=h?.status==='RUNOUT';
  const result=s.phase==='RESULT' && h?.status==='SETTLED';
  const potAmount=result?h.pots.reduce((sum:bigint,p:{amount:string})=>sum+BigInt(p.amount),0n):BigInt(h?.pot??0);
  const payoutAt=h?.resultStartedAt;
  const boards:(string[])[]=[h?.board??[]];
  if(h?.secondBoard)boards.push(h.secondBoard);
  const names=(uid:string)=>s.seats.find((seat:any)=>seat.userId===uid)?.nickname??(h?.players[uid]?.seat+'号位');
  const rotation= result ? (h.dealOrder??[]).filter((id:string)=>h.players[id]?.showdown?.length) : [];
  const page=Math.max(0,Math.min(rotation.length*boards.length-1,Math.floor((now-(h?.resultStartedAt??now))/2)));
  const focusId=rotation.length?rotation[page%rotation.length]:null;
  const focusBoard=rotation.length?Math.floor(page/rotation.length):0;
  const best=focusId?h.players[focusId].showdown[focusBoard]:null;
  const netLabel=(n:string)=>BigInt(n)>0n?'净赢 +'+fmt(n):BigInt(n)<0n?'净输 −'+fmt(-BigInt(n)):'持平 0';
  const selected=s.seats.find((seat:any)=>seat.userId===seatDetail);
  const remaining=(deadline:number|null)=>deadline?Math.max(0,Math.ceil(deadline-now)):0;
  const blocked=busy||!connected||now<s.recoveryUntil||!!s.maintenance;
  const targetValid=integer(target)&&BigInt(target)>BigInt(h?.currentBet??'0')&&BigInt(target)<=BigInt(legal.maxRaiseTo)&&(BigInt(target)>=BigInt(legal.minRaiseTo)||target===legal.maxRaiseTo)&&legal.raiseAllowed;
  const occupied=s.seats as any[];
  const maxSeats=s.config.maxSeats as number;
  const handPlayers=((s.phase==='PLAYING'||s.phase==='RESULT')&&h?Object.values(h.players):[]) as any[];
  const activeSeats=seatSlots(maxSeats,occupied,handPlayers);
  const ownSeatNo=mySeat?.seatNo??handPlayers.find(p=>p.id===user.id)?.seat??1;
  const layout=fitTable(tableSize.width,tableSize.height,maxSeats);
  const position=(seatNo:number)=>seatPosition(layout,seatNo,ownSeatNo,maxSeats);
  const denseSeats=maxSeats>=9&&tableSize.width<=600;
  const readyBlockers=occupied.filter(x=>!x.ready);
  const readyText=s.paused?'房主已暂停下一手':s.phase==='STARTING'?`${remaining(s.deadline)} 秒后发牌`:occupied.length<2?'至少 2 人入座并准备后开始':readyBlockers.length?`等待 ${readyBlockers.map(x=>x.seatNo+'号位'+(x.readyDeadline?' '+remaining(x.readyDeadline)+'秒':'')).join('、')} 准备`:'所有玩家已准备';
  async function buyIn(e:React.FormEvent){e.preventDefault();if(await cmd('BUY_IN',{amount:buyAmount})){setBuy(false);setReceipt('已补 '+fmt(buyAmount)+(participating?' · 下一手可用':''))}}
  async function reduceChips(e:React.FormEvent){e.preventDefault();if(await cmd('REDUCE_CHIPS',{amount:reduceAmount}))setReduce(false)}
  async function showHistory(){setHistory(await api('/room/hands'))}
  return <div className="app" data-room-version={s.version} data-self-balance={s.me.balance}><header className="topbar"><a href="/" className="brand">♠ <span>同桌</span><small>私人牌桌</small></a><span className="room-label"><i/>好友房 · 无上限德州扑克</span><div className="top-right"><span className={'connection '+(connected?'':'offline')}><i/>{connected?'实时连接':'正在重连'}</span><button onClick={()=>{setBuyAmount(s.config.minBuyIn);setBuy(true)}} disabled={buyBlocked}>＋ 补码</button><button className="reduce-trigger" disabled={participating||BigInt(s.me.balance)===0n} onClick={()=>{setError('');setReduceAmount('');setReduce(true)}}>− 减码</button>{user.role==='admin'&&<a className="button admin-link" target="_blank" href="/admin">管理台 ↗</a>}<button className="user-button" onClick={()=>setMenu(!menu)}>{user.nickname}<span className="avatar">{user.nickname[0]}</span></button>{menu&&<div className="dropdown">
      <button onClick={feedback.toggleSound}>牌桌音效 · {feedback.sound?'开':'关'}</button>
      <button onClick={feedback.toggleNotify}>系统回合通知 · {feedback.notify?'开':'关'}</button>
      {feedback.message&&<small role="status">{feedback.message}</small>}<button onClick={changePassword}>修改密码</button><button onClick={async()=>setLedger(await api('/me/ledger'))}>我的筹码流水</button><button onClick={logout}>退出登录</button></div>}</div></header>
    <div className={'notice '+(myTurn?'turn-notice':'')} role="status">
      {myTurn?'轮到你行动 · '+(BigInt(legal.toCall)>0n?'需跟注 '+fmt(legal.toCall):'可以过牌'):'观战仅显示已公开的手牌'}
      <span>{myTurn?'请在倒计时结束前选择操作':'虚拟娱乐筹码，无需支付'}</span></div>
    {(!connected||s.recoveryUntil>now||s.maintenance)&&<div className="status-banner">{s.maintenance?'维护中：'+s.maintenance:s.recoveryUntil>now?`服务恢复中，等待玩家重连 · ${remaining(s.recoveryUntil)} 秒`:'连接中断，正在自动重连。所有游戏操作暂不可用。'}</div>}
    {receipt&&!error&&<div className="toast receipt" role="status">{receipt} <button className="x-inline" onClick={()=>setReceipt('')}>×</button></div>}
    {error&&<div className="error toast" role="alert">{error} {retry&&<button disabled={blocked} onClick={()=>sendRaw(retry)}>使用原请求重试</button>}<button className="x-inline" onClick={()=>setError('')}>×</button></div>}
    {!s.me.inRoom?<div className="reenter"><div className="brand">♠</div><h1>已退出房间</h1><p>筹码已保留。下一次相聚，随时入座。</p><button className="primary" disabled={blocked} onClick={()=>cmd('ENTER_ROOM')}>重新进入房间</button><button onClick={logout}>退出登录</button></div>:<>
    <main className="game-content"><div className="room-heading"><div><span className="eyebrow">THE FRIENDS TABLE</span><h1>今晚，同桌。</h1></div><div className="room-meta"><span>{s.onlineCount} 人在线</span><span>{s.spectatorCount} 人观战</span><button className="text-button" onClick={showHistory}>手牌记录 ↗</button></div></div>
    <div className="table-viewport"><div className={'fit-stage seats-'+activeSeats.length+(denseSeats?' dense-seats':'')} style={{'--board-card-width':layout.cardWidth+'px','--center-scale':layout.centerScale,'--center-width':layout.centerWidth+'px','--fitted-center-width':Math.floor(layout.centerWidth*layout.centerScale)+'px','--center-height':layout.centerHeight+'px'} as React.CSSProperties}><div className="felt"><div className="felt-inner"/><span className="felt-wordmark">同 桌 <small>FRIENDS HOLD’EM</small></span></div>
      <div className="table-center"><div className="hand-meta">{h?`第 ${s.sequence} 手`:'等待第一手'}<span>{(h&&s.phase!=='WAITING'?Object.keys(h.players).length:occupied.length)===2?'两人局 · 仅大盲 '+fmt(s.config.bigBlind):'盲注 '+fmt(s.config.smallBlind)+' / '+fmt(s.config.bigBlind)}</span><b>{stages[s.phase==='PLAYING'?h?.status:s.phase]}</b></div><div className="pot-label">{s.phase==='RESULT'?'本手已分配':'底池总额'}</div><div className="pot-total"><PotChips amount={potAmount} collected={result && now>=payoutAt+.2}/> {fmt(potAmount)}</div>{now>=(h?.cutStartedAt??Infinity)&&now<h.dealStartedAt && <div className="dealer-cut" role="status"><i/><i/>荷官切牌</div>}
        <div className={'board-group '+(boards.length===2?'two-boards':'')}>
          {boards.map((board,bi)=><div className="board-row" key={bi}>
            {boards.length===2&&<b>第{bi===0?'一':'二'}套</b>}
            <div className="board">{Array.from({length:5},(_,i)=><DealtCard
              key={h?.id+'-'+bi+'-'+i+'-'+!!board[i]} value={board[i]} empty={!board[i]}
              highlight={bi===focusBoard && best?.cards.includes(board[i])}
              at={(bi===0?h?.boardDealtAt:h?.secondBoardDealtAt)?.[i]} now={now} fromX={-i*35}/>)}</div>
          </div>)}
        </div>
        {boards.length===2&&h.sharedCount>0&&<small>两套共用前 {h.sharedCount} 张</small>}
        <p className="table-status">{s.phase==='WAITING'||s.phase==='STARTING'?readyText:
          result?(best?names(focusId)+' · '+best.name:'本手已结算'):
          voting?'全下投票 · '+h.vote.cast+'/'+h.vote.eligible:
          running?null:
          dealing?'正在发牌':myTurn?'轮到你行动':h?.actor?'等待 '+names(h.actor)+' 行动':'等待下一手'}</p>
      </div>
      {result && payoutAt && Object.values(h.players).map((p:any)=>BigInt(p.payout)>0n &&
        <ChipPayout key={h.id+'-'+p.id} seat={p.seat} amount={BigInt(p.payout)} at={payoutAt} now={now} width={tableSize.width} height={tableSize.height}/>)}
      {activeSeats.map((a:any)=>{
        const seat=occupied.find(x=>x.seatNo===a.seatNo),p=h?.players[a.userId],isSelf=a.userId===user.id,isActor=h?.actor===a.userId&&s.phase==='PLAYING';
        const status=result&&p?netLabel(p.net):!seat?.online?'离线':s.phase==='PLAYING'&&p?(p.folded?'已弃牌':p.stack==='0'?'全下':isActor?'行动 '+remaining(h.actionDeadline)+'秒':p.lastAction+(denseSeats && BigInt(p.street)>0n?' '+fmt(p.street):'')||'等待行动'):seat?.ready?'✓ 已准备':`待准备 ${remaining(seat?.readyDeadline)}秒`;
        const scale=denseSeats?1:layout.innerScale;
        const point=position(a.seatNo);
        let width=layout.seatWidth;
        if(denseSeats){
          const gaps=layout.points.filter(other=>Math.abs(other.y-point.top)<layout.seatHeight+3 && Math.abs(other.x-point.left)>1)
            .map(other=>Math.abs(other.x-point.left)-4);
          width=Math.max(width,Math.min(94,2*Math.min(point.left,tableSize.width-point.left)-4,...gaps));
        }
        const cardWidth=denseSeats?Math.max(11,Math.min(30,(width-10)/2,(layout.seatHeight-36)/1.37)):
          Math.max(18,Math.min(isSelf?47:40,layout.seatWidth/scale*.27,(layout.seatHeight/scale*.46-4)/1.37));
        return <div className={'fit-seat '+(!a.userId?'vacant ':'')+(isSelf?'is-self ':'')+(isActor?'is-acting ':'')+(p?.folded?'is-folded ':'')+(focusId===a.userId?'showdown-focus ':'')+(result&&p&&BigInt(p.payout)>0n?'won-pot':'')} data-seat={a.seatNo} data-user-id={a.userId} key={a.seatNo} style={{...point,width,height:layout.seatHeight}}>
          <div className="fit-seat-inner" style={{width:width/scale,height:layout.seatHeight/scale,transform:`scale(${scale})`,'--seat-card-w':cardWidth+'px'} as React.CSSProperties}>
          {!a.userId?<button disabled={blocked} onClick={()=>cmd('TAKE_SEAT',{seatNo:a.seatNo})}>＋<span>{a.seatNo}号空座</span></button>:<>
            <button className="fit-seat-title seat-detail-button" aria-label={'查看'+(seat?.nickname??a.seatNo+'号位')+'详情'} onClick={()=>setSeatDetail(a.userId)}><span>{a.seatNo}</span><span className="fit-avatar">{(seat?.nickname??'玩家')[0]}</span><strong title={seat?.nickname}>{seat?.nickname??'已离场'}{isSelf?' · 你':''}</strong><div className="fit-badges">{h?.button===a.seatNo&&<b>D</b>}{h?.sbSeat===a.seatNo&&<b>SB</b>}{h?.bbSeat===a.seatNo&&<b>BB</b>}</div></button>
            <div className="fit-finance"><div className="fit-bank" title={'剩余筹码 '+fmt(seat?.balance??p?.stack)}><span className="chip-icon seat-chip" aria-hidden="true"/><span className="bank-amount">{fmt(seat?.balance??p?.stack)}</span></div><Profit value={seat?.profit??(isSelf?s.me.profit:'0')}/></div>
            <div className="fit-seat-game"><div className="fit-hole">{p?p.hole.map((c:string|null,j:number)=><DealtCard value={c} small highlight={focusId===a.userId && best?.cards.includes(c)} key={h.id+'-'+a.userId+'-'+j} at={h.dealStartedAt===undefined?undefined:h.dealStartedAt+((h.dealOrder?.indexOf(a.userId)??0)+j*Object.keys(h.players).length)*(h.dealInterval??.16)} now={now} fromX={(tableSize.width/2-position(a.seatNo).left)/scale} fromY={(tableSize.height/2-position(a.seatNo).top)/scale}/>):<span className="muted">等待发牌</span>}</div><div className="round-bet" title={'本轮下注 '+fmt(p?.street)}><span>本轮</span><b style={{fontSize:Math.min(denseSeats?(layout.seatHeight/scale-6)*.18:25,Math.max(6,(denseSeats?layout.seatWidth/scale-22:layout.seatWidth/scale*.30)/(fmt(p?.street).length*.65)))}}>{fmt(p?.street)}</b></div></div>
            <div className="fit-status" title={status}>{status}</div>
            {isActor&&!isSelf&&<TurnClock deadline={h.actionDeadline} duration={h.actionTimeoutSeconds??s.config.actionTimeoutSeconds} now={now} compact/>}
          </>}
          </div>
        </div>;
      })}
    </div></div>

    </main>
    <aside className={'activity-sidebar '+(logOpen?'expanded':'')} aria-label="牌局动态"><button className="activity-toggle" onClick={()=>setLogOpen(!logOpen)} aria-expanded={logOpen} aria-controls="activity-content" aria-label={logOpen?'收起牌局动态':'展开牌局动态'}>{logOpen?'收起 ›':<><span aria-hidden="true">‹</span><span className="activity-label">牌局动态</span></>}</button>{logOpen&&<div id="activity-content"><h2>牌局动态 <small>最近 50 条</small></h2><div className="activity-entries">{s.logs.length?s.logs.slice().reverse().map((x:string,i:number)=><p key={i}>{x}</p>):<p>欢迎来到同桌。点击空座，准备开始。</p>}</div></div>}</aside>
    <footer className={'action-dock stable-dock '+(myTurn?'your-turn':'')} data-my-turn={myTurn?'true':'false'}>
      <div className="action-area">
        <div className="action-top">
          <span className="turn-label" role="status"><span className="turn-dot"/>{myTurn?'轮到你操作':voting?'选择发牌次数':running?'全下发牌中':dealing?'正在发牌':s.phase==='RESULT'?'本手已结束':participating?(myPlayer.folded?'已弃牌 · 等待结算':'等待其他玩家行动'):mySeat?'等待准备开局':'观战中 · 点击空座加入'}</span>
          <span className="action-context" title={myTurn?`需跟注 ${fmt(legal.toCall)} · 最小加至 ${fmt(legal.minRaiseTo)}`:readyText}>{myTurn?`需跟注 ${fmt(legal.toCall)} · 最小加至 ${fmt(legal.minRaiseTo)}`:readyText}</span>
          {h?.canShowCards&&!dealing&&<div className="personal-reveal"><span>{myPlayer.hole.map((c:string)=>c[0].replace('T','10')+symbols[c[1]]).join(' ')}</span><button disabled={blocked} onClick={()=>cmd('SHOW_CARDS')}>亮出手牌</button></div>}
          <div className="phase-control">{mySeat&&!participating?<button className={mySeat.ready?'':'primary'} disabled={blocked||BigInt(s.me.balance)<BigInt(s.config.bigBlind)} onClick={()=>cmd(mySeat.ready?'CANCEL_READY':'READY')}>{mySeat.ready?'取消准备':s.phase==='RESULT'||mySeat.waiting?'准备下一局':`准备 ${remaining(mySeat.readyDeadline)}s`}</button>:<button disabled>{participating?'对局中':'等待入座'}</button>}</div>
        </div>
        <div className={'clock-slot '+(!myTurn?'clock-waiting':'')}>{running?null:h?.actor&&s.phase==='PLAYING'?<TurnClock deadline={h.actionDeadline} duration={h.actionTimeoutSeconds??s.config.actionTimeoutSeconds} now={now}/>:<div className="turn-clock idle-clock"><span className="clock-text">{s.phase==='RESULT'?'结算展示中':voting?'等待投票':'等待牌局开始'}</span></div>}</div>
        {result?<section className="result-summary" aria-label="本手结算">
          {best&&<div className="result-best"><strong>{boards.length>1?'第'+(focusBoard+1)+'套 · ':''}{names(focusId)} · {best.name}</strong>
            <div className="best-five" aria-label="最佳五张">{best.cards.map((c:string)=><Card value={c} small key={c}/>)}</div>
            <b>{netLabel(h.players[focusId].net)}</b></div>}
          <div className="pot-list" aria-label="各池分配">{h.pots.flatMap((pot:any,i:number)=>
          (pot.runs??[pot]).map((run:any,bi:number)=><span key={i+'-'+bi}>
            {i?'边池 '+i:'主池'}{boards.length>1?' · 第'+(bi+1)+'套':''} · {run.winners.map((uid:string)=>names(uid)+' 获 '+fmt(run.awards[uid])).join('、')}
          </span>))}</div>
        </section>:<>
        {voting?<div className="vote-progress">全下投票 · {h.vote.cast}/{h.vote.eligible} 人已投 · 剩余 {remaining(h.vote.deadline)} 秒</div>:<div className="shortcuts"><button disabled={blocked||!myTurn||!legal.raiseAllowed||BigInt(legal.minRaiseTo)>BigInt(legal.maxRaiseTo)} onClick={()=>setTarget(legal.minRaiseTo)}>{myTurn&&h?.currentBet==='0'?'最小下注':'最小加注'}</button>{[2,3,5,10].map(n=>{const v=shortcut(n,h?.currentBet??'0',h?.bb??s.config.bigBlind,legal.minRaiseTo,legal.maxRaiseTo,legal.raiseAllowed);return <button key={n} title={`填入加注至 ${n}×当前注额，${v.target}`} disabled={blocked||!myTurn||v.disabled} onClick={()=>setTarget(v.target)}>{n}×</button>})}<button disabled={blocked||!myTurn||!legal.actions.includes('ALL_IN')} onClick={()=>setTarget(legal.maxRaiseTo)}>All-in</button></div>}
        {voting?<div className="vote-actions">
          {myPlayer&&!myPlayer.folded&&!h.vote.mine?<><button disabled={blocked} onClick={()=>cmd('VOTE_RUNS',{count:1})}>发一次</button>
          <button className="primary" disabled={blocked} onClick={()=>cmd('VOTE_RUNS',{count:2})}>同意发两次</button></>
          :<strong>{h.vote.mine?'你已投票':'等待争池玩家投票'}</strong>}
        </div>:<div className="actions"><button className="danger" disabled={blocked||!myTurn} onClick={()=>cmd('ACT',{action:'FOLD'})}>弃牌</button>{!myTurn||legal.actions.includes('CHECK')?<button disabled={blocked||!myTurn} onClick={()=>cmd('ACT',{action:'CHECK'})}>过牌</button>:<button disabled={blocked||!myTurn} onClick={()=>cmd('ACT',{action:'CALL'})}>跟注 {fmt(BigInt(legal.toCall)<BigInt(s.me.balance)?legal.toCall:s.me.balance)}</button>}<label className="amount-input"><span>本轮下注总额</span><input inputMode="numeric" maxLength={19} aria-label="本轮下注总额" placeholder={myTurn?legal.minRaiseTo:'等待轮到你'} value={target} onChange={e=>setTarget(e.target.value)} disabled={blocked||!myTurn}/></label><button className="primary" disabled={blocked||!myTurn||(!targetValid&&!(target===legal.maxRaiseTo&&legal.actions.includes('ALL_IN')))} onClick={()=>{cmd('ACT',{action:target===legal.maxRaiseTo?'ALL_IN':h.currentBet==='0'?'BET_TO':'RAISE_TO',targetTotal:target});setTarget('')}}>{myTurn&&target===legal.maxRaiseTo?'确认全下':myTurn&&h?.currentBet==='0'?'确认下注':'确认加注'}</button></div>}
        <small className="action-hint muted">{voting?'全员同意才发两次；反对或超时均发一次。':myTurn&&integer(target)&&BigInt(target)>BigInt(myPlayer?.street??'0')?`${target===legal.maxRaiseTo?'全下确认 · ':''}本轮至 ${fmt(target)}，本次再投入 ${fmt(BigInt(target)-BigInt(myPlayer?.street??'0'))}`:!participating&&mySeat&&BigInt(s.me.balance)<BigInt(s.config.bigBlind)?'筹码不足，请补码或观战':myTurn?'选择操作后确认下注金额':'轮到你时即可操作，当前下注按钮暂不可用'}</small></>}
      </div>
      <div className="room-actions"><button disabled={blocked} onClick={()=>cmd('SPECTATE')}>{mySeat?.sitOut?'本局结束后观战':'观战'}</button><button disabled={blocked} onClick={()=>{if(!participating||window.confirm('退出将立即弃牌；全下者保留底池资格。确定退出房间？'))cmd('LEAVE_ROOM')}}>退出房间 ↗</button></div>
    </footer>
    </>}
    {selected&&<Modal title={selected.seatNo+'号位 · '+selected.nickname} onClose={()=>setSeatDetail(null)}>
      <p>剩余筹码 <b>{fmt(selected.balance)}</b></p><Profit value={selected.profit}/>
      {h?.players[selected.userId]&&<><p>本轮投入 {fmt(h.players[selected.userId].street)}</p>
        <div className="cards">{h.players[selected.userId].hole.map((c:string|null,i:number)=><Card key={i} value={c}/>)}</div>
        {result&&<p>{netLabel(h.players[selected.userId].net)}</p>}</>}
    </Modal>}
    {buy&&<Modal title="补充虚拟筹码" onClose={()=>setBuy(false)}><p className="muted">当前余额 <b>{fmt(s.me.balance)}</b></p><form onSubmit={buyIn}><label>本次买入数量<input inputMode="numeric" maxLength={19} value={buyAmount} onChange={e=>setBuyAmount(e.target.value)} aria-label="买入数量"/></label><p className="fine">虚拟娱乐筹码，无需支付。每次至少 {fmt(s.config.minBuyIn)}。</p>{buyBlocked&&<p className="error">仍在争池，弃牌或结算后可补码。</p>}{error&&<p className="error">{error}</p>}<button className="primary wide" disabled={blocked||buyBlocked||!integer(buyAmount)||BigInt(buyAmount)<BigInt(s.config.minBuyIn)||BigInt(buyAmount)+BigInt(s.me.balance)>1000000000n}>确认买入</button><button type="button" className="text-button wide" onClick={()=>setBuy(false)}>暂不买入，继续观战</button></form></Modal>}
    {reduce&&<Modal title="减少自己的筹码" onClose={()=>setReduce(false)}><form onSubmit={reduceChips}><p>当前余额 <b>{fmt(s.me.balance)}</b></p><label>减少数量<input inputMode="numeric" maxLength={19} value={reduceAmount} onChange={e=>setReduceAmount(e.target.value)} required aria-label="减少数量"/></label><div className="reduce-shortcuts">{[100,500,1000].map(n=><button type="button" key={n} disabled={BigInt(n)>BigInt(s.me.balance)} onClick={()=>setReduceAmount(String(n))}>{fmt(n)}</button>)}<button type="button" onClick={()=>setReduceAmount(s.me.balance)}>全部减去</button></div><p className="balance-preview">操作后余额 <strong>{integer(reduceAmount)&&BigInt(reduceAmount)<=BigInt(s.me.balance)?fmt(BigInt(s.me.balance)-BigInt(reduceAmount)):'—'}</strong></p><p className="fine">仅减少自己的虚拟筹码，操作会记录流水，无需支付。本手结束前不能减码。</p>{error&&<p className="error">{error}</p>}<button className="primary wide" disabled={blocked||participating||!integer(reduceAmount)||BigInt(reduceAmount)===0n||BigInt(reduceAmount)>BigInt(s.me.balance)}>确认减码</button></form></Modal>}

    {history&&<Modal title="手牌记录" onClose={()=>{setHistory(null);setDetail(null)}}><div className="scroll-list">{history.length?history.map(x=><button className="history-item" key={x.id} onClick={async()=>setDetail(await api('/room/hands/'+x.id))}>第 {x.sequence} 手 · {stages[x.status]??x.status}<small>{new Date(x.createdAt).toLocaleString()}</small></button>):<p>尚无手牌记录</p>}{detail&&<div className="history-detail">{[detail.board,...(detail.secondBoard?[detail.secondBoard]:[])].map((board:string[],i)=><div className="cards" key={i}>{detail.secondBoard&&'第'+(i+1)+'套'}{board.map(c=><Card value={c} small key={c}/>)}</div>)}{Object.values(detail.players).map((p:any)=><div key={p.id}>{p.seat}号位 <div className="cards">{p.hole.map((c:string|null,i:number)=><Card value={c} small key={i}/>)}</div><span>{p.showdown?.map((row:any)=>row.name).join(' / ')??p.rankName} · {netLabel(p.net)} · 退回 {fmt(p.refund)}</span></div>)}</div>}</div></Modal>}
    {ledger&&<Modal title="我的筹码流水" onClose={()=>setLedger(null)}><div className="scroll-list">{ledger.map(x=><p key={x.id}>{x.type} · {fmt(x.delta)} <small>{x.before} → {x.after} · {x.reason}</small></p>)}{!ledger.length&&<p>尚无流水</p>}</div></Modal>}
  </div>;
}

function Admin({user,logout}:{user:User;logout:()=>void}){
  const [users,setUsers]=useState<any[]>([]),[room,setRoom]=useState<any>(null),[query,setQuery]=useState(''),[error,setError]=useState(''),[message,setMessage]=useState(''),[tab,setTab]=useState('users'),[create,setCreate]=useState(false),[selected,setSelected]=useState<any>(null),[operation,setOperation]=useState(''),[value,setValue]=useState(''),[reason,setReason]=useState(''),[mode,setMode]=useState('ADD'),[newName,setNewName]=useState(''),[newNick,setNewNick]=useState(''),[newPw,setNewPw]=useState(''),[busy,setBusy]=useState(false),[rows,setRows]=useState<any[]>([]),[config,setConfig]=useState<any>(null),[userFilter,setUserFilter]=useState(''),[handFilter,setHandFilter]=useState(''),[page,setPage]=useState(1),[bulk,setBulk]=useState<any>(null),[bulkAmount,setBulkAmount]=useState(''),[resetProfit,setResetProfit]=useState(false);
  const busyRef=useRef(false),chipRequest=useRef<any>(null),bulkRequest=useRef<any>(null),resetRequest=useRef<string|null>(null);
  async function refresh(){try{const [u,r]=await Promise.all([api('/admin/users?search='+encodeURIComponent(query)+'&page='+page),api('/admin/room')]);setUsers(u);setRoom(r);if(!config)setConfig(r.config)}catch(e){setError((e as Error).message)}}
  useEffect(()=>{refresh();const timer=setInterval(refresh,5000);return()=>clearInterval(timer)},[query,page]);
  async function run(fn:()=>Promise<unknown>,successMessage='操作成功'){if(busyRef.current)return;busyRef.current=true;setBusy(true);setError('');setMessage('');try{await fn();setMessage(successMessage);await refresh();return true}catch(e){setError((e as Error).message);return false}finally{setBusy(false);busyRef.current=false}}
  async function switchTab(t:string){setTab(t);setPage(1);setError('');if(t==='ledger')setRows(await api('/admin/ledger'));if(t==='audit')setRows(await api('/admin/audit'));if(t==='config'){const r=await api('/admin/room');setRoom(r);setConfig(r.config)}}
  async function submitCreate(e:React.FormEvent){e.preventDefault();if(await run(()=>api('/admin/users','POST',{username:newName,nickname:newNick||newName,password:newPw}))){setCreate(false);setNewName('');setNewNick('');setNewPw('')}}
  function select(u:any,op:string){setSelected(u);setOperation(op);setValue(op==='nickname'?u.nickname:'');setReason('');setMode('ADD');setError('');chipRequest.current=null}
  async function submitEdit(e:React.FormEvent){e.preventDefault();let success=false;
    if(operation==='chips')success=!!await run(async()=>{const body={mode,amount:value,reason,requestId:chipRequest.current?.requestId??cryptoId(),expectedBalanceVersion:selected.balanceVersion};chipRequest.current=body;await api('/admin/users/'+selected.id+'/chips','POST',body)});
    else if(operation==='password')success=!!await run(()=>api('/admin/users/'+selected.id+'/reset-password','POST',{password:value}));
    else success=!!await run(()=>api('/admin/users/'+selected.id,'PATCH',{nickname:value}));
    if(success)setSelected(null);
  }
  async function openBulk(){setError('');bulkRequest.current=null;setBulkAmount('');await run(async()=>setBulk(await api('/admin/chips/bulk-preview')),'')}
  async function refreshBulk(){if(await run(async()=>setBulk(await api('/admin/chips/bulk-preview')),''))bulkRequest.current=null}
  async function submitBulk(e:React.FormEvent){e.preventDefault();if(!bulk)return;const success=await run(async()=>{const body=bulkRequest.current??{amount:bulkAmount,requestId:cryptoId(),expectedBalances:Object.fromEntries(bulk.users.map((u:any)=>[u.id,u.balanceVersion]))};bulkRequest.current=body;await api('/admin/chips/bulk-set','POST',body)},`已将 ${bulk.users.length} 个账号的筹码统一设为 ${fmt(bulkAmount)}`);if(success)setBulk(null)}
  const configLabels:Record<string,string>={smallBlind:'小盲',bigBlind:'大盲（小盲 × 2）',minBuyIn:'最低买入（至少20倍大盲）',actionTimeoutSeconds:'行动时限（秒）',readyTimeoutSeconds:'准备时限（秒）',resultDisplaySeconds:'结算展示（秒）',startCountdownSeconds:'开局倒计时（秒）',maxSeats:'座位数（2～12）'};
  const preview=selected&&operation==='chips'&&integer(value)?mode==='SET'?BigInt(value):mode==='ADD'?BigInt(selected.balance)+BigInt(value):BigInt(selected.balance)-BigInt(value):null;
  return <div className="admin"><header className="topbar"><a className="brand" href="/">♠ 同桌 <small>管理台</small></a><div className="top-right"><a href="/" className="button">返回牌桌</a><span>{user.nickname}</span><button onClick={logout}>退出登录</button></div></header><main><div className="admin-heading"><div><span className="eyebrow">TABLE CONTROL</span><h1>牌桌管理</h1><p className="muted">账号、筹码与房间，一处掌握。</p></div><div className="admin-heading-actions"><button className="bulk-trigger" disabled={busy||room?.phase==='PLAYING'} onClick={openBulk}>统一设置所有人筹码</button><button className="primary" onClick={()=>{setError('');setCreate(true)}}>＋ 创建玩家</button></div></div>{room&&<div className="stats"><div><span>房间状态</span><b>{stages[room.phase]}</b></div><div><span>在线成员</span><b>{room.onlineCount} <small>人</small></b></div><div><span>下一手</span><b>{room.paused?'已暂停':'允许开局'}</b></div><div><span>数据库</span><b className="positive">正常</b></div></div>}
    <nav className="tabs">{[['users','玩家账号'],['ledger','筹码流水'],['audit','管理日志'],['config','房间配置']].map(([id,label])=><button key={id} className={tab===id?'active':''} onClick={()=>switchTab(id).catch(e=>setError(e.message))}>{label}</button>)}</nav>{error&&<p className="error" role="alert">{error}</p>}{message&&<p className="success">{message}</p>}
    {tab==='users'&&<section className="admin-card"><div className="list-toolbar"><h2>玩家列表</h2><div className="user-batch-actions"><button className="bulk-trigger" disabled={busy} onClick={openBulk}>同步所有人筹码</button><button disabled={busy} onClick={()=>{setError('');resetRequest.current=null;setResetProfit(true)}}>清零所有人盈亏</button></div><input placeholder="搜索用户名或昵称" value={query} onChange={e=>{setQuery(e.target.value);setPage(1)}}/></div><div className="table-overflow"><table><thead><tr><th>玩家</th><th>状态 / 座位</th><th>筹码余额</th><th>累计盈亏</th><th>创建时间</th><th>管理操作</th></tr></thead><tbody>{users.map(u=><tr key={u.id}><td><b>{u.nickname}</b><small>{u.username} {u.role==='admin'?'· 管理员':''}</small></td><td><span className={u.disabled?'negative':u.online?'positive':'muted'}>{u.disabled?'已禁用':u.online?'在线':'离线'}</span><small>{u.seat?u.seat+'号位 · '+(u.participating?'本手参与':'等待准备'):'观战 / 未入座'}</small></td><td className="balance-cell">{fmt(u.balance)}</td><td><Profit value={u.profit}/></td><td>{new Date(u.createdAt).toLocaleString()}</td><td className="row-actions"><button onClick={()=>select(u,'chips')}>筹码</button><button onClick={()=>select(u,'nickname')}>昵称</button><button onClick={()=>select(u,'password')}>重置密码</button>{u.role!=='admin'&&<><button disabled={busy} onClick={()=>{if(confirm(`确定${u.disabled?'启用':'禁用'} ${u.nickname}？禁用将撤销登录。`))run(()=>api('/admin/users/'+u.id,'PATCH',{disabled:!u.disabled}))}}>{u.disabled?'启用':'禁用'}</button><button className="danger-text" disabled={busy} onClick={()=>{if(confirm(`确定删除 ${u.nickname}？将保留其历史记录，用户名不能复用。`))run(()=>api('/admin/users/'+u.id,'DELETE'))}}>删除</button></>}</td></tr>)}</tbody></table></div><div className="pagination"><button disabled={page===1} onClick={()=>setPage(page-1)}>上一页</button><span>第 {page} 页</span><button disabled={users.length<50} onClick={()=>setPage(page+1)}>下一页</button></div></section>}
    {(tab==='ledger'||tab==='audit')&&<section className="admin-card"><h2>{tab==='ledger'?'筹码变动流水':'管理操作审计'}</h2>{tab==='ledger'&&<div className="list-toolbar"><input placeholder="用户 ID（可选）" value={userFilter} onChange={e=>setUserFilter(e.target.value)}/><input placeholder="手牌 ID（可选）" value={handFilter} onChange={e=>setHandFilter(e.target.value)}/><button onClick={()=>run(async()=>{setPage(1);setRows(await api('/admin/ledger?userId='+encodeURIComponent(userFilter)+'&handId='+encodeURIComponent(handFilter)))})}>筛选</button></div>}<div className="table-overflow"><table><thead><tr><th>时间</th><th>类型 / 操作</th><th>目标用户</th><th>变动 / 详情</th><th>原因</th></tr></thead><tbody>{rows.map(x=><tr key={x.id}><td>{new Date(x.createdAt).toLocaleString()}</td><td>{x.type??x.operation}</td><td>{x.userId??x.targetId}</td><td>{tab==='ledger'?`${fmt(x.delta)}（${x.before} → ${x.after}）`:JSON.stringify(x.data)}</td><td>{x.reason}</td></tr>)}</tbody></table></div><div className="pagination"><button disabled={page===1||busy} onClick={()=>run(async()=>{const n=page-1;setRows(await api('/admin/'+tab+'?page='+n+'&userId='+encodeURIComponent(userFilter)+'&handId='+encodeURIComponent(handFilter)));setPage(n)})}>上一页</button><span>第 {page} 页</span><button disabled={rows.length<50||busy} onClick={()=>run(async()=>{const n=page+1;setRows(await api('/admin/'+tab+'?page='+n+'&userId='+encodeURIComponent(userFilter)+'&handId='+encodeURIComponent(handFilter)));setPage(n)})}>下一页</button></div></section>}
    {tab==='config'&&room&&config&&<section className="admin-card"><div className="list-toolbar"><div><h2>房间参数</h2><p className="muted">等待状态可修改，保存会取消倒计时并清除所有准备。</p></div><button disabled={busy} onClick={()=>run(()=>api('/admin/room/'+(room.paused?'resume':'pause'),'POST',{}))}>{room.paused?'恢复开局':'暂停下一手'}</button></div><form onSubmit={e=>{e.preventDefault();run(()=>api('/admin/room/config','PATCH',{config,expectedVersion:room.version}))}}><div className="config-grid">{Object.entries(configLabels).map(([k,label])=><label key={k}>{label}<input type="number" required value={config[k]} onChange={e=>setConfig({...config,[k]:['smallBlind','bigBlind','minBuyIn'].includes(k)?e.target.value:Number(e.target.value)})}/></label>)}</div><button className="primary" disabled={busy||!['WAITING','STARTING'].includes(room.phase)}>保存配置</button></form></section>}
  </main>
  {resetProfit&&<Modal title="清零所有人盈亏" onClose={()=>setResetProfit(false)}><p>将所有账号的累计水上、水下记录清零，从此重新累计。现有筹码和历史牌局保持不变，进行中的本手在结算后计入新盈亏。</p>{error&&<p className="error">{error}</p>}<button className="primary wide" disabled={busy} onClick={async()=>{resetRequest.current??=cryptoId();if(await run(()=>api('/admin/profits/reset','POST',{requestId:resetRequest.current}),'已清零所有玩家的累计盈亏'))setResetProfit(false)}}>确认清零所有人盈亏</button></Modal>}
  {bulk&&<Modal title="统一设置所有人筹码" onClose={()=>setBulk(null)}><form onSubmit={submitBulk}><p>将全部 <b>{bulk.users.length}</b> 个未删除账号（含管理员、离线和禁用账号）的余额统一设置为指定值。</p><label>统一余额<input inputMode="numeric" maxLength={10} required value={bulkAmount} onChange={e=>{setBulkAmount(e.target.value);bulkRequest.current=null}} aria-label="统一余额" placeholder="例如 1000"/></label><p className="fine">这是设置最终余额，会增加或扣减筹码。当前手牌结束后才能执行，每个账号均有流水记录。</p><div className="bulk-preview">{bulk.users.map((u:any)=><div key={u.id}><span>{u.nickname} · {u.username}</span><span>{fmt(u.balance)} → <b>{integer(bulkAmount)?fmt(bulkAmount):'—'}</b></span></div>)}</div>{bulk.handInProgress&&<p className="error">当前有进行中的手牌，请结束后刷新预览。</p>}{error&&<p className="error">{error}</p>}<button type="button" className="text-button" disabled={busy} onClick={refreshBulk}>刷新全部账号预览</button><button className="primary wide" disabled={busy||bulk.handInProgress||!integer(bulkAmount)||BigInt(bulkAmount)>1000000000n}>确认统一设置 {bulk.users.length} 人余额</button></form></Modal>}
  {create&&<Modal title="创建玩家账号" onClose={()=>setCreate(false)}><form onSubmit={submitCreate}><label>用户名<input value={newName} onChange={e=>setNewName(e.target.value)} pattern="[A-Za-z0-9_]{1,32}" required maxLength={32}/></label><label>昵称<input value={newNick} onChange={e=>setNewNick(e.target.value)} maxLength={20} placeholder="不填则使用用户名"/></label><label>初始密码<input type="password" value={newPw} onChange={e=>setNewPw(e.target.value)} minLength={8} maxLength={128} required autoComplete="new-password"/></label><p className="fine">新账号初始筹码为 0，角色固定为普通玩家。</p>{error&&<p className="error">{error}</p>}<button className="primary wide" disabled={busy}>创建账号</button></form></Modal>}
  {selected&&<Modal title={operation==='chips'?'调整筹码':operation==='password'?'重置密码':'修改昵称'} onClose={()=>setSelected(null)}><p>{selected.nickname} · {selected.username}</p><form onSubmit={submitEdit}>{operation==='chips'&&<><p className="muted">当前余额：{fmt(selected.balance)}</p>{selected.participating&&<p className="error">本手参与者在结算前不能改码。</p>}<label>操作方式<select value={mode} onChange={e=>{setMode(e.target.value);chipRequest.current=null}}><option value="ADD">增加筹码</option><option value="SUBTRACT">扣减筹码</option><option value="SET">设置余额</option></select></label></>}<label>{operation==='password'?'新密码（8～128位）':operation==='chips'?'筹码数量':'新昵称'}<input type={operation==='password'?'password':'text'} inputMode={operation==='chips'?'numeric':undefined} value={value} onChange={e=>{setValue(e.target.value);chipRequest.current=null}} required minLength={operation==='password'?8:undefined} maxLength={operation==='password'?128:operation==='nickname'?20:19}/></label>{operation==='chips'&&<><label>调整原因（选填）<input placeholder="可不填，直接确认即可" aria-required="false" maxLength={500} value={reason} onChange={e=>{setReason(e.target.value);chipRequest.current=null}}/></label><p>预期余额：<strong>{preview!==null?fmt(preview):'—'}</strong></p></>}{error&&<p className="error">{error}</p>}<button className="primary wide" disabled={busy||(operation==='chips'&&(selected.participating||preview===null||preview<0n))}>确认修改</button></form></Modal>}
  </div>;
}
function cryptoId(){return globalThis.crypto?.randomUUID?.()??'r-'+Date.now().toString(36)+'-'+Array.from(crypto.getRandomValues(new Uint32Array(3)),n=>n.toString(36)).join('')}
createRoot(document.getElementById('root')!).render(<App/>);
