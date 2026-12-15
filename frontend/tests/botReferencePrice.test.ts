import {test} from 'node:test';
import assert from 'node:assert/strict';
import {botReferencePrice} from '../src/trading/botReferencePrice';

test('Mark transfer uses the symbol tick without floating point drift',()=>{
 assert.equal(botReferencePrice('60470.73876812','0.10'),'60470.7');
 assert.equal(botReferencePrice('60470.75876812','0.10'),'60470.8');
 assert.equal(botReferencePrice('0.0000123456789','0.00000001'),'0.00001235');
 assert.equal(botReferencePrice('60470.73876812',undefined),null);
 assert.equal(botReferencePrice('60470.73876812','0'),null);
});
