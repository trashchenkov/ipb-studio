const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const ui=require('../network_results_ui.js');
const source=()=>JSON.parse(fs.readFileSync(path.join(__dirname,'../studies/networks/index.json')));

test('Exact repeat publications have one visible result and all source IDs resolve',()=>{
 const ix=source(),grouped=ui.groupIndex(ix);
 assert.equal(grouped.entries.length,new Set(ix.entries.map(e=>e.kind+':'+e.result_sha256)).size);
 assert.equal(grouped.canonicalIds.size,ix.entries.length);
 for(const e of ix.entries){
  const id=grouped.canonicalIds.get(e.id),canonical=grouped.entries.find(e=>e.id===id);
  assert.equal(e.result_sha256,canonical.result_sha256);
  assert.equal(e.kind,canonical.kind);
  assert.ok(grouped.sources.get(id).some(s=>s.id===e.id));
 }
 for(const caseName of ['angles-one-attachment','angles-all-stations','circular-open-middle']){
  const canonical='run-48099657187/'+caseName;
  const original=ix.entries.find(e=>e.id===canonical);
  const expected=ix.entries.filter(e=>e.kind===original.kind&&e.result_sha256===original.result_sha256).map(e=>e.id).sort();
  assert.deepEqual(grouped.sources.get(canonical).map(e=>e.id).sort(),expected);
  for(const run of [48099657187,48116569311,48116831967])
   assert.equal(grouped.canonicalIds.get('run-'+run+'/'+caseName),canonical);
 }
});

test('Grouping accepts legacy indexes and is independent of publication order',()=>{
 const ix=source();for(const e of ix.entries)delete e.duplicate_of;
 const expected=ui.groupIndex(ix).entries.map(e=>e.id);
 ix.entries.reverse();assert.deepEqual(ui.groupIndex(ix).entries.map(e=>e.id),expected);
});

test('Only byte-identical results are grouped and contradictory aliases are rejected',()=>{
 const ix=source(),e=ix.entries.find(e=>e.run_id===48116831967);
 const count=ui.groupIndex(ix).entries.length;
 delete e.duplicate_of;e.result_sha256='0'.repeat(64);
 assert.equal(ui.groupIndex(ix).entries.length,count+1);
 const invalid=source(),bad=invalid.entries.find(e=>e.run_id===48116831967);
 bad.duplicate_of='run-1/missing';assert.throws(()=>ui.groupIndex(invalid));
 const conflict=source();conflict.entries.find(e=>e.run_id===48116831967).total_losses_W+=1;
 assert.throws(()=>ui.groupIndex(conflict));
});

test('attempt-qualified results preserve each source while grouping exact repeated content',()=>{
 const legacy=source().entries.find(e=>e.kind==='shell'&&!e.source_provenance_version),first={...legacy,run_id:42,run_attempt:1,workflow_run_attempt:1,id:'run-42/attempt-1/user',case:'user',path:'run-42/attempt-1/user/result.json'};
 delete first.duplicate_of;
 const second={...first,run_attempt:2,workflow_run_attempt:2,id:'run-42/attempt-2/user',path:'run-42/attempt-2/user/result.json',duplicate_of:first.id};
 const ix={schema:'ipb-network-index-v1',entries:[second,first]},grouped=ui.groupIndex(ix);
 assert.deepEqual(grouped.entries.map(e=>e.id),[first.id]);
 assert.equal(grouped.canonicalIds.get(second.id),first.id);
 assert.deepEqual(grouped.sources.get(first.id).map(e=>e.run_attempt),[1,2]);
 for(const change of [{run_attempt:1},{workflow_run_attempt:3},{run_attempt:undefined,workflow_run_attempt:undefined},{path:'run-42/attempt-1/user/result.json'}])
  assert.throws(()=>ui.validateIndex({...ix,entries:[{...second,...change}]}));
});

test('a duplicate network cannot hide a broken v2 source behind a valid original',()=>{
 const ix=source(),e=ix.entries.find(x=>x.duplicate_of&&x.id.includes('/attempt-'));
 const repository='trashchenkov/ipb-studio',url=`https://github.com/${repository}/actions/runs/${e.run_id}/attempts/${e.run_attempt}`;
 Object.assign(e,{repository,source_provenance_version:2,source_run_url:url});
 assert.equal(ui.groupIndex(ix).canonicalIds.get(e.id),e.duplicate_of);
 for(const change of [{source_provenance_version:'2'},{source_provenance_version:3},{created_at:'2026-02-29T00:00:00Z'},
  {source_run_url:url.split('/attempts/')[0]},{source_run_url:url+'0'},{repository:'another/repo'},{run_url:url+'?x=1'}]){
  const bad=structuredClone(ix);
  Object.assign(bad.entries.find(x=>x.id===e.id),change);
  assert.throws(()=>ui.groupIndex(bad));
 }
 for(const key of ['created_at','source_run_url','source_provenance_version']){
  const bad=structuredClone(ix);
  delete bad.entries.find(x=>x.id===e.id)[key];
  assert.throws(()=>ui.groupIndex(bad));
 }
});
