const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const thermal=require('../shell_network_thermal_ui.js');
const html=fs.readFileSync('index.html','utf8');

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
   kind:kind==='network'?'shell':'femm_shell_network_thermal',result_sha256:hash,files_sha256:{'result.json':hash}};
  const status={textContent:''},requests=[],context=vm.createContext({
   window:{location:{search:'?restore='+encodeURIComponent(kind+':'+entry.id)}},URLSearchParams,TextDecoder,crypto:crypto.webcrypto,
   show(){},canonical:x=>x,job:()=>({}),readDistributedSettings:()=>({}),$:id=>id==='restoreCalculationStatus'?status:{value:''},
   restoreCalculationRequest:request=>{requests.push(request);},
   fetch:async url=>url.endsWith('index.json')?{ok:true,json:async()=>({schema:kind==='network'?'ipb-network-index-v1':'ipb-shell-network-thermal-index-v1',entries:[entry]})}:
    {ok:true,arrayBuffer:async()=>body.buffer}
  });
  vm.runInContext(html.slice(start,end),context);await context.restoreFromArchive();
  assert.equal(requests.length,1);assert.deepEqual(JSON.parse(JSON.stringify(requests[0])),{attempt:2});
  entry.run_attempt=1;await context.restoreFromArchive();
  assert.equal(requests.length,1);assert.match(status.textContent,/Неверное происхождение/);
 }
});
