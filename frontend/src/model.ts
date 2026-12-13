export const fmt = (n: string | number | bigint | undefined) => BigInt(n ?? 0).toLocaleString('zh-CN');
export const integer = (v:string) => /^[0-9]+$/.test(v);
const fractions = {'1/3池':[1n,3n], '半池':[1n,2n], '2/3池':[2n,3n], '满池':[1n,1n]} as const;
type RaiseLimits = {toCall:string;minRaiseTo:string;maxRaiseTo:string;raiseAllowed:boolean};
export function potShortcut(label:keyof typeof fractions,pot:string,currentBet:string,legal:RaiseLimits) {
  const [numerator,denominator] = fractions[label];
  const calledPot = BigInt(pot) + BigInt(legal.toCall);
  const raise = (calledPot * numerator + denominator / 2n) / denominator;
  const target = BigInt(currentBet) + raise;
  return {
    target:target.toString(),
    disabled:!legal.raiseAllowed || raise===0n || target<BigInt(legal.minRaiseTo) || target>BigInt(legal.maxRaiseTo),
  };
}
export function shortcut(mult:number,bet:string,bb:string,min:string,max:string,allowed:boolean) {
  const base=BigInt(bet)>BigInt(bb)?BigInt(bet):BigInt(bb);
  const target=base*BigInt(mult);
  return {target:target.toString(),disabled:!allowed || target<BigInt(min) || target>BigInt(max)};
}
export const stages: Record<string,string>={WAITING:'等待入座',STARTING:'即将发牌',PLAYING:'牌局进行中',RESULT:'本手结算',PREFLOP:'翻牌前',FLOP:'翻牌',TURN:'转牌',RIVER:'河牌',VOTING:'全下投票',RUNOUT:'全下发牌',SETTLED:'结算',VOID:'手牌作废'};
export type User={id:string;username:string;nickname:string;role:string;balance:string;balanceVersion:number;profit:string;mustChangePassword:boolean;disabled:boolean;deleted:boolean;createdAt:string};
export type State=any;

export function fitTable(width:number,height:number,count:number) {
  const n=Math.max(1,count),w=Math.max(1,width),h=Math.max(1,height);
  const angleOffset=Math.PI/2;
  let seatWidth=Math.min(n<=6?190:154,(w-24)/(n>=9?5:n>=6?4.5:3.3));
  let seatHeight=Math.min(n<=6?142:124,(h-24)/(n>=9?5:n>=6?4.2:3.2));
  seatWidth=Math.max(4,seatWidth);seatHeight=Math.max(4,seatHeight);
  const points=()=>Array.from({length:n},(_,i)=>{const a=angleOffset+i*2*Math.PI/n;return {x:w/2+Math.cos(a)*(w-seatWidth-12)/2,y:h/2+Math.sin(a)*(h-seatHeight-12)/2}});
  for(let k=0;k<40;k++) {
    const p=points();let overlap=false;
    for(let i=0;i<n;i++) for(let j=i+1;j<n;j++) if(Math.abs(p[i].x-p[j].x)<seatWidth+2&&Math.abs(p[i].y-p[j].y)<seatHeight+2)overlap=true;
    if(!overlap)break;seatWidth*=.96;seatHeight*=.96;
  }
  const innerScale=Math.min(1,seatHeight/68,seatWidth/64);
  // Fit the complete central display between the seat boxes, including diagonals.
  const centerWidth=360,centerHeight=230;
  let centerScale=Math.min(1,(w-12)/centerWidth,(h-12)/centerHeight);
  for(const p of points()) {
    const gapX=Math.abs(p.x-w/2)-seatWidth/2-7;
    const gapY=Math.abs(p.y-h/2)-seatHeight/2-7;
    centerScale=Math.min(centerScale,Math.max(gapX/(centerWidth/2),gapY/(centerHeight/2)));
  }
  return {width:w,height:h,angleOffset,seatWidth,seatHeight,innerScale,points:points(),radiusX:(w-seatWidth-12)/2,radiusY:(h-seatHeight-12)/2,cardWidth:56,centerWidth,centerHeight,centerScale:Math.max(.01,centerScale)};
}

export function seatSlots(maxSeats:number,occupied:{seatNo:number;userId:string}[],handPlayers:{seat:number;id:string}[]=[]) {
  return Array.from({length:maxSeats},(_,i)=>{
    const seatNo=i+1,seat=occupied.find(s=>s.seatNo===seatNo),participant=handPlayers.find(p=>p.seat===seatNo);
    return {seatNo,userId:seat?.userId??participant?.id??''};
  });
}

export function seatPosition(layout:ReturnType<typeof fitTable>,seatNo:number,ownSeatNo:number,maxSeats:number) {
  const angle=Math.PI/2+((seatNo-ownSeatNo+maxSeats)%maxSeats)*2*Math.PI/maxSeats;
  return {left:layout.width/2+Math.cos(angle)*layout.radiusX,top:layout.height/2+Math.sin(angle)*layout.radiusY};
}
