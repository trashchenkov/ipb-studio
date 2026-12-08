const test=require('node:test'),assert=require('node:assert/strict');
const et=require('../electrothermal.js'),base=require('../femm/parameter_cases/small-bonded-5ka.json'),mixed=require('../femm/parameter_cases/small-bonded-mixed-shell.json');
test('material law: backward compatible, independent and strict',()=>{
 const m=mixed.materials;
 assert.deepEqual(et.materialLaw(base.materials,'main'),et.materialLaw(base.materials,'shell'));
 assert.notDeepEqual(et.materialLaw(m,'main'),et.materialLaw(m,'shell'));
 assert.equal(et.conductivityMSm(m,'shell',65),1/(1.724e-8*(1+.00393*45))/1e6);
 for(const bad of [{shell_rho20_ohm_m:2e-8},{shell_alpha_per_K:.004},{shell_rho20_ohm_m:0,shell_alpha_per_K:.004},{shell_density_kg_m3:NaN},{conductor_density_kg_m3:'2700'}]){
  assert.throws(()=>et.validateMaterials({...base.materials,...bad}));
 }
});
test('coupled nominal iteration retains independent immutable material laws',async()=>{
 const j=JSON.parse(JSON.stringify(mixed));j.thermal={mode:'steady_coupled'};
 const result=await et.solve(j,async actual=>({
  schema:'ipb-femm-result-v2',job:actual,result:{mode:actual.electrical.mode,regions:[...'ABC'].flatMap(phase=>['main','shell'].map(region=>({
   phase,region,P_W_per_m:(region==='main'?120:50)*et.resistivityAt(actual.materials,region,actual.materials.phase_temperatures_C[phase][region==='main'?'conductor_C':'shell_C'])/2.826e-8
  })))} }));
 assert(et.validateResult(result).converged);
 for(const key of ['shell_rho20_ohm_m','shell_alpha_per_K','conductor_density_kg_m3','shell_density_kg_m3']){
  assert.equal(result.job.materials[key],j.materials[key]);
 }
 const corrupt=JSON.parse(JSON.stringify(result));corrupt.job.materials.shell_rho20_ohm_m*=2;
 assert.throws(()=>et.validateResult(corrupt),/mismatch/);
});
