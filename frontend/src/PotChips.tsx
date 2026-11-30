import {useLayoutEffect, useRef, type CSSProperties} from 'react';
import {fmt} from './model';

// Denser steps near the blinds keep small pots visually distinct.
const levels=[1,10,25,50,75,100,150,200,300,400,500,650,800,1000,1250,1500,1800,2100,2500,3000,3500,4000,4500,5000];

export function PotChips({amount, collected=false, compact=false}:{amount:bigint; collected?:boolean; compact?:boolean}){
  const count=Math.min(compact?6:levels.length,levels.filter(n=>amount>=n).length);
  const columns=Math.ceil(count/6);
  return <span className={'pot-chips'+(collected?' collected':'')} data-chips={count} aria-hidden="true"
    style={{'--columns':columns} as CSSProperties}>
    {Array.from({length:count},(_,i)=><i key={i} className={'chip-disc chip-color-'+Math.floor(i/6)}
      style={{'--column':Math.floor(i/6),'--layer':i%6} as CSSProperties}/>)}
  </span>;
}

export function ChipPayout({seat,amount,at,now,width,height}:{seat:number;amount:bigint;at:number;now:number;width:number;height:number}){
  const packet=useRef<HTMLDivElement>(null);
  const clock=useRef(now);
  clock.current=now;
  useLayoutEffect(()=>{
    const el=packet.current;
    const stage=el?.parentElement;
    const pot=stage?.querySelector('.pot-total .pot-chips');
    const seatEl=stage?.querySelector(`.fit-seat[data-seat="${seat}"]`);
    const delay=(at-clock.current)*1000;
    const duration=1650;
    if(!el || !stage || !pot || !seatEl || delay<=-duration || matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const origin=stage.getBoundingClientRect(), from=pot.getBoundingClientRect(), to=seatEl.getBoundingClientRect();
    const x=from.left+from.width/2, y=from.top+from.height/2;
    const dx=to.left+to.width/2-x, dy=to.top+to.height/2-y;
    // Land at the near edge of the seat, keeping the player's cards visible.
    const edge=Math.min((to.width/2+12)/(Math.abs(dx)||1),(to.height/2+12)/(Math.abs(dy)||1),1);
    const endX=dx*(1-edge), endY=dy*(1-edge);
    el.style.left=(x-origin.left)+'px';
    el.style.top=(y-origin.top)+'px';
    const end=`translate(${endX}px,${endY}px)`;
    const animation=el.animate([
      {transform:'translate(0,0) scale(.68)',opacity:0,offset:0},
      {transform:'translate(0,0) scale(.85)',opacity:1,offset:.10,easing:'cubic-bezier(.32,.05,.22,1)'},
      {transform:end,opacity:1,offset:.65},
      {transform:end,opacity:1,offset:.88},
      {transform:end,opacity:0,offset:1}
    ],{duration,delay});
    return ()=>animation.cancel();
  },[seat,at,width,height]);
  return <div ref={packet} className="payout-flight" data-seat={seat} aria-hidden="true">
    <PotChips amount={amount} compact/><b>+{fmt(amount)}</b>
  </div>;
}
