const test=require('node:test'),assert=require('node:assert/strict'),u=require('../thermal_field_ui.js');
test('reject incomplete thermal archive',()=>{assert.throws(()=>u.validate({}));assert.throws(()=>u.record({schema:'ipb-thermal-field-v1'}));});
test('maxima and spans are calculated separately by region',()=>{const r={regions:[{region:'main',max_C:100,span_K:.5},{region:'main',max_C:102,span_K:.2},{region:'shell',max_C:60,span_K:.08}]};assert.deepEqual(u.stats(r),[102,60,.5,.08]);});
