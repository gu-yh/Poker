import {renderToStaticMarkup} from 'react-dom/server';
import {expect,test} from 'vitest';
import {LedgerEntries,type LedgerEntry} from '../src/PersonalLedger';

test('each hand shows its own cards once and preserves the order of chip movements',()=>{
  const award:LedgerEntry={id:4,handId:'second',handSequence:2,holeCards:['Th','As'],
    type:'POT_AWARD',reason:'POT_AWARD',delta:'1965',before:'0',after:'1965'};
  const rows=[award,
    {...award,id:3,type:'BET',reason:'BET',delta:'-2985',before:'2985',after:'0'},
    {...award,id:2,handId:'first',handSequence:1,holeCards:null,type:'POST_BLIND',reason:'POST_BLIND'},
    {...award,id:1,handId:null,handSequence:null,holeCards:null,type:'ADMIN_ADJUST',reason:'本地预览起始筹码'}];
  const html=renderToStaticMarkup(<LedgerEntries entries={rows}/>);
  expect(html.match(/我的底牌/g)).toHaveLength(1);
  expect(html).toMatch(/第 2 手.*10<.*♥.*A<.*♠.*赢得底池.*\+1,965.*余额 0 → 1,965.*下注.*-2,985.*第 1 手.*底牌未留存.*支付盲注.*账户变动.*管理员调码.*本地预览起始筹码/);
  expect(html).not.toMatch(/POT_AWARD|POST_BLIND|ADMIN_ADJUST|BET/);
});
