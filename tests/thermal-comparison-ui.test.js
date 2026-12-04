const test=require('node:test'),assert=require('node:assert/strict'),u=require('../thermal_comparison_ui.js');
test('refuse incomplete comparison data',()=>{assert.throws(()=>u.validate({},{}));assert.throws(()=>u.validateExterior({}));assert.equal(Object.keys(u.VARIANTS).length,10);});
