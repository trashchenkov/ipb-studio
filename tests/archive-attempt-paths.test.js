const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const thermal=require('../shell_network_thermal_ui.js');
const archive=require('../study_archive_ui.js');
const html=fs.readFileSync('index.html','utf8');
const project='trashchenkov/ipb-studio';
function exact(e){
 return {...e,source_provenance_version:2,repository:project,created_at:'2026-12-09T10:15:36Z',source_run_url:archive.sourceURL(e)};
}
function invalid(e){
 const url=e.source_run_url;
 const {source_provenance_version,source_run_url,repository,...legacy}=e;
 return [
  {source_run_url:url.replace(/\/attempts\/\d+$/,'')},{source_run_url:url+'/extra'},
  {source_run_url:url.replace(project,'other/project')},{source_run_url:url+'/attempts/2'},
  {source_run_url:url.replace(/\/attempts\/\d+$/,'/attempts/99')},
  {source_run_url:undefined,run_url:url},{run_url:url+'/extra'},
  {source_provenance_version:3},{source_provenance_version:'2'},{source_provenance_version:null},
  {repository:'other/project'},{created_at:null},{created_at:'2026-12-10T00:00:00'},
  {created_at:'0000-02-01T00:00:00Z'},{created_at:'2026-02-29T12:00:00Z'},
  {created_at:'2026-04-31T01:00:00+03:00'},{created_at:'2026-12-09T24:00:00Z'},
  {created_at:'2026-12-10T00:00:00+24:00'},{workflow_run_id:e.run_id+1},
  {source_commit_sha:'bad'}
 ].map(change=>({...e,...change})).concat([{...legacy,source_run_url},{...legacy,repository}]);
}

test('thermal archive verifies both real legacy layouts and versioned source identity',()=>{
 const index=JSON.parse(fs.readFileSync('studies/shell-network-thermal/index.json'));
 assert.equal(thermal.validateIndex(index),index);
 for(const e of index.entries){
  const check=entry=>thermal.validateIndex({...index,entries:[entry]});
  const current=exact(e);
  check(current);
  check({...current,created_at:'2024-02-29T12:10:40.123456+03:00',run_url:current.source_run_url});
  const {repository,...withoutRepo}=current;check(withoutRepo);
  for(const changed of invalid(current))assert.throws(()=>check(changed));
 }
 const page=fs.readFileSync('shell-network-thermal.html','utf8');
 const helper='<script src="./study_archive_ui.js"></script>';
 assert(page.includes(helper)&&page.indexOf(helper)<page.indexOf('src="./shell_network_thermal_ui.js"'));
 assert(html.includes(helper)&&html.indexOf(helper)<html.indexOf('async function restoreFromArchive(){'));
});

test('thermal archive accepts separate attempts and rejects relabelled or incomplete identity',()=>{
 const original=JSON.parse(fs.readFileSync('studies/shell-network-thermal/index.json')).entries.find(e=>e.id==='run-48217775495/user');
 assert(original,'The historical publication must remain available independently of archive ordering');
 const first={...original,run_attempt:1,workflow_run_attempt:1,id:`run-${original.run_id}/attempt-1/${original.case}`};first.path=first.id+'/result.json';
 const second={...first,run_attempt:2,workflow_run_attempt:2,id:`run-${original.run_id}/attempt-2/${original.case}`};second.path=second.id+'/result.json';
 const index={schema:'ipb-shell-network-thermal-index-v1',entries:[second,first,original]};
 assert.equal(thermal.validateIndex(index),index);
 for(const change of [{run_attempt:1},{workflow_run_attempt:3},{run_attempt:0},{path:first.path}])
  assert.throws(()=>thermal.validateIndex({...index,entries:[{...second,...change}]}));
});

test('restoring each attempt uses its exact indexed path and rejects an attempt mismatch',async()=>{
 const start=html.indexOf('async function restoreFromArchive(){'),end=html.indexOf('function unifiedKind()',start);
 assert(start>0&&end>start);
 for(const kind of ['network','network-thermal']){
  const source={schema:kind==='network'?'ipb-shell-network-result-v1':'ipb-shell-network-thermal-result-v1',converged:true,requested_job:{attempt:2}};
  const body=new TextEncoder().encode(JSON.stringify(source)),hash=crypto.createHash('sha256').update(body).digest('hex');
  const entry={id:'run-123/attempt-2/user',path:'run-123/attempt-2/user/result.json',run_id:123,case:'user',run_attempt:2,workflow_run_attempt:2,status:'validated',
   kind:kind==='network'?'shell':'femm_shell_network_thermal',source_commit_sha:'a'.repeat(40),result_sha256:hash,files_sha256:{'result.json':hash}};
  let entries=[entry];
  const status={textContent:''},requests=[],fetched=[],context=vm.createContext({
   IPBStudyArchive:archive,
   window:{location:{search:'?restore='+encodeURIComponent(kind+':'+entry.id)}},URLSearchParams,TextDecoder,crypto:crypto.webcrypto,
   show(){},canonical:x=>x,job:()=>({}),readDistributedSettings:()=>({}),$:id=>id==='restoreCalculationStatus'?status:{value:''},
   restoreCalculationRequest:request=>{requests.push(request);},
   fetch:async url=>{fetched.push(url);return url.endsWith('index.json')?{ok:true,json:async()=>({schema:kind==='network'?'ipb-network-index-v1':'ipb-shell-network-thermal-index-v1',entries})}:
    {ok:true,arrayBuffer:async()=>body.buffer};}
  });
  vm.runInContext(html.slice(start,end),context);await context.restoreFromArchive();
  assert.equal(requests.length,1);assert.deepEqual(JSON.parse(JSON.stringify(requests[0])),{attempt:2});
  entry.run_attempt=1;await context.restoreFromArchive();
  assert.equal(requests.length,1);assert.match(status.textContent,/Неверное происхождение/);
  entry.run_attempt=2;
  const current=exact(entry);entries=[current];await context.restoreFromArchive();
  assert.equal(requests.length,2,status.textContent);
  if(kind==='network'){
   for(const key of ['run_attempt','workflow_run_attempt','repository']){
    const stripped={...current};delete stripped[key];entries=[stripped];fetched.length=0;
    await context.restoreFromArchive();assert.equal(requests.length,2);assert.equal(fetched.length,1);
    assert.match(status.textContent,/Неверное происхождение/);
   }
   assert.throws(()=>archive.networkSource({...current,id:'run-123/user',path:'run-123/user/result.json'}));
  }
  for(const changed of invalid(current)){
   fetched.length=0;entries=[changed];await context.restoreFromArchive();
   assert.equal(requests.length,2);
   assert.match(status.textContent,/Неверное происхождение/);
   assert.equal(fetched.length,1,'reject malformed provenance before fetching a payload');
  }
  entries=[entry,current];await context.restoreFromArchive();
  assert.equal(requests.length,2);assert.match(status.textContent,/неоднозначна/);
 }
});
