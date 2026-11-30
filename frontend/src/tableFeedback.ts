import {useEffect, useRef, useState} from 'react';

const files = {
  cut:'card-shuffle', deal:'card-slide-1', fold:'card-shove-1',
  check:'card-place-1', chips:'chip-lay-1', raise:'chips-stack-1', allIn:'chips-collide-1'
} as const;
type Sound = keyof typeof files;
const actions:Record<string,Sound> = {
  FOLD:'fold', CHECK:'check', CALL:'chips', BET_TO:'chips', RAISE_TO:'raise', ALL_IN:'allIn'
};


export function useTableFeedback(hand:any, online:boolean, turn:string|null, now:number) {
  const [sound,setSound]=useState(()=>localStorage.getItem('table-sound')!=='off');
  const [notify,setNotify]=useState(()=>localStorage.getItem('table-notify')!=='off' &&
    'Notification' in window && Notification.permission==='granted');
  const [message,setMessage]=useState('');
  const audio=useRef<AudioContext|null>(null);
  const samples=useRef(new Map<Sound,AudioBuffer>());
  const clock=useRef(now);
  clock.current=now;

  useEffect(()=>{
    if(!sound || !('AudioContext' in window)) return;
    const context=new AudioContext();
    audio.current=context;
    if(navigator.userActivation?.hasBeenActive) void context.resume().catch(()=>{});
    const buffers=new Map<Sound,AudioBuffer>();
    samples.current=buffers;
    const resume=()=>{if(context.state==='suspended') void context.resume().catch(()=>{});};
    window.addEventListener('pointerdown',resume);
    window.addEventListener('keydown',resume);
    for(const [key,file] of Object.entries(files)){
      void fetch('/assets/table-audio/'+file+'.ogg').then(r=>r.arrayBuffer())
        .then(data=>context.decodeAudioData(data)).then(buf=>buffers.set(key as Sound,buf)).catch(()=>{});
    }
    return ()=>{
      window.removeEventListener('pointerdown',resume);
      window.removeEventListener('keydown',resume);
      audio.current=null; void context.close().catch(()=>{});
    };
  },[sound]);

  function play(key:Sound){
    const ctx=audio.current, buf=samples.current.get(key);
    if(!ctx || ctx.state!=='running' || !buf || document.hidden)return;
    const node=ctx.createBufferSource(),gain=ctx.createGain();
    node.buffer=buf; gain.gain.value=.36; node.connect(gain).connect(ctx.destination);node.start();
  }

  const dealt=useRef(new Set<string>());
  const previously=useRef<{id:string; count:number}|null>(null);
  useEffect(()=>{
    const last=previously.current;
    if(!hand || !online){previously.current=null;return;}
    const fresh=last?.id!==hand.id;
    if(fresh)dealt.current.clear();
    if(last && !fresh && hand.actionCount>last.count){
      const action=hand.latestAction;
      if(actions[action]) play(actions[action]);
    }
    previously.current={id:hand.id,count:hand.actionCount};
    const timers:number[]=[];
    function cue(key:string,at:number,sample:Sound){
      if(!at || dealt.current.has(key))return;
      const delay=(at-clock.current)*1000;
      if(delay < -650 || (fresh && delay < -200 && key!=='cut')) {dealt.current.add(key);return;}
      timers.push(window.setTimeout(()=>{dealt.current.add(key);play(sample);},Math.max(0,delay)));
    }
    cue('cut',hand.cutStartedAt,'cut');
    for(let i=0;i<(hand.dealOrder?.length??0)*2;i++){
      cue('hole'+i,hand.dealStartedAt+i*hand.dealInterval,'deal');
    }
    const times=new Set<number>([...(hand.boardDealtAt??[]),...(hand.secondBoardDealtAt??[])]);
    times.forEach(at=>cue('board'+at,at,'deal'));
    return ()=>timers.forEach(clearTimeout);
  },[hand,online]);

  useEffect(()=>{
    if(notify && 'serviceWorker' in navigator)
      void navigator.serviceWorker.register('/turn-notifications.js').catch(()=>{});
  },[notify]);

  const sent=useRef('');
  useEffect(()=>{
    if(!turn || !online) return;
    const original=document.title;
    const token=turn;
    const tag='holdem-turn-'+token;
    document.title='轮到你行动 · 同桌';
    let active=true, note:Notification|undefined, worker:ServiceWorkerRegistration|undefined;
    const away=()=>document.hidden || !document.hasFocus();
    function dismiss(){
      note?.close();
      if(worker) void worker.getNotifications({tag}).then(items=>items.forEach(n=>n.close())).catch(()=>{});
    }
    function remind(){
      if(!away()){dismiss();return;}
      if(!notify || sent.current===token || !('Notification' in window) || Notification.permission!=='granted')return;
      const options={body:'回到同桌查看牌局。',tag};
      sent.current=token;
      try{
        note=new Notification('轮到你行动',options);
        note.onclick=()=>{window.focus();note?.close();};
      }catch{
        if('serviceWorker' in navigator) void navigator.serviceWorker.ready.then(async reg=>{
          if(!active || !away())return;
          worker=reg;
          await reg.showNotification('轮到你行动',options);
          if(!active || !away())dismiss();
        }).catch(()=>{});
      }
    }
    remind();
    document.addEventListener('visibilitychange',remind);
    window.addEventListener('blur',remind);
    window.addEventListener('focus',remind);
    return ()=>{
      active=false; document.title=original; dismiss();
      document.removeEventListener('visibilitychange',remind);
      window.removeEventListener('blur',remind);
      window.removeEventListener('focus',remind);
    };
  },[turn,online,notify]);

  async function toggleNotify(){
    if(notify){localStorage.setItem('table-notify','off');setNotify(false);setMessage('');return;}
    if(!window.isSecureContext || !('Notification' in window)){
      setMessage('当前浏览器不支持系统通知，牌桌内仍会提示。');return;
    }
    try{
      const granted=await Notification.requestPermission()==='granted';
      setNotify(granted);localStorage.setItem('table-notify',granted?'on':'off');
      setMessage(granted?'回合通知已开启':'系统通知未开启，可在浏览器的网站权限中更改。');
    }catch{setMessage('浏览器未允许通知，牌桌内仍会提示。');}
  }
  function toggleSound(){localStorage.setItem('table-sound',sound?'off':'on');setSound(!sound);}
  return {sound,notify,message,toggleNotify,toggleSound};
}
