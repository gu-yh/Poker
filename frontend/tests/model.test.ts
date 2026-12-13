import {test,expect} from 'vitest';
import {fmt,integer,shortcut,potShortcut} from '../src/model';
test('pot bets use the pot after calling and never auto-clamp into an all-in',()=>{
  const limits={toCall:'15',minRaiseTo:'40',maxRaiseTo:'100',raiseAllowed:true};
  expect(potShortcut('半池','45','20',limits)).toEqual({target:'50',disabled:false});
  expect(potShortcut('1/3池','45','20',limits).target).toBe('40');
  expect(potShortcut('2/3池','46','20',limits).target).toBe('61');
  expect(potShortcut('满池','80','20',limits)).toEqual({target:'115',disabled:true});
  expect(potShortcut('半池','55','0',{...limits,toCall:'0',minRaiseTo:'10'}).target).toBe('28');
  expect(potShortcut('满池','45','20',{...limits,raiseAllowed:false}).disabled).toBe(true);
});
test('amounts keep BIGINT precision',()=>{expect(fmt('9007199254740993')).toBe('9,007,199,254,740,993');expect(integer('1e3')).toBe(false);expect(integer('-1')).toBe(false);expect(integer('0.5')).toBe(false)});
test('shortcuts never silently clamp',()=>{expect(shortcut(2,'30','10','50','100',true)).toEqual({target:'60',disabled:false});expect(shortcut(5,'30','10','50','100',true).disabled).toBe(true);expect(shortcut(2,'0','10','10','100',true).target).toBe('20');expect(shortcut(2,'10','10','20','100',false).disabled).toBe(true)});

import {fitTable} from '../src/model';
test('all seats fit without scroll or overlap at desktop, portrait and short landscape sizes',()=>{
 for(const [w,h] of [[1400,540],[980,440],[380,440],[824,170],[300,250]]) for(const n of [2,3,6,9,12]) {
  const l=fitTable(w,h,n);
  for(const p of l.points){expect(p.x-l.seatWidth/2).toBeGreaterThanOrEqual(0);expect(p.x+l.seatWidth/2).toBeLessThanOrEqual(w);expect(p.y-l.seatHeight/2).toBeGreaterThanOrEqual(0);expect(p.y+l.seatHeight/2).toBeLessThanOrEqual(h)}
  for(let i=0;i<n;i++)for(let j=i+1;j<n;j++)expect(Math.abs(l.points[i].x-l.points[j].x)>=l.seatWidth || Math.abs(l.points[i].y-l.points[j].y)>=l.seatHeight).toBe(true);
 }
});

import {seatSlots,seatPosition} from '../src/model';
test('joining keeps every physical seat in place for another player',()=>{
 const before=seatSlots(12,[{seatNo:9,userId:'self'}]);
 const after=seatSlots(12,[{seatNo:9,userId:'self'},{seatNo:2,userId:'friend'}]);
 expect(before).toHaveLength(12);expect(after).toHaveLength(12);
 expect(before.map(s=>s.seatNo)).toEqual(after.map(s=>s.seatNo));
 expect(after.filter(s=>s.userId==='')).toHaveLength(10);
 const l=fitTable(1400,540,12);
 expect(seatPosition(l,9,9,12)).toEqual(seatPosition(l,before[8].seatNo,9,12));
 // A participant kept for the current hand and a waiting newcomer each use their own slot.
 const during=seatSlots(12,[{seatNo:7,userId:'waiting'}],[{seat:3,id:'playing'}]);
 expect(during[2].userId).toBe('playing');expect(during[6].userId).toBe('waiting');
});
test('every personal seat is bottom centre, including a two-seat landscape table',()=>{
 for(const [w,h] of [[1400,540],[980,440],[380,400],[824,150],[300,200]])for(const n of [2,3,6,9,12]) {
  const l=fitTable(w,h,n);
  for(let own=1;own<=n;own++) {
   const self=seatPosition(l,own,own,n);
   expect(self.left).toBeCloseTo(w/2,8);expect(self.top+l.seatHeight/2).toBeCloseTo(h-6,8);
   const centre={x:w/2-l.centerWidth*l.centerScale/2,y:h/2-l.centerHeight*l.centerScale/2,w:l.centerWidth*l.centerScale,h:l.centerHeight*l.centerScale};
   for(let seat=1;seat<=n;seat++) {
    const p=seatPosition(l,seat,own,n);
    expect(Math.abs(p.left-w/2)>=(l.seatWidth+centre.w)/2 || Math.abs(p.top-h/2)>=(l.seatHeight+centre.h)/2).toBe(true);
   }
  }
 }
});
