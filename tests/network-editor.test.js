const test=require('node:test'),assert=require('node:assert/strict'),ui=require('../network_editor.js');
const s={L:[20,80],R:[[10,20,30],[1,2,3],[40,50,60]],G:[10,null,20],ret:ui.retDefault};
test('resize preserves ends, explicit open links and original input',()=>{
 const original=JSON.stringify(s),a=ui.resize(s,3);
 assert.deepEqual(a.L,[20,80,50]);
 assert.deepEqual(a.R,[[10,20,30],[1,2,3],[0,0,0],[40,50,60]]);
 assert.deepEqual(a.G,[10,null,null,20]);
 assert.deepEqual(ui.resize(a,1).R,[[10,20,30],[40,50,60]]);
 assert.deepEqual(ui.resize(a,1).G,[10,20]);
 assert.equal(JSON.stringify(s),original);
});
test('blank or nonnumeric resistance cannot be interpreted as open G',()=>{
 for(const bad of [{G:[0,NaN,null]},{G:[0,'',null]},{R:[[0,0,0],[0,0,null],[0,0,0]]},{L:[0,50]},{L:[10000,1]}])
  assert.throws(()=>ui.validate({...s,...bad}));
 assert.equal(ui.validate(s),s);
});
