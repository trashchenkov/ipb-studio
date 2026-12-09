/* Browser regression of new archive identities using committed numerical data.
 * Source IDs/timestamps below are explicitly synthetic test metadata. All
 * numerical cases and images are copied unchanged into an isolated workspace.
 * Nothing is published or written back to the repository's archives.
 */
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),cp=require('node:child_process'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const ROOT=path.resolve(__dirname,'..'),REPO='trashchenkov/ipb-studio',archive=require('../study_archive_ui.js');
const read=p=>JSON.parse(fs.readFileSync(p,'utf8')),clone=x=>JSON.parse(JSON.stringify(x));
const write=(p,x)=>{fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,JSON.stringify(x)+'\n');};
const workflows={
 'shell-connections':'IPB finite end resistance study','shell-length':'IPB physical length and end resistance study',
 'shell-unequal':'IPB unequal end-link resistance study','shell-intermediate':'IPB intermediate floating bonding study',
 'metallic-return':'IPB explicit metallic return study','segmented-return':'IPB segmented metallic return study',
 'thermal-field':'IPB distributed steady thermal field','coupled-thermal-field':'IPB coupled distributed thermal field'
};
function meta(id,attempt,sha,name){return {workflow_run_id:id,run_attempt:attempt,workflow_run_attempt:attempt,source_commit_sha:sha,created_at:'2000-01-01T00:00:00Z',source_provenance_version:2,source_workflow:name,run_url:`https://github.com/${REPO}/actions/runs/${id}/attempts/${attempt}`};}
function entry(p){const id=`run-${p.workflow_run_id}/attempt-${p.run_attempt}`;return {id,run_id:p.workflow_run_id,run_attempt:p.run_attempt,workflow_run_attempt:p.run_attempt,source_commit_sha:p.source_commit_sha,created_at:p.created_at,source_provenance_version:2,run_url:p.run_url,path:id+'/result.json',report_path:id+'/REPORT.md',assets_path:id+'/'};}
function copyFile(from,to){fs.mkdirSync(path.dirname(to),{recursive:true});fs.copyFileSync(from,to);}
function copyDirectory(from,to){if(fs.existsSync(from))fs.cpSync(from,to,{recursive:true});}

function prepare(stage){
 for(const f of fs.readdirSync(ROOT,{withFileTypes:true}))if(f.isFile())copyFile(path.join(ROOT,f.name),path.join(stage,f.name));
 for(const folder of ['studies','results','tests'])copyDirectory(path.join(ROOT,folder),path.join(stage,folder));
 const active={};let next=900000000000;
 for(const [folder,workflow] of Object.entries(workflows)){
  const dir=path.join(stage,'studies',folder),old=read(path.join(dir,'index.json')),original=read(path.join(dir,old.path)),id=++next;
  const history=old.runs||[Object.fromEntries(Object.entries(old).filter(([k])=>k!=='schema'))];
  for(const attempt of [1,2]){
   const p=meta(id,attempt,old.source_commit_sha,workflow),e=entry(p),data={...clone(original),provenance:p},destination=path.join(dir,e.id);
   copyDirectory(path.join(dir,archive.assets(old)),destination);
   copyFile(path.join(dir,archive.report(old)),path.join(destination,'REPORT.md'));
   write(path.join(dir,e.path),data);history.unshift(e);active[folder]={entry:e,data};
  }
  write(path.join(dir,'index.json'),{schema:old.schema,...history[0],runs:history});
 }
 const length=active['shell-length'],basis={...active['shell-connections'].data.provenance,repository:REPO};
 length.data.response.initial_source_provenance=basis;
 length.data.response.initial_artifact_selection={schema:'ipb-workflow-artifact-selection-v1',run_id:basis.workflow_run_id,run_attempt:basis.run_attempt,source_commit_sha:basis.source_commit_sha,artifacts:[{id:123,name:'shell-connection-basis-2',digest:'sha256:'+'a'.repeat(64),created_at:basis.created_at,run_attempt:2}]};
 write(path.join(stage,'studies/shell-length',length.entry.path),length.data);
 // A segmented study may use a later metallic-return attempt. Its FEMM inputs
 // retain the same physical jobs while identifying the actually used source.
 const seg=active['segmented-return'],metal=active['metallic-return'];
 const upstream={...metal.data.provenance,repository:REPO};
 Object.assign(seg.data,{source_run_id:upstream.workflow_run_id,source_run_attempt:upstream.run_attempt,source_commit_sha:upstream.source_commit_sha,source_provenance:upstream,source_study:metal.data});
 for(const c of seg.data.cases)for(const section of c.direct_sections)Object.assign(section.job.shell_connection,{source_run_id:upstream.workflow_run_id,source_run_attempt:upstream.run_attempt});
 write(path.join(stage,'studies/segmented-return',seg.entry.path),seg.data);

 const fieldDir=path.join(stage,'studies/external-field'),fieldIndex=read(path.join(fieldDir,'index.json')),fieldRuns=[...fieldIndex.runs];active.field=[];
 for(const old of fieldIndex.runs.filter((r,i,a)=>a.findIndex(x=>x.schema===r.schema)===i)){
  const original=read(path.join(fieldDir,old.path)),id=++next,name=original.provenance.source_workflow;
  for(const attempt of [1,2]){const p=meta(id,attempt,old.source_commit_sha,name),e={...entry(p),schema:old.schema};
   write(path.join(fieldDir,e.path),{...clone(original),provenance:p});copyFile(path.join(fieldDir,archive.report(old)),path.join(fieldDir,e.report_path));fieldRuns.unshift(e);
   if(attempt===2)active.field.push(e);
  }
 }
 write(path.join(fieldDir,'index.json'),{schema:fieldIndex.schema,runs:fieldRuns});

 const forceDir=path.join(stage,'studies/forces'),forceIndex=read(path.join(forceDir,'index.json')),forceRuns=[...forceIndex.runs],kinds=new Set();
 for(const old of forceIndex.runs){if(kinds.has(old.kind))continue;kinds.add(old.kind);const id=++next;
  for(const attempt of [1,2]){const p=meta(id,attempt,old.source_commit_sha,'force test fixture'),e={...entry(p),kind:old.kind,cases:old.cases};delete e.path;delete e.report_path;
   for(const c of old.cases){const from=path.join(forceDir,archive.assets(old),c),dest=path.join(forceDir,e.assets_path,c);copyDirectory(from,dest);const data=read(path.join(from,'force-study.json'));write(path.join(dest,'force-study.json'),{...data,provenance:p});}
   forceRuns.unshift(e);
  }
 }
 write(path.join(forceDir,'index.json'),{schema:'ipb-force-index-v2',runs:forceRuns});

 const distDir=path.join(stage,'studies/distributed-thermal'),distIndex=read(path.join(distDir,'index.json')),old=distIndex.entries[0],original=read(path.join(distDir,old.path)),distRuns=[...distIndex.entries],id=++next;
 assert(old.source_sha256&&old.files_sha256,'The distributed fixture needs a verified source and immutable archive manifest');
 for(const attempt of [1,2]){const p=meta(id,attempt,old.source_commit_sha,'IPB user-defined distributed thermal field'),ident=`run-${id}/attempt-${attempt}/${old.case}`,
  e={...old,run_id:id,run_attempt:attempt,workflow_run_attempt:attempt,source_provenance_version:2,created_at:p.created_at,run_url:p.run_url,id:ident,path:ident+'/result.json'};
  const {files_sha256,source_sha256,...publicationEntry}=e;
  copyDirectory(path.join(distDir,old.id),path.join(distDir,ident));write(path.join(distDir,e.path),{...original,provenance:{...original.provenance,...publicationEntry,...p}});
  e.files_sha256=Object.fromEntries(['result.json','REPORT.md','temperature.png','metal-detail.png'].map(name=>[name,crypto.createHash('sha256').update(fs.readFileSync(path.join(distDir,ident,name))).digest('hex')]));
  distRuns.unshift(e);
 }
 write(path.join(distDir,'index.json'),{schema:distIndex.schema,entries:distRuns});

 const dir=path.join(stage,'studies/thermal-comparison'),ix=read(path.join(dir,'index.json')),comparison=read(path.join(dir,ix.path));
 const a={run_id:++next,...meta(next,2,comparison.provenance.layout.source_commit_sha,'IPB triangular coupled temperature field')},
  b={run_id:++next,...meta(next,2,comparison.provenance.cooling.source_commit_sha,'IPB cooling sensitivity at converged losses')},
  exterior=read(path.join(dir,ix.exterior_path||'exterior.json')),
  e={run_id:++next,...meta(next,2,exterior.provenance.source_commit_sha,'IPB exterior mutual radiation study')};
 comparison.provenance={layout:a,cooling:b};exterior.provenance=e;
 // The cooling archive can now pin a newer source. Preserve its actual fields
 // and change only test identities; the historical row is a legacy fallback.
 const row=clone(comparison.row_source||read(path.join(stage,'studies/coupled-thermal-field/run-47354845145.json'))),rowP={...meta(++next,2,row.provenance.source_commit_sha,'IPB coupled distributed thermal field'),repository:REPO};
 row.provenance=rowP;
 for(const c of comparison.cooling.cases){const source=row.cases.find(r=>r.case===c.base_case);assert(source);assert.deepEqual(c.source_job,source.final_job);assert.deepEqual(c.source_temperatures_C,source.history.at(-1).computed_temperatures_C);Object.assign(c,{source_run_id:rowP.workflow_run_id,source_run_attempt:rowP.run_attempt,source_commit_sha:rowP.source_commit_sha,source_provenance:rowP,source_result:source});}
 comparison.row_source={schema:row.schema,provenance:rowP,cases:comparison.cooling.cases.map(c=>c.source_result)};
 for(const c of exterior.cases){
  // Exterior and cooling jobs may have pinned different complete sources.
  // Keep an existing verified upstream package instead of substituting latest.
  if(c.source_provenance){assert.deepEqual(c.source_result.final_job,c.source_job);continue;}
  const p=c.layout==='row'?rowP:{...a,repository:REPO},source=c.layout==='row'?row.cases.find(r=>r.case===`${c.shape}-${c.mode}-surface`):comparison.layout.cases.find(r=>r.case===`${c.shape}-triangle-${c.mode}`);assert(source);assert.deepEqual(source.final_job,c.source_job);Object.assign(c,{source_run_id:p.workflow_run_id,source_run_attempt:p.run_attempt,source_commit_sha:p.source_commit_sha,source_provenance:p,source_result:source});
 }
 const ident=`run-${a.run_id}/attempt-2/cooling-${b.run_id}-attempt-2/exterior-${e.run_id}-attempt-2`,dest=path.join(dir,ident),oldAssets=path.join(dir,ix.assets_path||'');
 copyDirectory(path.join(oldAssets,'triangle'),path.join(dest,'triangle'));
 for(const name of ['triangle.md','cooling.md','exterior.md'])copyFile(path.join(oldAssets,name),path.join(dest,name));
 write(path.join(dest,'comparison.json'),comparison);write(path.join(dest,'exterior.json'),exterior);
 const record={id:ident,path:ident+'/comparison.json',assets_path:ident+'/',exterior_path:ident+'/exterior.json',sources:{layout:a,cooling:b,exterior:e}};
 const firstSources=Object.fromEntries(Object.entries(record.sources).map(([key,p])=>[key,{run_id:p.run_id,...meta(p.run_id,1,p.source_commit_sha,p.source_workflow)}]));
 const firstId=ident.replaceAll('attempt-2','attempt-1'),first={id:firstId,path:firstId+'/comparison.json',assets_path:firstId+'/',exterior_path:firstId+'/exterior.json',sources:firstSources};
 copyDirectory(dest,path.join(dir,firstId));const firstComparison=clone(comparison),firstExterior=clone(exterior);
 firstComparison.provenance={layout:firstSources.layout,cooling:firstSources.cooling};firstExterior.provenance=firstSources.exterior;
 write(path.join(dir,first.path),firstComparison);write(path.join(dir,first.exterior_path),firstExterior);
 write(path.join(dir,'index.json'),{schema:ix.schema,...record,runs:[record,first,...(ix.runs||[{path:ix.path}])]});
 return active;
}
function validate(stage,active){
 for(const [name,value] of Object.entries(active)){if(name==='field')continue;archive.summary(value.entry);archive.matches(value.entry,value.data.provenance);assert(fs.existsSync(path.join(stage,'studies',name,value.entry.report_path)));
  const index=read(path.join(stage,'studies',name,'index.json')),older=archive.select(index,name,'?'+new URLSearchParams({study:name,source:`run-${value.entry.run_id}/attempt-1`}));
  assert.equal(older.run_attempt,1);assert.notEqual(older.id,index.id);
  assert.throws(()=>archive.select(index,name,'?'+new URLSearchParams({study:name,source:`run-${value.entry.run_id}/attempt-999`})));
 }
 require(path.join(stage,'shell_length_ui.js')).validateStudy(active['shell-length'].data,read(path.join(stage,'studies/shell-connections/run-47163476667.json')));
 const comp=require(path.join(stage,'thermal_comparison_ui.js')),dir=path.join(stage,'studies/thermal-comparison'),ix=read(path.join(dir,'index.json')),data=read(path.join(dir,ix.path));comp.validate(data,data.row_source);comp.validateExterior(read(path.join(dir,ix.exterior_path)));
 require(path.join(stage,'segmented_return_ui.js')).validate(active['segmented-return'].data,active['metallic-return'].data);
 const force=require(path.join(stage,'force_ui.js')),geo=require(path.join(stage,'geometry_ui.js')),fdir=path.join(stage,'studies/forces');
 for(const r of force.normalizeIndex(read(path.join(fdir,'index.json'))))for(const c of r.cases){const s=force.validate(read(path.join(fdir,archive.assets(r),c,'force-study.json')),geo);archive.matches(r,s.provenance);}
 const dist=require(path.join(stage,'distributed_thermal_ui.js')),ddir=path.join(stage,'studies/distributed-thermal');for(const e of dist.validateIndex(read(path.join(ddir,'index.json'))).entries)dist.validatePublication(read(path.join(ddir,e.path)),e);
}
const out=path.resolve(process.argv[2]||'browser/study-attempts'),stage=fs.mkdtempSync(path.join(os.tmpdir(),'ipb-study-attempts-'));
try{
 const active=prepare(stage);validate(stage,active);fs.mkdirSync(out,{recursive:true});
 write(path.join(out,'fixture-contract.json'),{metadata:'synthetic source identities for browser tests only',scope:'UI selection and restore fixtures; copied reports are not complete publication packages',numeric_source:'committed archives',identities:Object.fromEntries(Object.entries(active).filter(([k])=>k!=='field').map(([k,v])=>[k,v.entry.id]))});
 if(!process.argv.includes('--prepare-only')){
  const scripts=['shell-connection','shell-length','shell-unequal','shell-intermediate','metallic-return','segmented-return','thermal-field','coupled-thermal-field','thermal-comparison','force-study','distributed-thermal'];
  const env={...process.env,NODE_PATH:[path.join(ROOT,'node_modules'),process.env.NODE_PATH].filter(Boolean).join(path.delimiter)};
  const folders={'shell-connection':'shell-connections','shell-length':'shell-length','shell-unequal':'shell-unequal','shell-intermediate':'shell-intermediate','metallic-return':'metallic-return','segmented-return':'segmented-return','thermal-field':'thermal-field','coupled-thermal-field':'coupled-thermal-field'};
  for(const script of scripts){const args=[...process.execArgv,path.join(stage,'tests/browser-'+script+'.cjs'),path.join(out,script)],folder=folders[script];
   // Explicitly inspect attempt one while latest points to attempt two.
   if(folder)args.push(String(active[folder].entry.run_id),'1');
   cp.execFileSync(process.execPath,args,{cwd:stage,env,stdio:'inherit'});
   // These latest fixtures carry the new upstream metadata as well. Check it
   // in the browser in addition to selecting the older, immutable attempt.
   if(script==='shell-length'||script==='segmented-return')cp.execFileSync(process.execPath,[...process.execArgv,path.join(stage,'tests/browser-'+script+'.cjs'),path.join(out,script+'-latest'),String(active[folder].entry.run_id),'2'],{cwd:stage,env,stdio:'inherit'});
  }
  for(const e of active.field)cp.execFileSync(process.execPath,[...process.execArgv,path.join(stage,'tests/browser-external-field.cjs'),String(e.run_id),path.join(out,'field-'+e.run_id),'2'],{cwd:stage,env,stdio:'inherit'});
 }
 console.log('Study attempt fixtures verified: all study viewers, two attempts, preserved legacy sources, exact upstream metadata.');
}finally{fs.rmSync(stage,{recursive:true,force:true});}
