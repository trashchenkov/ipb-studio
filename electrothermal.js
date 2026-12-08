/* Nominal steady electrothermal iteration. FEMM is injected; thermal.js is
 * the single implementation of the two-node heat balance in Node/browser. */
(function(root,factory){
 const node=typeof module==='object'&&module.exports;
 const api=factory(node?require('./thermal.js'):root.IPBThermal,node?require('./geometry_ui.js'):root.IPBGeometry);
 if(typeof module==='object'&&module.exports)module.exports=api;
 if(root)root.IPBElectrothermal=api;
})(typeof globalThis==='object'?globalThis:this,function(thermal,geometry){
'use strict';
const PHASES=['A','B','C'];
const TEMPERATURE_KEYS=['conductor_C','shell_C'];
const MAX_TEMPERATURE_C=200;
const LOSS_REFERENCE_FLOOR_W_PER_M=1;
const DEFAULT_SETTINGS=Object.freeze({mode:'steady_coupled',ambient_C:25,
 h_gap_W_m2K:5,h_out_W_m2K:10,eps_conductor:.3,eps_shell_inner:.3,eps_shell:.65,
 temperature_tolerance_C:.1,loss_relative_tolerance:.001,relaxation:.7,max_iterations:20,
 loss_reference_floor_W_per_m:LOSS_REFERENCE_FLOOR_W_PER_M});
// Keep the original setting shape for replay of already published v1 results.
// Opting into any environment setting makes the whole extension explicit.
const ENVIRONMENT_DEFAULTS=Object.freeze({convection_model:'constant_h',pressure_factor:1,
 solar_irradiance_W_m2:0,solar_absorptivity:.65,solar_area_model:'projected'});
const HEAT_FLOW_NUMBERS=['solar_gain_W_per_m','solar_exposed_area_m2_per_m',
 'gap_convection_W_per_m','gap_radiation_W_per_m','outer_convection_W_per_m','outer_radiation_W_per_m',
 'gap_transfer_W_per_m','outer_transfer_W_per_m','h_gap_effective_W_m2K','h_out_effective_W_m2K',
 'conductor_energy_residual_W_per_m','shell_energy_residual_W_per_m'];
const HEAT_FLOW_MODELS=['convection_model','solar_area_model','radiation_model'];
const copy=x=>JSON.parse(JSON.stringify(x));
const own=(x,k)=>Object.prototype.hasOwnProperty.call(x,k);
function invariant(ok,message){if(!ok)throw Error(message);}
function object(x){return x!==null&&typeof x==='object'&&!Array.isArray(x);}
function stable(x){
 if(Array.isArray(x))return '['+x.map(stable).join(',')+']';
 if(object(x))return '{'+Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+stable(x[k])).join(',')+'}';
 return JSON.stringify(x);
}
function equal(a,b,label){invariant(stable(a)===stable(b),'Electrothermal mismatch: '+label);}
function finite(x,label){invariant(Number.isFinite(x),'Expected finite number: '+label);}
function close(a,b,label){
 finite(a,label);finite(b,label);
 invariant(Math.abs(a-b)<=1e-9*Math.max(1,Math.abs(a),Math.abs(b)),'Electrothermal mismatch: '+label);
}
function normalizeSettings(input={}){
 invariant(object(input),'thermal must be an object');
 for(const key of Object.keys(input))invariant(own(DEFAULT_SETTINGS,key)||own(ENVIRONMENT_DEFAULTS,key),'Unknown thermal setting: '+key);
 const extended=Object.keys(ENVIRONMENT_DEFAULTS).some(k=>own(input,k));
 const s={...DEFAULT_SETTINGS,...(extended?ENVIRONMENT_DEFAULTS:{}),...input};
 invariant(s.mode==='steady_coupled','Unsupported thermal mode');
 for(const k of Object.keys(s))if(!['mode','convection_model','solar_area_model'].includes(k))finite(s[k],'thermal.'+k);
 invariant(s.ambient_C>-273.15&&s.ambient_C<MAX_TEMPERATURE_C,'Ambient temperature must be above absolute zero and below 200 C');
 for(const k of ['h_gap_W_m2K','h_out_W_m2K'])invariant(s[k]>0,k+' must be positive');
 for(const k of ['eps_conductor','eps_shell_inner','eps_shell'])invariant(s[k]>0&&s[k]<=1,k+' must be in (0,1]');
 invariant(s.temperature_tolerance_C>0,'temperature_tolerance_C must be positive');
 invariant(s.loss_relative_tolerance>0&&s.loss_relative_tolerance<1,'loss_relative_tolerance must be in (0,1)');
 invariant(s.relaxation>0&&s.relaxation<=1,'relaxation must be in (0,1]');
 invariant(Number.isInteger(s.max_iterations)&&s.max_iterations>=1&&s.max_iterations<=100,'max_iterations must be an integer in [1,100]');
 invariant(s.loss_reference_floor_W_per_m===LOSS_REFERENCE_FLOOR_W_PER_M,'loss_reference_floor_W_per_m is fixed at 1 W/m');
 if(extended){
  invariant(['constant_h','agrawal_natural'].includes(s.convection_model),'Unknown convection_model');
  invariant(['projected','agrawal_half_circumference'].includes(s.solar_area_model),'Unknown solar_area_model');
  invariant(s.pressure_factor>0,'pressure_factor must be positive');
  invariant(s.solar_irradiance_W_m2>=0,'solar_irradiance_W_m2 must be nonnegative');
  invariant(s.solar_absorptivity>=0&&s.solar_absorptivity<=1,'solar_absorptivity must be in [0,1]');
 }
 return s;
}
function checkedTemperatures(value){
 invariant(object(value),'Expected temperatures for phases A, B and C');
 const out={};
 for(const ph of PHASES){
  invariant(object(value[ph]),'Missing temperatures for phase '+ph);out[ph]={};
  for(const key of TEMPERATURE_KEYS){
   const v=value[ph][key];finite(v,ph+'.'+key);
   invariant(v>-273.15&&v<=MAX_TEMPERATURE_C,'Coupled temperature outside (-273.15,200] C: '+ph+'.'+key+'='+v);
   out[ph][key]=v;
  }
 }
 return out;
}
function temperaturesFromJob(job){
 invariant(object(job)&&object(job.materials),'Missing materials');
 const m=job.materials;
 const values=m.phase_temperatures_C===undefined?
  Object.fromEntries(PHASES.map(ph=>[ph,{conductor_C:m.conductor_C,shell_C:m.shell_C}])):m.phase_temperatures_C;
 return checkedTemperatures(values);
}
// Same material contract as femm/material_properties.py. Retain the old JSON
// when the enclosure shares the conductor law; never silently accept half a pair.
const SHELL_KEYS=['shell_rho20_ohm_m','shell_alpha_per_K'];
const DENSITY_KEYS=['conductor_density_kg_m3','shell_density_kg_m3'];
function materialLaw(m,kind){
 invariant(object(m)&&['main','shell'].includes(kind),'Unknown metal region or missing materials');
 const a=own(m,SHELL_KEYS[0]),b=own(m,SHELL_KEYS[1]);
 invariant(a===b,'Specify both shell_rho20_ohm_m and shell_alpha_per_K or neither');
 const [rk,ak]=kind==='shell'&&a?SHELL_KEYS:['rho20_ohm_m','alpha_per_K'];
 const rho=m[rk],alpha=m[ak];finite(rho,rk);finite(alpha,ak);
 invariant(rho>0&&alpha>=0,'Invalid electrical resistivity parameters: '+kind);
 return {rho,alpha};
}
function resistivityAt(m,kind,temp){
 const {rho,alpha}=materialLaw(m,kind);finite(temp,'metal temperature');
 const value=rho*(1+alpha*(temp-20));
 invariant(temp>-273.15&&Number.isFinite(value)&&value>0&&Number.isFinite(1/value/1e6)&&1/value/1e6>0,
   'Non-positive or invalid resistivity: '+kind);
 return value;
}
function validateMaterials(m){
 for(const [kind,key] of [['main','conductor_C'],['shell','shell_C']])resistivityAt(m,kind,m[key]);
 for(const key of DENSITY_KEYS)if(own(m,key)){finite(m[key],key);invariant(m[key]>0,'Density must be positive: '+key);}
 if(own(m,'phase_temperatures_C')){
  const t=m.phase_temperatures_C;
  invariant(object(t)&&Object.keys(t).length===3&&PHASES.every(ph=>own(t,ph)),'Invalid phase_temperatures_C');
  for(const ph of PHASES){
   invariant(object(t[ph])&&Object.keys(t[ph]).length===2&&TEMPERATURE_KEYS.every(k=>own(t[ph],k)),'Invalid phase temperatures: '+ph);
   for(const [kind,key] of [['main','conductor_C'],['shell','shell_C']])resistivityAt(m,kind,t[ph][key]);
  }
 }
 return m;
}
function conductivityMSm(m,kind,temperature){return 1/resistivityAt(m,kind,temperature)/1e6;}
function materialsFromControls(doc,base={}){
 const get=id=>doc.getElementById(id);
 const number=id=>get(id).value.trim()===''?NaN:Number(get(id).value);
 const m={...copy(base),rho20_ohm_m:number('rho'),alpha_per_K:number('alphaT'),conductor_C:number('tCond'),shell_C:number('tShell')};
 for(const k of [...SHELL_KEYS,...DENSITY_KEYS])delete m[k];
 if(get('shellMaterialMode').value==='separate'){
  m.shell_rho20_ohm_m=number('shellRho');m.shell_alpha_per_K=number('shellAlpha');
 }
 for(const [key,id] of [[DENSITY_KEYS[0],'conductorDensity'],[DENSITY_KEYS[1],'shellDensity']]){
  if(get(id).value.trim()!=='')m[key]=number(id);
 }
 return m;
}
function heatInput(job,settings){
 const g=job.geometry;
 return {...settings,conductor_d_mm:g.conductor_outer_diameter_mm,
  shell_d_mm:g.shell_outer_diameter_mm,shell_wall_mm:g.shell_wall_mm};
}
function validateJob(job){
 invariant(thermal&&typeof thermal.solve==='function','thermal.js must be loaded before electrothermal.js');
 invariant(object(job)&&job.schema==='ipb-femm-job-v1','Expected ipb-femm-job-v1');
 invariant(object(job.thermal)&&job.thermal.mode==='steady_coupled','Expected thermal.mode=steady_coupled');
 invariant(object(job.electrical)&&object(job.geometry)&&object(job.materials)&&object(job.solver),'Incomplete FEMM job');
 invariant(!own(job,'fault_case')&&!own(job.electrical,'fault_phasors_rms_A'),'Steady coupled heating is only available for nominal operation, not fault cases');
 invariant(['bonded','isolated'].includes(job.electrical.mode),'Unknown shell connection mode');
 for(const key of ['frequency_hz','phase_current_rms_A']){
  finite(job.electrical[key],key);invariant(job.electrical[key]>0,key+' must be positive');
 }
 const settings=normalizeSettings(job.thermal),temps=temperaturesFromJob(job);
 const m=job.materials,g=job.geometry;
 invariant((g.conductor_shape===undefined||g.conductor_shape==='circular')&&!own(g,'phase_centers_mm'),'Custom geometry requires an electromagnetic-only job');
 validateMaterials(m);
 for(const key of TEMPERATURE_KEYS){
  invariant(m[key]>-273.15&&m[key]<=MAX_TEMPERATURE_C,'Scalar material temperature outside (-273.15,200] C: '+key);
 }
 finite(g.conductor_wall_mm,'conductor_wall_mm');finite(g.phase_pitch_mm,'phase_pitch_mm');
 invariant(g.conductor_wall_mm>0&&2*g.conductor_wall_mm<g.conductor_outer_diameter_mm,'Invalid conductor wall');
 invariant(g.phase_pitch_mm>g.shell_outer_diameter_mm,'Overlapping shells');
 finite(job.solver.mesh_mm,'mesh_mm');finite(job.solver.outer_radius_mm,'outer_radius_mm');
 invariant(job.solver.mesh_mm>0&&job.solver.mesh_mm<=10,'mesh_mm must be in (0,10]');
 invariant(geometry&&typeof geometry.requiredOuterRadius==='function','geometry_ui.js must be loaded before electrothermal.js');
 invariant(job.solver.outer_radius_mm>geometry.requiredOuterRadius(g),'Outer boundary is too close to geometry or field grid');
 // Validate the exact geometry/thermal domain through the shared heat solver.
 thermal.solve({...heatInput(job,settings),P_conductor_W_per_m:0,P_shell_W_per_m:0});
 const out=copy(job);out.thermal=settings;out.materials.phase_temperatures_C=temps;
 return out;
}
function lossesFrom(regions){
 invariant(Array.isArray(regions)&&regions.length===6,'Expected losses in all six regions');
 const rows=[];
 for(const ph of PHASES)for(const region of ['main','shell']){
  const matches=regions.filter(r=>object(r)&&r.phase===ph&&r.region===region);
  invariant(matches.length===1,'Missing or duplicate loss region: '+ph+'/'+region);
  const power=matches[0].P_W_per_m;finite(power,ph+'/'+region+' losses');
  invariant(power>=0,'Negative losses: '+ph+'/'+region);
  rows.push({region,phase:ph,P_W_per_m:power});
 }
 return rows;
}
function evaluate(job,settings,input,regions,previous,iteration){
 const rows=lossesFrom(regions),output={},heatBalance={};let maxEnergy=0,maxTemperature=0,totalHeatInput=0;
 for(const ph of PHASES){
  const pc=rows.find(r=>r.phase===ph&&r.region==='main').P_W_per_m;
  const ps=rows.find(r=>r.phase===ph&&r.region==='shell').P_W_per_m;
  const t=thermal.solve({...heatInput(job,settings),P_conductor_W_per_m:pc,P_shell_W_per_m:ps});
  for(const key of ['T_conductor_C','T_shell_C','conductor_energy_residual_W_per_m','shell_energy_residual_W_per_m'])finite(t[key],'thermal.'+key);
  output[ph]={conductor_C:t.T_conductor_C,shell_C:t.T_shell_C};
  if(own(settings,'convection_model')){
   heatBalance[ph]={};
   for(const key of HEAT_FLOW_NUMBERS){finite(t[key],'thermal.'+key);heatBalance[ph][key]=t[key];}
   for(const key of HEAT_FLOW_MODELS)heatBalance[ph][key]=t[key];
  }
  totalHeatInput+=pc+ps+(t.solar_gain_W_per_m||0);
  maxEnergy=Math.max(maxEnergy,Math.abs(t.conductor_energy_residual_W_per_m),Math.abs(t.shell_energy_residual_W_per_m));
  for(const key of TEMPERATURE_KEYS)maxTemperature=Math.max(maxTemperature,Math.abs(output[ph][key]-input[ph][key]));
 }
 let maxLoss=null;
 if(previous){
  const old=lossesFrom(previous.regions);maxLoss=0;
  for(let i=0;i<rows.length;i++)maxLoss=Math.max(maxLoss,
   Math.abs(rows[i].P_W_per_m-old[i].P_W_per_m)/Math.max(rows[i].P_W_per_m,old[i].P_W_per_m,LOSS_REFERENCE_FLOOR_W_PER_M));
 }
 const total=rows.reduce((v,r)=>v+r.P_W_per_m,0);finite(total,'total loss');
 invariant(maxEnergy<=Math.max(1e-6,totalHeatInput*1e-8),'Heat balance numerical residual is too large');
 const entry={iteration,input_temperatures_C:copy(input),output_temperatures_C:output,regions:rows,
  total_loss_W_per_m:total,max_temperature_residual_C:maxTemperature,
  max_loss_relative_change:maxLoss,max_energy_residual_W_per_m:maxEnergy};
 if(own(settings,'convection_model'))entry.heat_balance_by_phase=heatBalance;
 return entry;
}
function nextTemperatures(entry,relaxation){
 const out={};
 for(const ph of PHASES){out[ph]={};for(const key of TEMPERATURE_KEYS)
  out[ph][key]=entry.input_temperatures_C[ph][key]+relaxation*(entry.output_temperatures_C[ph][key]-entry.input_temperatures_C[ph][key]);
 }
 return out;
}
function converged(entry,settings){
 return entry.iteration>=2&&entry.max_loss_relative_change!==null&&
  entry.max_temperature_residual_C<=settings.temperature_tolerance_C&&
  entry.max_loss_relative_change<=settings.loss_relative_tolerance;
}
function summary(settings,history,status,error){
 const last=history[history.length-1];
 const out={schema:'ipb-electrothermal-v1',mode:'steady_coupled',converged:status==='converged',status,
  settings:copy(settings),iterations:history.length,history:copy(history)};
 if(last){out.final_temperatures_C=copy(last.output_temperatures_C);
  for(const key of ['max_temperature_residual_C','max_loss_relative_change','max_energy_residual_W_per_m'])out[key]=last[key];}
 if(error)out.error=String(error);
 return out;
}
async function solve(requestedJob,solveElectromagnetic,options={}){
 let normalized,settings={};const history=[];let iteration=0,currentJob;
 try{
  invariant(typeof solveElectromagnetic==='function','An electromagnetic solve callback is required');
  normalized=validateJob(requestedJob);settings=normalized.thermal;
  let temps=temperaturesFromJob(normalized);
  for(iteration=1;iteration<=settings.max_iterations;iteration++){
   currentJob=copy(normalized);currentJob.materials.phase_temperatures_C=copy(temps);
   // Recheck resistivity after every update, before launching an external solve.
   currentJob=validateJob(currentJob);
   const result=await solveElectromagnetic(copy(currentJob),iteration);
   invariant(object(result)&&result.schema==='ipb-femm-result-v2'&&object(result.result),'Expected a complete FEMM result');
   equal(result.job,currentJob,'FEMM result.job must describe the job actually solved');
   const entry=evaluate(currentJob,settings,temps,result.result.regions,history.at(-1),iteration);
   history.push(entry);
   if(options.onIteration)await options.onIteration(summary(settings,history,'iterating'));
   // Check the unrelaxed heat-balance temperatures; damping cannot hide an
   // excursion beyond the domain of this nominal steady model.
   checkedTemperatures(entry.output_temperatures_C);
   if(converged(entry,settings)){
    const final=copy(result);final.requested_job=copy(requestedJob);
    final.result.thermal=summary(settings,history,'converged');
    validateResult(final);
    return final;
   }
   temps=nextTemperatures(entry,settings.relaxation);
  }
  const error=Error('Electrothermal calculation did not converge within '+settings.max_iterations+' iterations');
  error.code='ELECTROTHERMAL_NOT_CONVERGED';throw error;
 }catch(error){
  if(!(error instanceof Error))error=Error(String(error));
  error.electrothermal=summary(settings,history,error.code==='ELECTROTHERMAL_NOT_CONVERGED'?'not_converged':'failed',error.message);
  error.electrothermal.failed_iteration=Math.min(iteration||1,settings.max_iterations||1);
  if(currentJob)error.electrothermal.last_input_temperatures_C=temperaturesFromJob(currentJob);
  throw error;
 }
}
function compareTemperatures(actual,expected,label){
 const a=checkedTemperatures(actual);
 for(const ph of PHASES)for(const key of TEMPERATURE_KEYS)close(a[ph][key],expected[ph][key],label+'.'+ph+'.'+key);
}
function compareEntry(actual,expected){
 invariant(object(actual)&&actual.iteration===expected.iteration,'Invalid thermal history iteration');
 compareTemperatures(actual.input_temperatures_C,expected.input_temperatures_C,'history input');
 compareTemperatures(actual.output_temperatures_C,expected.output_temperatures_C,'history output');
 for(const key of ['total_loss_W_per_m','max_temperature_residual_C','max_energy_residual_W_per_m'])close(actual[key],expected[key],key);
 if(expected.max_loss_relative_change===null)invariant(actual.max_loss_relative_change===null,'First loss change must be null');
 else close(actual.max_loss_relative_change,expected.max_loss_relative_change,'max_loss_relative_change');
 if(expected.heat_balance_by_phase){
  invariant(object(actual.heat_balance_by_phase),'Missing heat_balance_by_phase in extended thermal history');
  equal(Object.keys(actual.heat_balance_by_phase).sort(),PHASES,'heat balance phases');
  for(const ph of PHASES){
   const a=actual.heat_balance_by_phase[ph],e=expected.heat_balance_by_phase[ph];
   invariant(object(a),'Missing heat balance for phase '+ph);
   equal(Object.keys(a).sort(),[...HEAT_FLOW_NUMBERS,...HEAT_FLOW_MODELS].sort(),'heat balance fields '+ph);
   for(const key of HEAT_FLOW_NUMBERS)close(a[key],e[key],'heat balance '+ph+'.'+key);
   for(const key of HEAT_FLOW_MODELS)equal(a[key],e[key],'heat balance '+ph+'.'+key);
  }
 }else invariant(!own(actual,'heat_balance_by_phase'),'Unexpected heat balance in legacy thermal history');
}
function validateResult(result){
 invariant(object(result),'Expected a result object');
 const meta=result.result&&result.result.thermal;
 const coupled=(object(result.job)&&own(result.job,'thermal'))||(object(result.requested_job)&&own(result.requested_job,'thermal'))||meta!==undefined;
 if(!coupled)return null;
 invariant(result.schema==='ipb-femm-result-v2','Expected ipb-femm-result-v2');
 invariant(object(meta)&&meta.schema==='ipb-electrothermal-v1'&&meta.mode==='steady_coupled'&&meta.converged===true&&meta.status==='converged','Missing converged electrothermal metadata');
 const requested=validateJob(result.requested_job),actual=validateJob(result.job),settings=normalizeSettings(meta.settings);
 equal(meta.settings,settings,'all thermal settings must be saved explicitly');
 equal(actual.thermal,settings,'final job settings');equal(requested.thermal,settings,'requested settings');
 invariant(Array.isArray(meta.history)&&meta.iterations===meta.history.length&&meta.iterations>=2&&meta.iterations<=settings.max_iterations,'Invalid thermal history length');
 let input=temperaturesFromJob(requested),previous=null;
 for(let i=0;i<meta.history.length;i++){
  const item=meta.history[i];invariant(object(item),'Invalid thermal history row');
  const expected=evaluate(requested,settings,input,item.regions,previous,i+1);
  compareEntry(item,expected);
  if(i<meta.history.length-1)invariant(!converged(expected,settings),'History continues after convergence');
  previous=expected;input=nextTemperatures(expected,settings.relaxation);
 }
 invariant(converged(previous,settings),'Final electrothermal convergence criteria are not satisfied');
 compareTemperatures(temperaturesFromJob(actual),previous.input_temperatures_C,'last FEMM temperatures');
 equal(actual.materials.phase_temperatures_C,checkedTemperatures(meta.history.at(-1).input_temperatures_C),'actual FEMM job and saved last input temperatures');
 compareTemperatures(meta.final_temperatures_C,previous.output_temperatures_C,'final thermal temperatures');
 // Arithmetic replay may differ by a few ULPs across V8 platforms. The numeric
 // checks above apply to replay; exact equality here is for immutable inputs
 // and for the actual FEMM job's association with its saved history row.
 const expectedJob=copy(requested);expectedJob.materials.phase_temperatures_C=copy(actual.materials.phase_temperatures_C);
 equal(actual,expectedJob,'only phase temperatures may change between requested and final jobs');
 const finalRegions=lossesFrom(result.result.regions);
 const lastRegions=lossesFrom(previous.regions);
 for(let i=0;i<6;i++)close(finalRegions[i].P_W_per_m,lastRegions[i].P_W_per_m,'final loss '+finalRegions[i].phase+'/'+finalRegions[i].region);
 for(const key of ['max_temperature_residual_C','max_loss_relative_change','max_energy_residual_W_per_m'])close(meta[key],previous[key],key);
 return meta;
}
return {DEFAULT_SETTINGS,ENVIRONMENT_DEFAULTS,MAX_TEMPERATURE_C,LOSS_REFERENCE_FLOOR_W_PER_M,
 normalizeSettings,temperaturesFromJob,materialLaw,resistivityAt,validateMaterials,conductivityMSm,materialsFromControls,validateJob,solve,validateResult};
});
