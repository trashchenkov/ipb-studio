const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {tasks,taskFromContext,isRoundRow,requiresReset}=require('../task_ui.js');
const catalog=require('../catalog_ui.js'),archive=require('../study_archive_ui.js');
const root=path.resolve(__dirname,'..'),read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
test('eight task choices preserve distinctions between physical modes and separate preparation routes',()=>{
 assert.equal(tasks.length,8);assert.equal(new Set(tasks.map(t=>t.id)).size,8);
 assert.equal(taskFromContext({kind:'femm',special:'fault'}),'fault');
 assert.equal(taskFromContext({kind:'femm',special:'thermal'}),'lumped');
 assert.equal(taskFromContext({kind:'network',network:'return'}),'return');
 assert.equal(taskFromContext({kind:'network',network:'shell'}),'network');
 assert.equal(taskFromContext({kind:'return-thermal'}),'return-thermal');
 assert(isRoundRow({conductor_shape:'circular'}));assert(!isRoundRow({conductor_shape:'four_angles'}));
 assert(!isRoundRow({conductor_shape:'circular',phase_centers_mm:[[0,0],[1,0],[0,1]]}));
 for(const task of tasks.filter(t=>t.kind)){assert(requiresReset(task,{special:'fault'}));assert(!requiresReset(task,{special:null}));}
 for(const task of tasks.filter(t=>t.route))assert(!requiresReset(task,{special:'thermal'}));
});
test('catalog retains exact identities from every real published archive index',()=>{
 for(const src of catalog.sources){
  const index=read(src.path),r=catalog.normalize(src,index,archive);
  assert.deepEqual(r.issues,[],src.path);assert.equal(r.rows.length,index[src.list].length);assert(r.rows.length>0);
  for(const [i,row] of r.rows.entries()){
   const original=index[src.list][i];
   assert.equal(row.run,original.run_id);assert.equal(row.attempt,archive.attempt(original));
   assert.equal(row.sourceURL,archive.sourceURL(original));
   if(src.key==='femm'){assert.equal(row.href,'./index.html?run='+row.run+'#results');assert(!row.restore);}
   else{assert.equal(row.href,'./'+src.page+'?id='+encodeURIComponent(original.id));assert.equal(row.restore,'./index.html?restore='+src.key+':'+encodeURIComponent(original.id)+'#calculate');}
  }
 }
});
test('catalog rejects mismatched path and attempt without hiding other records',()=>{
 const src=catalog.sources.find(s=>s.key==='network'),index=read(src.path),original=index.entries[0];
 const r=catalog.normalize(src,{...index,entries:[{...original,path:'../unexpected.json'},original,{...original,run_attempt:999},original]},archive);
 assert.equal(r.rows.length,1);assert.equal(r.issues.length,3);
 assert.throws(()=>catalog.normalize(src,{schema:'wrong',entries:[]},archive),/формат/);
});

test('catalog download specs bind to exact published path, run, case and hashes',()=>{
 const src=catalog.sources.find(s=>s.key==='network'),entry=read(src.path).entries[0];
 const row=catalog.row(src,entry,archive);
 const pdfPath='network/'+entry.id+'.pdf';
 const generated={schema:'ipb-report-index-v1',generator_sha:'a'.repeat(40),entries:[
  {kind:'network',run_id:entry.run_id,case:entry.case,path:pdfPath,source:row.sourcePath,
   source_sha256:entry.result_sha256,pdf_sha256:'b'.repeat(64)}]};
 const list=catalog.filesFor(row,generated);
 assert.equal(list.length,2);assert.equal(list[0].path,'reports/'+pdfPath);assert.equal(list[1].sha,entry.result_sha256);
 for(const patch of [{source:'results/run-1.json'},{run_id:1},{source_sha256:'c'.repeat(64)},{path:'../report.pdf'},{case:'other'}]){
   assert.deepEqual(catalog.filesFor(row,{...generated,entries:[{...generated.entries[0],...patch}]}),[]);
 }
 assert.deepEqual(catalog.filesFor(row,{...generated,entries:[generated.entries[0],generated.entries[0]]}),[]);
 const thermal=catalog.sources.find(s=>s.key==='network-thermal'),r=read(thermal.path).entries[0];
 const stored=catalog.filesFor(catalog.row(thermal,r,archive),null);
 assert.equal(stored.length,3);
 assert.equal(stored[0].sha,r.files_sha256['report.pdf']);
 assert.equal(stored[1].path,'studies/shell-network-thermal/'+r.path);
 assert.equal(stored[2].sha,r.files_sha256['request.json']);
});

test('common summaries read every real archived result without confusing watts, watts per metre and temperature maxima',()=>{
 const kinds=new Set();
 for(const src of catalog.sources){
  const index=read(src.path),normalized=catalog.normalize(src,index,archive);
  assert.deepEqual(normalized.issues,[]);
  for(const row of normalized.rows){
   const obj=read(row.sourcePath),s=catalog.summarizeResult(row,obj);
   kinds.add(s.kind);
   assert(s.inputs.some(v=>v.key==='current_A'&&v.unit==='А'&&v.value>0),row.id);
   const net=src.key==='network'||src.key==='network-thermal';
   assert(s.metrics.some(v=>v.key===(net?'total_losses_W':'loss_W_per_m')&&v.unit===(net?'Вт':'Вт/м')&&v.value>=0),row.id);
   if(s.kind==='harmonic'||s.kind==='fault'){
    assert(s.inputs.some(v=>v.key==='input_conductor_C'),row.id);
    assert(!s.metrics.some(v=>v.key.startsWith('max_main_C')),row.id);
   }
   if(s.kind==='coupled'){
    assert(s.metrics.some(v=>v.key==='max_mean_main_C'),row.id);
    assert(!s.metrics.some(v=>v.key==='max_main_C'),row.id);
   }
  }
 }
 assert.equal(kinds.size,8);
});
test('summary refuses mismatched FEMM source and does not call a nonconverged thermal result a solution',()=>{
 const src=catalog.sources[0],e=read(src.path).runs[0],row=catalog.row(src,e,archive),obj=read(row.sourcePath);
 assert.throws(()=>catalog.summarizeResult(row,{...obj,provenance:{...obj.provenance,workflow_run_id:1}}),/Номер/);
 const t=catalog.sources.find(s=>s.key==='thermal'),r=catalog.row(t,read(t.path).entries[0],archive),v=read(r.sourcePath);
 assert.throws(()=>catalog.summarizeResult(r,{...v,result:{...v.result,converged:false}}),/Неверное/);
});

test('new catalog enforces source identity and complete modern thermal manifests like the specialized archive',()=>{
 const s=catalog.sources.find(s=>s.key==='thermal'),e=read(s.path).entries.find(e=>e.source_provenance_version===2);
 const r=catalog.row(s,e,archive),obj=read(r.sourcePath);
 assert(catalog.summarizeResult(r,obj));
 for(const change of [{source_provenance_version:1},{source_commit_sha:'c'.repeat(40)},{run_url:obj.provenance.run_url+'/extra'},{created_at:'2026-02-31T00:00:00Z'},{repository:'other/repo'},{workflow_run_attempt:2},{final_field_replay_max_K:.1}]){
  assert.throws(()=>catalog.summarizeResult(r,{...obj,provenance:{...obj.provenance,...change}}));
 }
 assert.throws(()=>catalog.row(s,{...e,files_sha256:{}},archive),/манифест/);
 assert.throws(()=>catalog.row(s,{...e,repository:'other/repo'},archive),/репозиторий/);
 const f=catalog.sources[0],fe=read(f.path).runs[0],fr=catalog.row(f,fe,archive),v=read(fr.sourcePath);
 for(const patch of [{repository:'other/repo'},{workflow_run_attempt:2},{source_run_url:'https://example.org'},{created_at:'2026-02-29T00:00:00Z'}])
  assert.throws(()=>catalog.summarizeResult(fr,{...v,provenance:{...v.provenance,...patch}}));
});
test('network summary rejects a payload inconsistent with its exact indexed kind, length or loss',()=>{
 const s=catalog.sources.find(s=>s.key==='network'),e=read(s.path).entries[0],r=catalog.row(s,e,archive),obj=read(r.sourcePath);
 for(const patch of [{kind:e.kind==='return'?'shell':'return'},{length_m:e.length_m+1},{total_losses_W:e.total_losses_W+1}]){
  assert.throws(()=>catalog.summarizeResult(catalog.row(s,{...e,...patch},archive),obj));
 }
});


test('modern FEMM commit is anchored in the index and report manifest, not self-asserted by the result',()=>{
 const src=catalog.sources[0],e=read(src.path).runs.find(e=>e.source_provenance_version===2);
 const row=catalog.row(src,e,archive),obj=read(row.sourcePath);
 assert.equal(obj.provenance.source_commit_sha,e.source_commit_sha);
 assert.throws(()=>catalog.summarizeResult(row,{...obj,provenance:{...obj.provenance,source_commit_sha:'c'.repeat(40)}}),/коммит/);
 const stripped={...e};delete stripped.source_commit_sha;delete stripped.source_provenance_version;
 assert.throws(()=>catalog.summarizeResult(catalog.row(src,stripped,archive),obj),/происхождение/);
 const legacyPayload={...obj.provenance};delete legacyPayload.source_provenance_version;
 assert.throws(()=>catalog.summarizeResult(row,{...obj,provenance:legacyPayload}));
 const manifest={schema:'ipb-report-index-v1',generator_sha:'a'.repeat(40),entries:[{
   kind:'femm',run_id:e.run_id,run_attempt:e.run_attempt,path:'femm/'+row.id+'.pdf',source:row.sourcePath,
   source_sha256:'b'.repeat(64),pdf_sha256:'c'.repeat(64),source_provenance_version:2,source_commit_sha:e.source_commit_sha}]};
 assert.equal(catalog.filesFor(row,manifest).length,2);
 for(const patch of [{source_commit_sha:'d'.repeat(40)},{run_attempt:2},{source_provenance_version:undefined}]){
  assert.deepEqual(catalog.filesFor(row,{...manifest,entries:[{...manifest.entries[0],...patch}]}),[]);
 }
});

test('comparison keeps metric semantics, exact input differences and zero-baseline handling',()=>{
 const a={kind:'harmonic',metrics:[{key:'loss',label:'Потери',unit:'Вт/м',value:0},{key:'B',label:'B',unit:'мТ',value:2}],request:{solver:{mesh_mm:2},electrical:{current:20}},requestExplicit:true};
 const b={...a,metrics:[{...a.metrics[0],value:4},{...a.metrics[1],value:3}],request:{solver:{mesh_mm:1},electrical:{current:20}}};
 const c=catalog.compareSummaries(a,b);
 assert.equal(c.metrics[0].delta,4);assert.equal(c.metrics[0].percent,null);assert.equal(c.metrics[1].percent,50);
 assert.deepEqual(c.differences,[{path:'solver.mesh_mm',a:2,b:1}]);
 assert.throws(()=>catalog.compareSummaries(a,{...b,kind:'fault'}),/режимы/);
 assert.throws(()=>catalog.compareSummaries(a,{...b,metrics:[{...b.metrics[0],unit:'Вт'}]}),/единицы/);
 assert.equal(catalog.compareSummaries(a,{...b,request:null}).requestsAvailable,false);
});

test('guided panel scope separates thermal, network, and fault modules',()=>{
 const {panelsFor}=require('../task_ui.js');
 assert.deepEqual(panelsFor('harmonic'),{distributedPanel:false,networkPanel:false,coupledNetworkPanel:false,faultModule:false});
 assert.equal(panelsFor('distributed').distributedPanel,true);
 assert.equal(panelsFor('network').coupledNetworkPanel,false);
 assert.equal(panelsFor('return-thermal').networkPanel,true);
 assert.equal(panelsFor('return-thermal').coupledNetworkPanel,true);
 assert.equal(panelsFor('fault').faultModule,true);
});

test('project result matching uses complete request, not a geometry-only match',()=>{
 const a={schema:'ipb-femm-job-v1',geometry:{d:2},electrical:{current:5},solver:{mesh:1}};
 assert(catalog.requestMatches(a,{solver:{mesh:1},electrical:{current:5},geometry:{d:2},schema:a.schema}));
 assert(!catalog.requestMatches(a,{...a,solver:{mesh:2}}));
 assert(!catalog.requestMatches(a,{...a,thermal:{}}));
 assert(!catalog.requestMatches({a:[1,2]},{a:[2,1]}));
});
test('project finds a real stored network thermal result by verified exact request',async()=>{
 const crypto=require('node:crypto').webcrypto;
 const src=catalog.sources.find(s=>s.key==='network-thermal'),entry=read(src.path).entries[0];
 const request=read('studies/shell-network-thermal/'+entry.path).requested_job;
 const fetcher=async url=>{
  const bytes=fs.readFileSync(path.join(root,url.slice(2)));
  return {ok:true,json:async()=>JSON.parse(bytes),arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
 };
 const found=await catalog.findProjectResults(request,fetcher,crypto.subtle);
 assert(found.matches.some(m=>m.row.id===entry.id));assert.equal(found.issues.length,0);
 const changed=JSON.parse(JSON.stringify(request));changed.network.electromagnetic_job.electrical.phase_current_rms_A+=1;
 assert.equal((await catalog.findProjectResults(changed,fetcher,crypto.subtle)).matches.length,0);
});
