const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const et=require('../electrothermal.js');
const {runCalculation}=require('../femm/run.js');
const example=require('../femm/example_job.json');
const outdoorPreset=require('../femm/agrawal_outdoor_job.json');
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
 for(const name of ['geometry_ui.js','thermal.js','electrothermal.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'..',name),'utf8'),context);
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
 const base=temporary(t),out=path.join(base,'out'),input=path.join(base,'input.json'),requested=job({solar_irradiance_W_m2:300});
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
 const report=fs.readFileSync(path.join(out,'RESULTS.md'),'utf8');
 assert.match(report,/Self-consistent nominal heating/);
 assert.match(report,/Solar irradiance: 300 W\/m2/);
 assert.match(report,/Solar gain is separate from FEMM Joule losses/);
 assert.ok(report.includes(published.result.thermal.history.at(-1).heat_balance_by_phase.A.solar_gain_W_per_m.toFixed(6)));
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

const naturalTargets={A:{conductor_C:118,shell_C:105},B:{conductor_C:126,shell_C:110},C:{conductor_C:134,shell_C:115}};
const environmentKeys=['convection_model','pressure_factor','solar_irradiance_W_m2','solar_absorptivity','solar_area_model'];
const balanceNumbers=['solar_gain_W_per_m','solar_exposed_area_m2_per_m',
 'gap_convection_W_per_m','gap_radiation_W_per_m','outer_convection_W_per_m','outer_radiation_W_per_m',
 'gap_transfer_W_per_m','outer_transfer_W_per_m','h_gap_effective_W_m2K','h_out_effective_W_m2K',
 'conductor_energy_residual_W_per_m','shell_energy_residual_W_per_m'];
const balanceModels=['convection_model','solar_area_model','radiation_model'];
function outdoorJob(settings={}){
 const j=clone(outdoorPreset);
 j.thermal={...j.thermal,temperature_tolerance_C:1e-7,loss_relative_tolerance:1e-10,max_iterations:60,...settings};
 return j;
}
// Independent heat flux oracle: use Agrawal's original inch/foot expression,
// not thermal.solve/heatFlows or the production SI effective-h transformation.
function naturalReference(j,tc,ts){
 const s=j.thermal,g=j.geometry,dc=g.conductor_outer_diameter_mm/1000;
 const ds=g.shell_outer_diameter_mm/1000,di=ds-2*g.shell_wall_mm/1000;
 const ac=Math.PI*dc,as=Math.PI*ds,SB=5.670374419e-8;
 function convection(diameterMm,delta){
  const inches=diameterMm/25.4,areaIn2PerFt=Math.PI*inches*12;
  return .0022*areaIn2PerFt*Math.sqrt(s.pressure_factor)*Math.sign(delta)*Math.abs(delta)**1.25/(inches**.25*.3048);
 }
 const gapConv=convection(g.conductor_outer_diameter_mm,tc-ts);
 const gapRad=ac*SB*((tc+273.15)**4-(ts+273.15)**4)/(1/s.eps_conductor+(dc/di)*(1/s.eps_shell_inner-1));
 const outConv=convection(g.shell_outer_diameter_mm,ts-s.ambient_C);
 const outRad=as*s.eps_shell*SB*((ts+273.15)**4-(s.ambient_C+273.15)**4);
 const area=s.solar_area_model==='projected'?ds:as/2;
 return {gap_convection_W_per_m:gapConv,gap_radiation_W_per_m:gapRad,
  outer_convection_W_per_m:outConv,outer_radiation_W_per_m:outRad,
  gap_transfer_W_per_m:gapConv+gapRad,outer_transfer_W_per_m:outConv+outRad,
  solar_gain_W_per_m:s.solar_absorptivity*s.solar_irradiance_W_m2*area,
  solar_exposed_area_m2_per_m:area,
  h_gap_effective_W_m2K:gapConv/(ac*(tc-ts)),
  h_out_effective_W_m2K:outConv/(as*(ts-s.ambient_C))};
}
function naturalOracle(j){
 const rows=[],input=j.materials.phase_temperatures_C;
 for(const phase of ['A','B','C']){
  const target=naturalTargets[phase],flow=naturalReference(j,target.conductor_C,target.shell_C);
  const pc=flow.gap_transfer_W_per_m,ps=flow.outer_transfer_W_per_m-pc-flow.solar_gain_W_per_m;
  assert.ok(pc>0&&ps>0,'Independently chosen target must have positive electrical losses');
  rows.push({region:'main',phase,P_W_per_m:pc*(1+.002*(input[phase].conductor_C-target.conductor_C))});
  rows.push({region:'shell',phase,P_W_per_m:ps*(1+.003*(input[phase].shell_C-target.shell_C))});
 }
 return result(j,rows);
}

test('outdoor preset validates and environment defaults are opt-in and canonical',()=>{
 const input=clone(outdoorPreset),before=clone(input),normalized=et.validateJob(input);
 assert.deepEqual(input,before);
 assert.equal(normalized.thermal.convection_model,'agrawal_natural');
 assert.equal(normalized.thermal.solar_area_model,'agrawal_half_circumference');
 assert.equal(normalized.thermal.ambient_C,48);
 assert.equal(normalized.thermal.solar_irradiance_W_m2,1100);
 assert.equal(normalized.thermal.solar_absorptivity,.65);
 assert.equal(normalized.thermal.pressure_factor,1);
 assert.equal(normalized.thermal.eps_shell_inner,1);
 const legacy=et.normalizeSettings({mode:'steady_coupled'});
 for(const key of environmentKeys)assert.equal(Object.hasOwn(legacy,key),false);
 const canonical={...legacy,convection_model:'constant_h',pressure_factor:1,
  solar_irradiance_W_m2:0,solar_absorptivity:.65,solar_area_model:'projected'};
 for(const key of environmentKeys){
  assert.deepEqual(et.normalizeSettings({mode:'steady_coupled',[key]:canonical[key]}),canonical);
 }
 const noFixedH=clone(input);delete noFixedH.thermal.h_gap_W_m2K;delete noFixedH.thermal.h_out_W_m2K;
 const natural=et.validateJob(noFixedH);
 assert.equal(natural.thermal.h_gap_W_m2K,5);
 assert.equal(natural.thermal.h_out_W_m2K,10);
});

test('natural-convection solar oracle converges all six temperatures and saves separately balanced heat and electrical power',async()=>{
 for(const solar_area_model of ['projected','agrawal_half_circumference']){
  const requested=outdoorJob({solar_area_model,pressure_factor:.81}),snapshot=clone(requested),calls=[];
  const r=await et.solve(requested,(j,i)=>{calls.push({job:clone(j),i});return naturalOracle(j);});
  const meta=et.validateResult(r);
  assert.deepEqual(requested,snapshot);
  assert.deepEqual(r.requested_job,snapshot);
  assert.deepEqual(r.job,calls.at(-1).job);
  assert.ok(meta.iterations>=2&&meta.iterations<=60);
  assert.equal(meta.iterations,calls.length);
  for(const phase of ['A','B','C'])for(const key of ['conductor_C','shell_C']){
   approx(meta.final_temperatures_C[phase][key],naturalTargets[phase][key],1e-6);
   approx(r.job.materials.phase_temperatures_C[phase][key],naturalTargets[phase][key],1e-6);
  }
  for(const entry of meta.history){
   assert.deepEqual(Object.keys(entry.heat_balance_by_phase).sort(),['A','B','C']);
   const electrical=entry.regions.reduce((sum,row)=>sum+row.P_W_per_m,0);
   assert.equal(entry.total_loss_W_per_m,electrical);
   let solar=0,outside=0;
   for(const phase of ['A','B','C']){
    const b=entry.heat_balance_by_phase[phase],t=entry.output_temperatures_C[phase];
    assert.deepEqual(Object.keys(b).sort(),[...balanceNumbers,...balanceModels].sort());
    const independent=naturalReference(r.job,t.conductor_C,t.shell_C);
    for(const [key,value] of Object.entries(independent))approx(b[key],value,1e-8);
    const pc=entry.regions.find(row=>row.phase===phase&&row.region==='main').P_W_per_m;
    const ps=entry.regions.find(row=>row.phase===phase&&row.region==='shell').P_W_per_m;
    approx(b.gap_transfer_W_per_m,pc,1e-8);
    approx(b.outer_transfer_W_per_m,pc+ps+b.solar_gain_W_per_m,1e-8);
    approx(b.conductor_energy_residual_W_per_m,0,1e-8);
    approx(b.shell_energy_residual_W_per_m,0,1e-8);
    assert.equal(b.convection_model,'agrawal_natural');
    assert.equal(b.solar_area_model,solar_area_model);
    assert.equal(b.radiation_model,'gray_coaxial');
    solar+=b.solar_gain_W_per_m;outside+=b.outer_transfer_W_per_m;
   }
   assert.ok(solar>0);
   assert.ok(outside>electrical);
   approx(outside,electrical+solar,1e-8);
  }
  assert.ok(meta.max_energy_residual_W_per_m<1e-8);
 }
});

test('extended replay rejects altered or incomplete heat balances and environment settings',async()=>{
 const valid=await et.solve(outdoorJob(),naturalOracle);
 const changes=[
  ['missing heat balances',r=>delete r.result.thermal.history[0].heat_balance_by_phase],
  ['missing phase',r=>delete r.result.thermal.history[0].heat_balance_by_phase.B],
  ['unknown phase',r=>r.result.thermal.history[0].heat_balance_by_phase.D=clone(r.result.thermal.history[0].heat_balance_by_phase.A)],
  ['unknown flow',r=>r.result.thermal.history[0].heat_balance_by_phase.A.extra_heat_W_per_m=1],
  ['last history row',r=>delete r.result.thermal.history.at(-1).heat_balance_by_phase],
  ['solar mixed into electrical loss',r=>r.result.thermal.history[0].total_loss_W_per_m+=r.result.thermal.history[0].heat_balance_by_phase.A.solar_gain_W_per_m],
  ['changed solar setting',r=>r.result.thermal.settings.solar_irradiance_W_m2+=1],
  ['changed area in all jobs',r=>{
   r.requested_job.thermal.solar_area_model='projected';r.job.thermal.solar_area_model='projected';
   r.result.thermal.settings.solar_area_model='projected';
  }],
  ['changed pressure in all jobs',r=>{
   r.requested_job.thermal.pressure_factor=.25;r.job.thermal.pressure_factor=.25;
   r.result.thermal.settings.pressure_factor=.25;
  }]
 ];
 for(const key of balanceNumbers){
  changes.push(['changed '+key,r=>r.result.thermal.history[0].heat_balance_by_phase.A[key]+=1]);
  changes.push(['missing '+key,r=>delete r.result.thermal.history[0].heat_balance_by_phase.A[key]]);
 }
 for(const key of balanceModels){
  changes.push(['changed '+key,r=>r.result.thermal.history[0].heat_balance_by_phase.C[key]='substituted']);
  changes.push(['missing '+key,r=>delete r.result.thermal.history[0].heat_balance_by_phase.C[key]]);
 }
 for(const key of environmentKeys)changes.push(['missing setting '+key,r=>delete r.result.thermal.settings[key]]);
 for(const [label,mutate] of changes){
  const r=clone(valid);mutate(r);
  assert.throws(()=>et.validateResult(r),label);
 }
});

test('invalid environment enums and numeric values are rejected before an electromagnetic callback',async()=>{
 const invalid={
  convection_model:['natural','',null,1,false,undefined],
  solar_area_model:['half_circumference','',null,1,true,undefined],
  pressure_factor:[0,-1,NaN,Infinity,null,'1',true,undefined],
  solar_irradiance_W_m2:[-1,NaN,Infinity,null,'1100',false,undefined],
  solar_absorptivity:[-.1,1.1,NaN,Infinity,null,'.65',true,undefined]
 };
 for(const [key,values] of Object.entries(invalid))for(const value of values){
  const j=outdoorJob();j.thermal[key]=value;let calls=0;
  await assert.rejects(et.solve(j,current=>{calls++;return naturalOracle(current);}),key+'='+String(value));
  assert.equal(calls,0);
 }
});

test('published legacy run replays without changing settings or history shape and rejects unvalidated heat metadata',async()=>{
 const saved=JSON.parse(fs.readFileSync(path.join(__dirname,'..','results','run-46893678134.json'),'utf8'));
 const snapshot=JSON.stringify(saved),meta=et.validateResult(saved);
 assert.equal(meta.iterations,8);
 assert.equal(JSON.stringify(saved),snapshot,'Validation must not migrate or mutate the published result');
 const settingKeys=['mode','ambient_C','h_gap_W_m2K','h_out_W_m2K','eps_conductor','eps_shell_inner',
  'eps_shell','temperature_tolerance_C','loss_relative_tolerance','relaxation','max_iterations','loss_reference_floor_W_per_m'].sort();
 const historyKeys=['iteration','input_temperatures_C','output_temperatures_C','regions','total_loss_W_per_m',
  'max_temperature_residual_C','max_loss_relative_change','max_energy_residual_W_per_m'].sort();
 const fresh=await et.solve(job(),oracle);
 for(const legacy of [meta,fresh.result.thermal]){
  assert.deepEqual(Object.keys(legacy.settings).sort(),settingKeys);
  for(const row of legacy.history)assert.deepEqual(Object.keys(row).sort(),historyKeys);
 }
 assert.deepEqual(fresh.result.thermal.settings,meta.settings);
 const injected=clone(saved);
 injected.result.thermal.history.at(-1).heat_balance_by_phase={A:{solar_gain_W_per_m:123456789}};
 assert.throws(()=>et.validateResult(injected),/heat/i);
});
