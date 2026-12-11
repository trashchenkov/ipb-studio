#!/usr/bin/env node
'use strict';
// One orchestration entry point for ordinary FEMM jobs and nominal coupled
// heating. Child processes receive argument arrays, never shell command text.
const fs=require('node:fs');
const path=require('node:path');
const {spawn,spawnSync}=require('node:child_process');
const electrothermal=require('../electrothermal.js');
const SOLVER_TIMEOUT_MS=10*60*1000;
const TOTAL_TIMEOUT_MS=48*60*1000;
const SCRIPT_TIMEOUT_MS=2*60*1000;

function readJson(file){return JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''));}
function writeJson(file,value){
 const temporary=file+'.tmp';fs.writeFileSync(temporary,JSON.stringify(value,null,2)+'\n');fs.renameSync(temporary,file);
}
function killTree(child){
 if(!child||!child.pid)return;
 if(process.platform==='win32'){
  // FEMM can start a mesher/solver child; killing only femm.exe is insufficient.
  const r=spawnSync('taskkill',['/PID',String(child.pid),'/T','/F'],{windowsHide:true,timeout:10000,stdio:'ignore'});
  if(r.status!==0){try{child.kill('SIGKILL');}catch{}}
 }else{
  try{process.kill(-child.pid,'SIGKILL');}catch{try{child.kill('SIGKILL');}catch{}}
 }
}
function processRunner(deadline){
 let active=null,cancelled=false;
 const interrupt=()=>{cancelled=true;killTree(active);};
 process.on('SIGINT',interrupt);process.on('SIGTERM',interrupt);
 async function command(executable,args,directory,name,timeout){
  if(cancelled)throw Error('Calculation interrupted');
  const remaining=deadline-Date.now();
  if(remaining<=0)throw Error('Calculation exceeded the 48-minute overall time limit');
  const effective=Math.min(timeout,remaining);
  const stdout=fs.openSync(path.join(directory,name+'.stdout.log'),'w');
  const stderr=fs.openSync(path.join(directory,name+'.stderr.log'),'w');
  try{
   await new Promise((resolve,reject)=>{
    let timedOut=false,settled=false;
    const child=spawn(executable,args,{cwd:directory,windowsHide:true,
     detached:process.platform!=='win32',stdio:['ignore',stdout,stderr],shell:false});
    active=child;
    const timer=setTimeout(()=>{timedOut=true;killTree(child);},effective);
    function finish(error){
     if(settled)return;settled=true;clearTimeout(timer);if(active===child)active=null;
     if(error)reject(error);else resolve();
    }
    child.once('error',error=>finish(Error(name+' could not start: '+error.message)));
    child.once('close',(code,signal)=>{
     if(cancelled)return finish(Error('Calculation interrupted during '+name));
     if(timedOut)return finish(Error(name+' timed out after '+Math.round(effective/1000)+' seconds; process tree terminated'));
     if(code!==0)return finish(Error(name+' failed (exit '+code+(signal?', '+signal:'')+'); see '+name+'.stderr.log'));
     finish();
    });
   });
  }finally{fs.closeSync(stdout);fs.closeSync(stderr);}
 }
 return {command,close(){process.off('SIGINT',interrupt);process.off('SIGTERM',interrupt);killTree(active);}};
}
function cleanupPublishedResult(directory){
 // Never let a failed rerun leave a previous success available for publication.
 for(const name of ['ipb_result.json','RESULTS.md','ipb_result.json.tmp']){
  const file=path.join(directory,name);if(fs.existsSync(file))fs.unlinkSync(file);
 }
}
function thermalReport(meta){
 const last=meta.history.at(-1),s=meta.settings;
 const heatReport=last.heat_balance_by_phase?
  '\n### Cooling and heat balance\n\n'+
  'Ambient and radiative surroundings: '+s.ambient_C+' C. Convection: '+s.convection_model+
  (s.convection_model==='agrawal_natural'?' (relative pressure '+s.pressure_factor+')':' (gap h '+s.h_gap_W_m2K+', outer h '+s.h_out_W_m2K+' W/m2K)')+'. '+
  'Emissivity conductor / shell inner / shell outer: '+s.eps_conductor+' / '+s.eps_shell_inner+' / '+s.eps_shell+'. '+
  'Solar irradiance: '+s.solar_irradiance_W_m2+' W/m2; absorptivity: '+s.solar_absorptivity+'; area model: '+s.solar_area_model+'.\n\n'+
  '| Phase | Solar, W/m | Gap convection, W/m | Gap radiation, W/m | Outer convection, W/m | Outer radiation, W/m | Effective gap h, W/m2K | Effective outer h, W/m2K |\n'+
  '|---|---:|---:|---:|---:|---:|---:|---:|\n'+['A','B','C'].map(ph=>{
   const f=last.heat_balance_by_phase[ph];
   return '| '+ph+' | '+['solar_gain_W_per_m','gap_convection_W_per_m','gap_radiation_W_per_m',
    'outer_convection_W_per_m','outer_radiation_W_per_m','h_gap_effective_W_m2K','h_out_effective_W_m2K'].map(k=>f[k].toFixed(6)).join(' | ')+' |';
  }).join('\n')+'\n\nSolar gain is separate from FEMM Joule losses. Per phase: Qgap = Pc; Qout = Pc + Ps + Qsolar. '+
  'Components are evaluated at the final thermal-balance temperatures. Inner-shell emissivity is an explicit assumption; no inner convection of the closed conductor is included.\n':'';
 return '\n## Self-consistent nominal heating\n\n'+
  'Converged in '+meta.iterations+' FEMM solves. Temperature residual: '+meta.max_temperature_residual_C.toFixed(6)+' C. '+
  'Maximum regional loss change: '+meta.max_loss_relative_change.toExponential(6)+'.\n\n'+
  '| Phase | FEMM conductor, C | Thermal conductor, C | FEMM shell, C | Thermal shell, C |\n'+
  '|---|---:|---:|---:|---:|\n'+['A','B','C'].map(ph=>{
   const a=last.input_temperatures_C[ph],b=last.output_temperatures_C[ph];
   return '| '+ph+' | '+[a.conductor_C,b.conductor_C,a.shell_C,b.shell_C].map(v=>v.toFixed(6)).join(' | ')+' |';
  }).join('\n')+'\n\n'+
  'All six temperatures are retained separately. result.job records the actual last FEMM inputs; requested_job retains the original request. '+
  'thermal.js supplies the heat balance. This steady model excludes fault transients and does not validate assumed cooling coefficients.\n'+heatReport;
}
function timeoutBudget(job,minutes){
 const coupled=Object.prototype.hasOwnProperty.call(job,'thermal');
 const solverTimeout=minutes===undefined?SOLVER_TIMEOUT_MS:Number(minutes)*60000;
 const research=!coupled && job.solver?.iabc_layers===7 && job.solver?.force_density_export===true &&
   job.solver?.outer_radius_mm===24000 && job.solver?.external_air_mesh_mm===31.25 &&
   job.geometry?.conductor_shape==='four_angles' && job.electrical?.mode==='bonded';
 const cap=research?100:40;
 if(!Number.isFinite(solverTimeout)||solverTimeout<60000||solverTimeout>cap*60000)
  throw Error('Solver timeout must be 1 to '+cap+' minutes');
 return {solverTimeout,totalTimeout:Math.max(TOTAL_TIMEOUT_MS,solverTimeout+8*60000)};
}
async function runCalculation(options,dependencies={}){
 const directory=path.resolve(options.outdir);
 const job=readJson(path.resolve(options.job));
 const coupled=Object.prototype.hasOwnProperty.call(job,'thermal');
 const iterations=path.join(directory,'iterations');
 // Reusing an iteration directory would mix provenance. Refuse before touching
 // a previous successful result, summary or raw solve artifacts.
 if(coupled&&fs.existsSync(iterations)&&fs.readdirSync(iterations).length)
  throw Error('The output directory already contains iterations; choose a fresh output directory to preserve their provenance');
 fs.mkdirSync(directory,{recursive:true});cleanupPublishedResult(directory);
 const summaryPath=path.join(directory,'electrothermal.json');
 const {solverTimeout,totalTimeout}=timeoutBudget(job,options.solverTimeoutMinutes);
 const runner=processRunner(Date.now()+totalTimeout);
 const python=options.python||'python';
 const femmExecutable=options.femmExe&&path.resolve(options.femmExe);
 let lastDirectory;
 try{
  if(coupled){
   writeJson(summaryPath,{schema:'ipb-electrothermal-v1',mode:'steady_coupled',converged:false,status:'starting',iterations:0,history:[]});
   electrothermal.validateJob(job);
   fs.mkdirSync(iterations,{recursive:true});writeJson(path.join(directory,'requested_job.json'),job);
  }else if(fs.existsSync(summaryPath)){fs.unlinkSync(summaryPath);}
  if(!dependencies.solveElectromagnetic&&!femmExecutable)throw Error('--femm-exe is required');
  async function electromagnetic(actualJob,iteration){
   const runDirectory=coupled?path.join(directory,'iterations',String(iteration).padStart(3,'0')):directory;
   fs.mkdirSync(runDirectory,{recursive:!coupled});lastDirectory=runDirectory;
   writeJson(path.join(runDirectory,'job.json'),actualJob);
   const mode=actualJob.electrical.mode;
   if(!['bonded','isolated','prescribed_shells','prescribed_return','bonded_return','floating_return'].includes(mode))throw Error('Unknown shell connection mode');
   if(!coupled){
    // A solver exiting without producing output must not inherit old CSVs.
    for(const oldMode of ['bonded','isolated','prescribed_shells','prescribed_return','bonded_return','floating_return'])for(const name of [
     ...['results','circuits','forces','field','external','mesh','force_elements','profile_forces','heat_nodes','heat_elements'].map(x=>x+'_'+oldMode+'.csv'),
     'case_'+oldMode+'.lua','case_'+oldMode+'.fem','case_'+oldMode+'.ans']){
     const file=path.join(runDirectory,name);if(fs.existsSync(file))fs.unlinkSync(file);
    }
   }
   if(dependencies.solveElectromagnetic)return dependencies.solveElectromagnetic(actualJob,iteration,runDirectory);
   await runner.command(python,[path.join(__dirname,'generate.py'),'--job',path.join(runDirectory,'job.json'),'--outdir',runDirectory],runDirectory,'generate',SCRIPT_TIMEOUT_MS);
   await runner.command(femmExecutable,['-lua-script=case_'+mode+'.lua','-windowhide'],runDirectory,'femm',solverTimeout);
   const requiredOutputs=['results','circuits','forces','field'];
   if(actualJob.solver.force_density_export){
    requiredOutputs.push('force_elements');
    if(actualJob.geometry.conductor_shape==='four_angles')requiredOutputs.push('profile_forces');
   }
   if(actualJob.solver.external_probe_points_mm)requiredOutputs.push('external','mesh');
   if(actualJob.solver.heat_field_export)requiredOutputs.push('heat_nodes','heat_elements');
   for(const name of requiredOutputs){
    if(!fs.existsSync(path.join(runDirectory,name+'_'+mode+'.csv')))throw Error('FEMM did not produce '+name+'_'+mode+'.csv');
   }
   await runner.command(python,[path.join(__dirname,'process.py'),'--dir',runDirectory],runDirectory,'process',SCRIPT_TIMEOUT_MS);
   return readJson(path.join(runDirectory,'ipb_result.json'));
  }
  if(!coupled){
   const result=await electromagnetic(job,1);
   // Production process.py writes this already. Atomic replacement also keeps
   // this entry point correct for an injected solver used by integration tests.
   writeJson(path.join(directory,'ipb_result.json'),result);return result;
  }
  const result=await electrothermal.solve(job,electromagnetic,{onIteration:meta=>{
   writeJson(summaryPath,meta);
   (dependencies.log||console.log)('Iteration '+meta.iterations+': dT='+meta.max_temperature_residual_C.toFixed(6)+' C, dP='+meta.max_loss_relative_change);
  }});
  electrothermal.validateResult(result);
  const mode=result.job.electrical.mode;
  // Preserve the raw outputs of exactly the solve represented by result.job.
  // Root ipb_result.json is written last, only after validation and copying.
  const required=['job.json','case_'+mode+'.lua','case_'+mode+'.fem','RESULTS.md',
   ...['results','circuits','forces','field'].map(x=>x+'_'+mode+'.csv')];
  for(const name of required){
   const source=path.join(lastDirectory,name);
   if(!fs.existsSync(source))throw Error('Missing final FEMM artifact: '+name);
   fs.copyFileSync(source,path.join(directory,name));
  }
  fs.appendFileSync(path.join(directory,'RESULTS.md'),thermalReport(result.result.thermal));
  writeJson(summaryPath,result.result.thermal);
  writeJson(path.join(directory,'ipb_result.json'),result);
  return result;
 }catch(error){
  cleanupPublishedResult(directory);
  if(coupled){
   let diagnostic=error.electrothermal;
   if(!diagnostic){
    diagnostic=fs.existsSync(summaryPath)?readJson(summaryPath):{schema:'ipb-electrothermal-v1',mode:'steady_coupled',iterations:0,history:[]};
    diagnostic={...diagnostic,converged:false,status:'failed',error:error.message};
   }
   writeJson(summaryPath,diagnostic);
  }
  throw error;
 }finally{runner.close();}
}
function validateFile(file){
 const value=readJson(file);
 const meta=electrothermal.validateResult(value);
 console.log(meta?'Validated converged electrothermal result ('+meta.iterations+' iterations)':'Ordinary FEMM result: no coupled thermal metadata');
 return value;
}
function parseArguments(argv){
 const allowed=new Set(['--job','--outdir','--femm-exe','--python','--validate-result','--solver-timeout-minutes']);
 const out={};
 for(let i=0;i<argv.length;i+=2){
  if(!allowed.has(argv[i])||!argv[i+1]||argv[i+1].startsWith('--'))throw Error('Unknown or incomplete argument: '+argv[i]);
  if(Object.prototype.hasOwnProperty.call(out,argv[i]))throw Error('Duplicate argument: '+argv[i]);
  out[argv[i]]=argv[i+1];
 }
 if(out['--validate-result']){
  if(Object.keys(out).length!==1)throw Error('--validate-result cannot be combined with calculation arguments');
  return {validateResult:out['--validate-result']};
 }
 if(!out['--job']||!out['--outdir']||!out['--femm-exe'])
  throw Error('Usage: node femm/run.js --job FILE --outdir DIR --femm-exe PATH [--python python] [--solver-timeout-minutes 1..40 (100 for designated IABC research)], or --validate-result FILE');
 return {job:out['--job'],outdir:out['--outdir'],femmExe:out['--femm-exe'],python:out['--python'],...(out['--solver-timeout-minutes']?{solverTimeoutMinutes:Number(out['--solver-timeout-minutes'])}:{})};
}
if(require.main===module){
 Promise.resolve().then(()=>{
  const options=parseArguments(process.argv.slice(2));
  return options.validateResult?validateFile(options.validateResult):runCalculation(options);
 }).catch(error=>{console.error(error.message);process.exitCode=1;});
}
module.exports={runCalculation,validateFile,parseArguments,timeoutBudget};
