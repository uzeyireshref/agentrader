import {test} from 'node:test';
import assert from 'node:assert/strict';
import {formatIndicator} from '../src/indicators/indicatorFormat';

test('small indicator values retain their sign and differ from real zero for coarse ticks',()=>{
 for(const kind of ['EMA','ATR','MACD','BB'] as const){
  assert.notEqual(formatIndicator(.0000123456,kind,.1),formatIndicator(0,kind,.1));
  assert.match(formatIndicator(-.0000123456,kind,.1),/^-/);
  assert.match(formatIndicator(1e-14,kind,.1),/e-14$/);
 }
 assert.equal(formatIndicator(0,'RSI',.1),'0,00');
 assert.equal(formatIndicator(undefined,'MACD',.1),'—');
 assert.equal(formatIndicator(NaN,'ATR',.1),'—');
});
