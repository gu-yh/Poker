export const symbols:Record<string,string>={c:'♣',d:'♦',h:'♥',s:'♠'};
export function Card({value,small=false,empty=false}:{value?:string|null;small?:boolean;empty?:boolean}){
  if(empty) return <div className={'card empty '+(small?'small':'')}>+</div>;
  if(!value) return <div className={'card back '+(small?'small':'')} aria-label="隐藏手牌"><span>♠</span></div>;
  return <div className={'card '+(small?'small ':'')+('dh'.includes(value[1])?'red':'black')} aria-label={value}><b>{value[0]==='T'?'10':value[0]}</b><span>{symbols[value[1]]}</span></div>;
}
