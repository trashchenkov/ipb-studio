const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const ui=require('../network_results_ui.js');
const source=()=>JSON.parse(fs.readFileSync(path.join(__dirname,'../studies/networks/index.json')));

test('Exact repeat publications have one visible result and all source IDs resolve',()=>{
 const ix=source(),grouped=ui.groupIndex(ix);
 assert.equal(grouped.entries.length,5);
 assert.equal(grouped.canonicalIds.size,ix.entries.length);
 for(const e of ix.entries){
  const id=grouped.canonicalIds.get(e.id),canonical=grouped.entries.find(e=>e.id===id);
  assert.equal(e.result_sha256,canonical.result_sha256);
  assert.equal(e.kind,canonical.kind);
  assert.ok(grouped.sources.get(id).some(s=>s.id===e.id));
 }
 for(const caseName of ['angles-one-attachment','angles-all-stations','circular-open-middle']){
  const canonical='run-48099657187/'+caseName;
  assert.equal(grouped.sources.get(canonical).length,3);
  assert.equal(grouped.canonicalIds.get('run-48116831967/'+caseName),canonical);
 }
});

test('Grouping accepts legacy indexes and is independent of publication order',()=>{
 const ix=source();for(const e of ix.entries)delete e.duplicate_of;
 const expected=ui.groupIndex(ix).entries.map(e=>e.id);
 ix.entries.reverse();assert.deepEqual(ui.groupIndex(ix).entries.map(e=>e.id),expected);
});

test('Only byte-identical results are grouped and contradictory aliases are rejected',()=>{
 const ix=source(),e=ix.entries.find(e=>e.run_id===48116831967);
 delete e.duplicate_of;e.result_sha256='0'.repeat(64);
 assert.equal(ui.groupIndex(ix).entries.length,6);
 const invalid=source(),bad=invalid.entries.find(e=>e.run_id===48116831967);
 bad.duplicate_of='run-1/missing';assert.throws(()=>ui.groupIndex(invalid));
 const conflict=source();conflict.entries.find(e=>e.run_id===48116831967).total_losses_W+=1;
 assert.throws(()=>ui.groupIndex(conflict));
});
