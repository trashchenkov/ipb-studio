const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const et=require('../electrothermal.js');
const {runCalculation}=require('../femm/run.js');
const example=require('../femm/example_job.json');
const clone=x=>JSON.parse(JSON.stringify(x));
function job(settings={}){return {...clone(example),thermal:{mode:'steady_coupled',...settings}};}
function result(j,regions){return {schema:'ipb-femm-result-v2',job:clone(j),result:{mode:j.electrical.mode,regions},field:{}};}
function constantLosses(pc=500,ps=470){
 return ['A','B','C'].flatMap(phase=>[{region:'main',phase,P_W_per_m:pc},{region:'shell',phase,P_W_per_m:ps}]);
}
function approx(a,b,tolerance=1e-5){assert.ok(Math.abs(a-b)<=tolerance,`${a} differs from ${b}`);}

// Synthetic electromagnetic oracle with a known fixed point. Its temperature
// coefficient is prescribed; it is not a replacement/validation of FEMM. Heat
// fluxes at six independently selected target temperatures are calculated here
// from the stated convection/radiation equations, without invoking thermal.js.
const targets={A:{conductor_C:65,shell_C:42},B:{conductor_C:75,shell_C:46},C:{conductor_C:85,shell_C:50}};
function oracle(j){
 const s=et.normalizeSettings(j.thermal),g=j.geometry,t=et.temperaturesFromJob(j);
 const dc=g.conductor_outer_diameter_mm/1000,ds=g.shell_outer_diameter_mm/1000;
 const di=ds-2*g.shell_wall_mm/1000,SB=5.670374419e-8;
 const rows=[];
 for(const phase of ['A','B','C']){
  const tc=targets[phase].conductor_C,ts=targets[phase].shell_C;
  const gap=Math.PI*dc*(s.h_gap_W_m2K*(tc-ts)+SB*((tc+273.15)**4-(ts+273.15)**4)/(1/s.eps_conductor+(dc/di)*(1/s.eps_shell_inner-1)));
  const outside=Math.PI*ds*(s.h_out_W_m2K*(ts-s.ambient_C)+s.eps_shell*SB*((ts+273.15)**4-(s.ambient_C+273.15)**4));
  assert.ok(outside>gap,'Oracle target must have positive shell losses');
  rows.push({region:'main',phase,P_W_per_m:gap*(1+.003*(t[phase].conductor_C-tc))});
  rows.push({region:'shell',phase,P_W_per_m:(outside-gap)*(1+.003*(t[phase].shell_C-ts))});
 }
 return result(j,rows);
}

test('six temperature-dependent loss regions converge to an independently specified steady solution',async()=>{
 const original=job({temperature_tolerance_C:1e-6,loss_relative_tolerance:1e-8,max_iterations:60});
 const snapshot=clone(original),calls=[];
 const r=await et.solve(original,(j,i)=>{calls.push({job:clone(j),i});return oracle(j);});
 assert.deepEqual(original,snapshot,'The requested job must not be mutated');
 assert.deepEqual(r.requested_job,snapshot);
 assert.ok(calls.length>=2&&calls.length<=60);
 assert.equal(r.result.thermal.iterations,calls.length);
 const meta=et.validateResult(r);
 for(const phase of ['A','B','C'])for(const key of ['conductor_C','shell_C']){
  approx(meta.final_temperatures_C[phase][key],targets[phase][key]);
  approx(r.job.materials.phase_temperatures_C[phase][key],targets[phase][key]);
 }
 assert.deepEqual(r.job,calls.at(-1).job,'Losses must remain associated with the actual last EM job');
 assert.deepEqual(r.job.materials.phase_temperatures_C,meta.history.at(-1).input_temperatures_C);
 assert.equal(meta.settings.loss_reference_floor_W_per_m,1);
 assert.equal(meta.history[0].max_loss_relative_change,null);
 assert.ok(meta.max_energy_residual_W_per_m<1e-6);
});

test('a converged temperature residual alone does not bypass regional loss stability',async()=>{
 const r=await et.solve(job({temperature_tolerance_C:100,loss_relative_tolerance:.01}), (j,iteration)=>{
  const rows=constantLosses(100,100);
  if(iteration>=2){rows[0].P_W_per_m=200;rows[1].P_W_per_m=0;}
  return result(j,rows);
 });
 const h=r.result.thermal.history;
 assert.equal(h.length,3);
 assert.equal(h[0].total_loss_W_per_m,h[1].total_loss_W_per_m,'Total loss alone would miss the regional redistribution');
 assert.equal(h[1].max_loss_relative_change,1);
 assert.equal(h[2].max_loss_relative_change,0);
});

test('zero and near-zero losses use the fixed 1 W/m reference and still require two solves',async()=>{
 for(const small of [false,true]){
  const j=job();j.materials.conductor_C=25;j.materials.shell_C=25;
  const r=await et.solve(j,(current,iteration)=>{
   const regions=constantLosses(0,0);if(small)regions[0].P_W_per_m=iteration*.0001;
   return result(current,regions);
  });
  assert.equal(r.result.thermal.iterations,2);
  approx(r.result.thermal.max_loss_relative_change,small?.0001:0,1e-12);
  assert.ok(Number.isFinite(r.result.thermal.max_loss_relative_change));
 }
});

test('scalar fallback and explicit per-phase initial temperatures are preserved without averaging',()=>{
 const j=job();
 assert.deepEqual(et.temperaturesFromJob(j).A,{conductor_C:105,shell_C:95});
 j.materials.phase_temperatures_C=clone(targets);
 const normalized=et.validateJob(j);
 assert.deepEqual(normalized.materials.phase_temperatures_C,targets);
 assert.notEqual(normalized.materials.phase_temperatures_C.A.conductor_C,normalized.materials.phase_temperatures_C.C.conductor_C);
 delete j.materials.phase_temperatures_C.B;
 assert.throws(()=>et.validateJob(j),/phase B/);
});

test('invalid settings, geometry, material data and fault jobs fail before invoking FEMM',async()=>{
 const invalid=[
  j=>j.thermal.h_gap_W_m2K=0,j=>j.thermal.h_out_W_m2K=NaN,
  j=>j.thermal.eps_shell_inner=0,j=>j.thermal.eps_shell='0.65',
  j=>j.thermal.ambient_C=200,j=>j.thermal.relaxation=0,
  j=>j.thermal.temperature_tolerance_C=-1,j=>j.thermal.max_iterations=1.5,
  j=>j.thermal.loss_reference_floor_W_per_m=.001,j=>j.thermal.typo=5,
  j=>j.materials.conductor_C=201,j=>j.materials.alpha_per_K=-.01,
  j=>{j.materials.phase_temperatures_C=clone(targets);j.materials.shell_C=Infinity;},
  j=>j.geometry.conductor_wall_mm=-1,j=>j.solver.mesh_mm=NaN,
  j=>j.solver.outer_radius_mm=2000,j=>j.fault_case={type:'harmonic_section'},
  j=>j.electrical.fault_phasors_rms_A=[{re:1,im:0},{re:-1,im:0},{re:0,im:0}]
 ];
 for(const mutate of invalid){
  const j=job();mutate(j);let called=false;
  await assert.rejects(et.solve(j,()=>{called=true;return oracle(j);}));assert.equal(called,false);
 }
});

test('unrelaxed temperatures above 200 C fail even when damping would keep the next input low',async()=>{
 const j=job({relaxation:.001});j.materials.conductor_C=25;j.materials.shell_C=25;
 await assert.rejects(et.solve(j,current=>result(current,constantLosses(5000,3000))),error=>{
  assert.match(error.message,/outside.*200/);
  assert.equal(error.electrothermal.converged,false);
  assert.equal(error.electrothermal.history.length,1);
  assert.ok(error.electrothermal.history[0].output_temperatures_C.A.conductor_C>200);
  return true;
 });
});

test('nonconvergence and solver failure retain diagnostic history instead of returning a result',async()=>{
 await assert.rejects(et.solve(job({max_iterations:1}),oracle),error=>{
  assert.equal(error.code,'ELECTROTHERMAL_NOT_CONVERGED');
  assert.equal(error.electrothermal.status,'not_converged');
  assert.equal(error.electrothermal.history.length,1);return true;
 });
 await assert.rejects(et.solve(job(),(j,i)=>{if(i===2)throw Error('synthetic FEMM failure');return oracle(j);}),error=>{
  assert.equal(error.electrothermal.failed_iteration,2);
  assert.equal(error.electrothermal.history.length,1);
  assert.equal(error.electrothermal.converged,false);return true;
 });
});

test('an EM callback cannot associate new losses with a different temperature job',async()=>{
 await assert.rejects(et.solve(job(),j=>{
  const r=oracle(j);r.job.materials.phase_temperatures_C.A.conductor_C+=1;return r;
 }),/actually solved/);
});

test('saved-result validation rejects substituted temperatures, altered loss histories and incomplete metadata',async()=>{
 const valid=await et.solve(job(),oracle);
 const changes=[
  r=>r.job.materials.phase_temperatures_C=clone(r.result.thermal.final_temperatures_C),
  r=>r.result.regions[0].P_W_per_m+=1,
  r=>r.result.thermal.history[0].output_temperatures_C.A.shell_C+=1,
  r=>r.result.thermal.history[1].input_temperatures_C.A.conductor_C+=1,
  r=>r.result.thermal.status='failed',r=>delete r.result.thermal.settings.loss_reference_floor_W_per_m,
  r=>delete r.result.thermal,r=>r.requested_job.geometry.phase_pitch_mm+=10,
  r=>r.result.thermal.max_temperature_residual_C=0
 ];
 for(const mutate of changes){const r=clone(valid);mutate(r);assert.throws(()=>et.validateResult(r));}
 const malformed=result(job(),constantLosses());malformed.job.thermal={mode:'invalid'};
 assert.throws(()=>et.validateResult(malformed));
 assert.equal(et.validateResult(result(clone(example),constantLosses())),null);
});

test('browser UMD exports the same validator without Node dependencies',async()=>{
 const r=await et.solve(job(),oracle),context=vm.createContext({});
 for(const name of ['thermal.js','electrothermal.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'..',name),'utf8'),context);
 const meta=context.IPBElectrothermal.validateResult(r);
 assert.equal(meta.iterations,r.result.thermal.iterations);
});

test('validation tolerates arithmetic replay roundoff while preserving exact association with recorded FEMM inputs',async()=>{
 const r=await et.solve(job(),oracle);
 r.job.materials.phase_temperatures_C.A.conductor_C+=1e-12;
 r.result.thermal.history.at(-1).input_temperatures_C.A.conductor_C=r.job.materials.phase_temperatures_C.A.conductor_C;
 assert.doesNotThrow(()=>et.validateResult(r));
 r.result.thermal.history.at(-1).input_temperatures_C.A.conductor_C+=1e-12;
 assert.throws(()=>et.validateResult(r),/actual FEMM job and saved last input/);
});

function temporary(t){
 const base=fs.mkdtempSync(path.join(os.tmpdir(),'ipb-electrothermal-'));
 t.after(()=>fs.rmSync(base,{recursive:true,force:true}));return base;
}
test('failed coupled run never publishes a root result and preserves per-iteration input and history',async t=>{
 const base=temporary(t),out=path.join(base,'out'),input=path.join(base,'input.json');
 fs.mkdirSync(out);fs.writeFileSync(input,JSON.stringify(job({max_iterations:1})));
 fs.writeFileSync(path.join(out,'ipb_result.json'),'stale success');
 await assert.rejects(runCalculation({job:input,outdir:out},{solveElectromagnetic:oracle,log:()=>{}}),/did not converge/);
 assert.equal(fs.existsSync(path.join(out,'ipb_result.json')),false);
 assert.equal(fs.existsSync(path.join(out,'RESULTS.md')),false);
 assert.ok(fs.existsSync(path.join(out,'iterations','001','job.json')));
 const diagnostic=JSON.parse(fs.readFileSync(path.join(out,'electrothermal.json')));
 assert.equal(diagnostic.status,'not_converged');assert.equal(diagnostic.history.length,1);
});

test('successful runner publishes exactly the final solve artifacts with replayable thermal metadata',async t=>{
 const base=temporary(t),out=path.join(base,'out'),input=path.join(base,'input.json'),requested=job();
 fs.writeFileSync(input,JSON.stringify(requested));let lastDirectory,lastResult;
 const saved=await runCalculation({job:input,outdir:out},{log:()=>{},solveElectromagnetic:(j,i,directory)=>{
  assert.equal(fs.existsSync(path.join(out,'ipb_result.json')),false,'Root result must remain absent during iteration');
  lastDirectory=directory;lastResult=oracle(j);
  const mode=j.electrical.mode;
  // Synthetic files exercise artifact association; no FEMM execution is
  // claimed by this unit test, whose EM response is the analytic oracle.
  for(const name of ['case_'+mode+'.lua','case_'+mode+'.fem',
   ...['results','circuits','forces','field'].map(x=>x+'_'+mode+'.csv')])
   fs.writeFileSync(path.join(directory,name),'iteration '+i+' '+JSON.stringify(j.materials.phase_temperatures_C));
  fs.writeFileSync(path.join(directory,'RESULTS.md'),'Synthetic EM solve '+i+'\n');
  fs.writeFileSync(path.join(directory,'ipb_result.json'),JSON.stringify(lastResult));
  return lastResult;
 }});
 const published=JSON.parse(fs.readFileSync(path.join(out,'ipb_result.json')));
 assert.deepEqual(published,saved);assert.deepEqual(published.job,lastResult.job);
 assert.deepEqual(published.requested_job,requested);et.validateResult(published);
 assert.equal(fs.readFileSync(path.join(out,'case_bonded.fem'),'utf8'),fs.readFileSync(path.join(lastDirectory,'case_bonded.fem'),'utf8'));
 assert.deepEqual(JSON.parse(fs.readFileSync(path.join(out,'job.json'))),published.job);
 assert.deepEqual(JSON.parse(fs.readFileSync(path.join(out,'electrothermal.json'))),published.result.thermal);
 assert.match(fs.readFileSync(path.join(out,'RESULTS.md'),'utf8'),/Self-consistent nominal heating/);
});

test('refusing an existing iteration directory preserves the earlier result and summary byte for byte',async t=>{
 const base=temporary(t),out=path.join(base,'out'),input=path.join(base,'input.json');
 fs.mkdirSync(path.join(out,'iterations','001'),{recursive:true});fs.writeFileSync(input,JSON.stringify(job()));
 const saved={'ipb_result.json':'prior published result','electrothermal.json':'prior summary','RESULTS.md':'prior report'};
 for(const [name,content] of Object.entries(saved))fs.writeFileSync(path.join(out,name),content);
 await assert.rejects(runCalculation({job:input,outdir:out},{solveElectromagnetic:oracle}),/fresh output directory/);
 for(const [name,content] of Object.entries(saved))assert.equal(fs.readFileSync(path.join(out,name),'utf8'),content);
});

test('ordinary rerun removes stale raw solver files before invoking the solver',async t=>{
 const base=temporary(t),out=path.join(base,'out'),input=path.join(base,'input.json');
 fs.mkdirSync(out);fs.writeFileSync(input,JSON.stringify(example));
 for(const name of ['results_bonded.csv','field_bonded.csv','case_bonded.fem','results_isolated.csv'])fs.writeFileSync(path.join(out,name),'stale');
 await assert.rejects(runCalculation({job:input,outdir:out},{solveElectromagnetic:()=>{
  assert.equal(fs.existsSync(path.join(out,'results_bonded.csv')),false);
  assert.equal(fs.existsSync(path.join(out,'field_bonded.csv')),false);
  assert.equal(fs.existsSync(path.join(out,'case_bonded.fem')),false);
  assert.equal(fs.existsSync(path.join(out,'results_isolated.csv')),false);
  throw Error('synthetic solver produced no output');
 }}),/produced no output/);
 assert.equal(fs.existsSync(path.join(out,'ipb_result.json')),false);
});
