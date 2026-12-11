const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {timeoutBudget}=require('../femm/run.js');
const base={solver:{iabc_layers:7,force_density_export:true,outer_radius_mm:24000,external_air_mesh_mm:31.25},geometry:{conductor_shape:'four_angles'},electrical:{mode:'bonded'}};
test('ordinary and coupled solves keep the original 40 minute cap and 48 minute total',()=>{
 for(const job of [{},{...base,thermal:{}},{...base,solver:{...base.solver,outer_radius_mm:12000}},
   {...base,solver:{...base.solver,force_density_export:false}},{...base,solver:{...base.solver,iabc_layers:5}},
   {...base,solver:{...base.solver,external_air_mesh_mm:62.5}},{...base,geometry:{conductor_shape:'circular'}},
   {...base,electrical:{mode:'isolated'}}]){
  assert.deepEqual(timeoutBudget(job,40),{solverTimeout:40*60000,totalTimeout:48*60000});
  assert.throws(()=>timeoutBudget(job,41),/40 minutes/);
 }
});
test('designated IABC research budget is bounded and opt-in',()=>{
 assert.deepEqual(timeoutBudget(base),{solverTimeout:10*60000,totalTimeout:48*60000});
 assert.deepEqual(timeoutBudget(base,100),{solverTimeout:100*60000,totalTimeout:108*60000});
 for(const v of [0,101,Infinity,NaN])assert.throws(()=>timeoutBudget(base,v),/100 minutes/);
 const root=path.resolve(__dirname,'..');
 for(const [file,job] of [['exterior-refinement.yml',{}],['exterior-iabc-angles-radius-retry.yml',base]]){
  const source=fs.readFileSync(path.join(root,'.github/workflows',file),'utf8');
  const matches=[...source.matchAll(/--solver-timeout-minutes (\d+)/g)];
  assert.equal(matches.length,1);assert.doesNotThrow(()=>timeoutBudget(job,Number(matches[0][1])));
 }
});
