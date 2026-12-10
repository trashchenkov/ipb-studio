const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const archive=require('../study_archive_ui.js'),force=require('../force_ui.js'),distributed=require('../distributed_thermal_ui.js');
const read=path=>JSON.parse(fs.readFileSync(path,'utf8'));
function source(run,attempt){return {run_id:run,run_attempt:attempt,workflow_run_attempt:attempt,source_commit_sha:'a'.repeat(40),source_provenance_version:2,created_at:'2026-12-09T03:04:05Z',run_url:`https://github.com/trashchenkov/ipb-studio/actions/runs/${run}/attempts/${attempt}`};}
function summary(run,attempt){const id=`run-${run}/attempt-${attempt}`;return {...source(run,attempt),id,path:id+'/result.json',assets_path:id+'/',report_path:id+'/REPORT.md'};}

test('study index preserves legacy links and binds new data, dates and URLs to one attempt',()=>{
 const index=read('studies/shell-connections/index.json'),legacy=(index.runs||[index]).find(r=>!Object.hasOwn(r,'run_attempt')&&!Object.hasOwn(r,'workflow_run_attempt'));assert(legacy,'Historical unknown attempt must remain available');assert.equal(archive.summary(legacy),legacy);assert.equal(archive.attempt(legacy),null);
 const a=summary(123,1),b=summary(123,2),p={...source(123,2),workflow_run_id:123};
 assert.equal(archive.summary(b),b);assert.equal(archive.matches(b,p),p);
 for(const mutation of [{path:a.path},{run_attempt:1},{run_url:a.run_url},{report_path:a.report_path},{created_at:null}])assert.throws(()=>archive.summary({...b,...mutation}));
 for(const mutation of [{workflow_run_attempt:1},{run_url:a.run_url},{created_at:'2026-12-08T00:00:00Z'}])assert.throws(()=>archive.matches(b,{...p,...mutation}));
 assert.equal(archive.report(legacy),`run-${legacy.run_id}.md`);assert.equal(archive.assets(b),'run-123/attempt-2/');
});

test('force catalogue keeps all source attempts selectable without old entries replacing current',()=>{
 const old=read('studies/forces/index.json').runs.find(r=>r.kind==='nominal'&&archive.attempt(r)===null);
 const a={...old,...source(old.run_id,1),id:`run-${old.run_id}/attempt-1`,assets_path:`run-${old.run_id}/attempt-1/`};
 const b={...a,...source(old.run_id,2),id:`run-${old.run_id}/attempt-2`,assets_path:`run-${old.run_id}/attempt-2/`};
 const runs=force.normalizeIndex({schema:'ipb-force-index-v2',runs:[old,a,b]});
 assert.deepEqual(runs.map(r=>archive.attempt(r)),[2,1,null]);assert.equal(runs[0].selection,'nominal');
 assert.equal(new Set(runs.map(r=>r.selection)).size,3);
 assert.throws(()=>force.normalizeIndex({schema:'ipb-force-index-v2',runs:[a,{...b,assets_path:a.assets_path}]}));
});

test('explicit study source selects an older published attempt and never falls back to latest',()=>{
 const old=summary(123,1),current=summary(124,2),legacy={run_id:122,source_commit_sha:'b'.repeat(40),path:'run-122.json'};
 const index={schema:'test-study-index',...current,runs:[current,old,legacy]};
 const query=id=>'?'+new URLSearchParams({study:'shell-length',source:id});
 assert.equal(archive.select(index,'shell-length',''),index);
 assert.equal(archive.select(index,'shell-connections',query(old.id)),index,'another panel keeps its own latest');
 assert.deepEqual(archive.select(index,'shell-length',query(old.id)),{...old,schema:index.schema});
 const unknown=archive.select(index,'shell-length',query('run-122'));assert.equal(archive.attempt(unknown),null);assert.equal(unknown.run_url,undefined,'latest metadata must not leak into legacy');
 for(const id of ['run-123/attempt-2','run-124/attempt-1','run-122/attempt-1','missing'])assert.throws(()=>archive.select(index,'shell-length',query(id)));
 assert.throws(()=>archive.select(index,'shell-length','?study=shell-length'));
 assert.throws(()=>archive.select({...index,runs:[old,old]},'shell-length',query(old.id)));
});

test('actual distributed result validates at exact attempt paths and restore uses the same entry',async()=>{
 const legacy=read('studies/distributed-thermal/index.json').entries[0],original=read('studies/distributed-thermal/'+legacy.path);
 const id=`run-${legacy.run_id}/attempt-2/${legacy.case}`,entry={...legacy,...source(legacy.run_id,2),source_commit_sha:legacy.source_commit_sha,id,path:id+'/result.json'};
 const identity=Object.fromEntries(Object.entries(entry).filter(([k])=>!['files_sha256','source_sha256'].includes(k)));
 const publication={...original,provenance:{...original.provenance,...identity,workflow_run_id:entry.run_id}};
 const body=new TextEncoder().encode(JSON.stringify(publication));
 entry.files_sha256={...legacy.files_sha256,'result.json':crypto.createHash('sha256').update(body).digest('hex')};
 assert.equal(distributed.validateIndex({schema:'ipb-distributed-thermal-index-v1',entries:[entry,legacy]}).entries.length,2);
 assert.equal(distributed.validatePublication(publication,entry),publication);
 assert.throws(()=>distributed.validatePublication({...publication,provenance:{...publication.provenance,run_url:original.provenance.run_url}},entry));
 for(const key of ['files_sha256','source_sha256'])for(const replacement of [undefined,{}, {'result.json':'a'.repeat(64)}])assert.throws(()=>distributed.validateIndex({schema:'ipb-distributed-thermal-index-v1',entries:[{...entry,[key]:replacement}]}));
 const integrity=Object.fromEntries(['source_provenance_version','files_sha256','source_sha256'].map(k=>[k,entry[k]])),stripped=Object.fromEntries(Object.entries(entry).filter(([k])=>!Object.hasOwn(integrity,k)));
 assert.throws(()=>distributed.validatePublication(publication,stripped),'a v2 payload cannot be downgraded by stripping index integrity fields');
 const html=fs.readFileSync('index.html','utf8'),start=html.indexOf('async function restoreFromArchive(){'),end=html.indexOf('function unifiedKind()',start),status={textContent:''},requests=[],fetched=[];
 const context=vm.createContext({IPBStudyArchive:archive,window:{location:{search:'?restore='+encodeURIComponent('thermal:'+id)}},URLSearchParams,TextDecoder,crypto:crypto.webcrypto,
  show(){},canonical:x=>x,same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),job:()=>({}),readDistributedSettings:()=>({}),$:key=>key==='restoreCalculationStatus'?status:{value:''},
  restoreCalculationRequest:request=>requests.push(request),fetch:async url=>{fetched.push(url);return url.endsWith('index.json')?{ok:true,json:async()=>({schema:'ipb-distributed-thermal-index-v1',entries:[entry]})}:{ok:true,arrayBuffer:async()=>body.buffer};}});
 vm.runInContext(html.slice(start,end),context);await context.restoreFromArchive();
 assert.equal(requests.length,1,status.textContent);assert.deepEqual(JSON.parse(JSON.stringify(requests[0])),original.result.requested_job);
 assert(fetched.includes('./studies/distributed-thermal/'+entry.path));
 for(const change of [{run_url:entry.run_url+'/extra'},{created_at:'2026-02-31T00:00:00Z'},{source_provenance_version:1}]){
  const saved={...entry};Object.assign(entry,change);fetched.length=0;await context.restoreFromArchive();
  assert.equal(requests.length,1);assert.equal(fetched.length,1);assert.match(status.textContent,/Неверное происхождение/);
  Object.assign(entry,saved);
 }
 const hash=entry.files_sha256['result.json'];entry.files_sha256['result.json']='0'.repeat(64);await context.restoreFromArchive();assert.equal(requests.length,1);assert.match(status.textContent,/Хэш/);entry.files_sha256['result.json']=hash;
 for(const key of Object.keys(integrity))delete entry[key];fetched.length=0;await context.restoreFromArchive();
 assert.equal(requests.length,1);assert.equal(fetched.length,1);assert.match(status.textContent,/Не указано происхождение попытки/);Object.assign(entry,integrity);
 entry.run_attempt=1;await context.restoreFromArchive();assert.equal(requests.length,1);assert.match(status.textContent,/Неверное происхождение/);
});
