const test=require('node:test'),assert=require('node:assert/strict'),ui=require('../distributed_thermal_ui.js');
const entry={id:'run-42/user',path:'run-42/user/result.json',case:'user',run_id:42,source_commit_sha:'a'.repeat(40),shape:'circular',mode:'bonded',current_rms_A:5000,frequency_hz:50};
test('distributed index uses only trusted relative paths and unique identifiers',()=>{
 const ix={schema:'ipb-distributed-thermal-index-v1',entries:[entry]};
 assert.equal(ui.validateIndex(ix),ix);
 assert.throws(()=>ui.validateIndex({...ix,entries:[entry,entry]}),/адрес/);
 assert.throws(()=>ui.validateIndex({...ix,entries:[{...entry,path:'../evil.json'}]}),/адрес/);
 assert.throws(()=>ui.validateIndex({...ix,entries:[{...entry,current_rms_A:NaN}]}),/параметры/);
});
test('comparison computes separate conductor and shell peaks',()=>{
 const a={history:[{regions:[{region:'main',max_C:60,span_K:1},{region:'shell',max_C:42,span_K:3}],total_loss_W_per_m:500,temperature_residual_K:.01}]};
 const b={history:[{regions:[{region:'main',max_C:80,span_K:2},{region:'shell',max_C:50,span_K:5}],total_loss_W_per_m:700,temperature_residual_K:.02}]};
 assert.deepEqual(ui.comparison(a,b).slice(0,4).map(r=>r.slice(1)),[[500,700],[60,80],[42,50],[3,5]]);
});
