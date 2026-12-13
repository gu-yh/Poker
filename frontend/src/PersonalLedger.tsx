import {useEffect,useState} from 'react';
import {Card} from './Card';
import {fmt} from './model';

const labels:Record<string,string> = {
  POST_BLIND:'支付盲注', BET:'下注', POT_AWARD:'赢得底池',
  UNCALLED_RETURN:'退回未跟注筹码', HAND_VOID_REFUND:'牌局作废退款',
  BUY_IN:'买入筹码', SELF_REDUCE:'主动减码', ADMIN_ADJUST:'管理员调码',
};

export function ledgerLabel(type:string){
  return labels[type] ?? '其他筹码变动';
}

export function ledgerReason({type,reason}:{type:string;reason:string}){
  return reason === type ? '' : reason;
}

export type LedgerEntry = {
  id:number; handId:string|null; handSequence:number|null; holeCards:string[]|null;
  type:string; reason:string; delta:string; before:string; after:string;
};

export function LedgerEntries({entries}:{entries:LedgerEntry[]}){
  const groups:LedgerEntry[][] = [];
  for(const entry of entries){
    const last = groups.at(-1);
    if(last && last[0].handId === entry.handId) last.push(entry);
    else groups.push([entry]);
  }
  return <>{groups.map(group=>{
    const first = group[0];
    return <section className="ledger-group" key={first.id}>
      <header>
        <h3>{first.handId ? (first.handSequence != null ? '第 '+first.handSequence+' 手' : '历史牌局流水') : '账户变动'}</h3>
        {first.handId && <div className="ledger-hole">{first.holeCards?.length === 2
          ? <>我的底牌 {first.holeCards.map(card=><Card key={card} value={card} small/>)}</>
          : '底牌未留存'}</div>}
      </header>
      <ul>{group.map(entry=>{
        const delta = BigInt(entry.delta);
        const reason = ledgerReason(entry);
        return <li key={entry.id}>
          <div className="ledger-line"><span>{ledgerLabel(entry.type)}</span>
            <strong className={delta > 0n ? 'credit' : delta < 0n ? 'debit' : ''}>{delta > 0n ? '+' : ''}{fmt(delta)}</strong>
          </div>
          <div className="ledger-balance">余额 {fmt(entry.before)} → {fmt(entry.after)}</div>
          {reason && <div className="ledger-reason">{reason}</div>}
        </li>;
      })}</ul>
    </section>;
  })}</>;
}

export function PersonalLedger({fetchPage}:{fetchPage:(beforeId?:number)=>Promise<LedgerEntry[]>}){
  const [entries,setEntries] = useState<LedgerEntry[]>([]);
  const [request,setRequest] = useState<{beforeId?:number}>({});
  const [more,setMore] = useState(false);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  useEffect(()=>{
    let active = true;
    setLoading(true);
    setError('');
    fetchPage(request.beforeId).then(rows=>{
      if(!active) return;
      setEntries(previous=>request.beforeId === undefined ? rows : [...previous,...rows]);
      setMore(rows.length === 50);
    }).catch(()=>{
      if(active) setError('流水加载失败，请重试。');
    }).finally(()=>{if(active) setLoading(false)});
    return ()=>{active=false};
  },[fetchPage,request]);
  return <div className="scroll-list ledger-list">
    <LedgerEntries entries={entries}/>
    {loading && <p role="status">正在加载流水…</p>}
    {error && <div role="alert">{error} <button onClick={()=>setRequest({...request})}>重试</button></div>}
    {!loading && !error && (more
      ? <button className="ledger-more" onClick={()=>setRequest({beforeId:entries.at(-1)!.id})}>查看更早流水</button>
      : !entries.length && <p>尚无流水</p>)}
  </div>;
}
