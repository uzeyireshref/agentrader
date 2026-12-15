import {test} from 'node:test';
import assert from 'node:assert/strict';
import {botReferencePrice,orderReferencePrice} from '../src/trading/botReferencePrice';

test('Mark transfer uses the symbol tick without floating point drift',()=>{
 assert.equal(botReferencePrice('60470.73876812','0.10'),'60470.7');
 assert.equal(botReferencePrice('60470.75876812','0.10'),'60470.8');
 assert.equal(botReferencePrice('0.0000123456789','0.00000001'),'0.00001235');
 assert.equal(botReferencePrice('60470.73876812',undefined),null);
 const filter = {minPrice:'0.03',maxPrice:'1.03',tickSize:'0.10'};
 assert.equal(orderReferencePrice('0.079999999999999999',filter),'0.03');
 assert.equal(orderReferencePrice('0.08',filter),'0.13');
 assert.equal(orderReferencePrice('0.029',filter),null);
 assert.equal(orderReferencePrice('1.09',filter),null);
 assert.equal(botReferencePrice('60470.73876812','0'),null);
});
