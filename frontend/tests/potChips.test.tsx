import {renderToStaticMarkup} from 'react-dom/server';
import {expect,test} from 'vitest';
import {PotChips} from '../src/PotChips';

test('chip piles grow with the pot and reach their cap at 5000',()=>{
  const count=(amount:bigint)=>renderToStaticMarkup(<PotChips amount={amount}/>).split('class="chip-disc').length-1;
  expect([0n,1n,25n,500n,2500n,4999n,5000n,9007199254740993n].map(count)).toEqual([0,1,3,11,19,23,24,24]);
});
