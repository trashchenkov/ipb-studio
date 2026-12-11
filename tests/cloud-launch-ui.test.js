const test=require('node:test'),assert=require('node:assert/strict');
const api=require('../cloud_launch_ui.js');
const sample={schema:'ipb-cloud-dispatch-receipt-v1',repository:api.REPO,workflow:api.WORKFLOW,ref:'main',api_version:'2026-03-10',
 run_id:123,run_url:'https://github.com/'+api.REPO+'/actions/runs/123',kind:'femm_harmonic',publish_result:false,
 request_sha256:'a'.repeat(64),request_bytes:100,submitted_at:'2026-12-11T00:00:00Z',status:'dispatch_accepted'};
test('local receipt is strict tracking identity and exact remote run metadata',()=>{
 assert.deepEqual(api.parseReceipt(sample),sample);
 for(const patch of [{repository:'other/repo'},{run_url:'https://example.org/'},{run_id:'123'},{status:'dispatch_pending_or_unknown'},{publish_result:'false'},{request_bytes:60001},{request_sha256:'x'}])
  assert.throws(()=>api.parseReceipt({...sample,...patch}));
 const r={id:123,path:'.github/workflows/'+api.WORKFLOW,event:'workflow_dispatch',head_branch:'main',head_repository:{full_name:api.REPO},run_attempt:1,status:'queued'};
 assert.equal(api.exactRun(r,123).id,123);
 for(const patch of [{id:124},{path:'.github/workflows/femm.yml'},{event:'push'},{head_branch:'test'}])
  assert.throws(()=>api.exactRun({...r,...patch},123));
});
test('request export measures UTF-8 bytes, not JS code units',()=>{
 assert.equal(api.requestText({a:1}),JSON.stringify({a:1},null,2));
 assert.throws(()=>api.requestText({a:'я'.repeat(31000)}),/60 000/);
});

test('receipt time uses the same strict calendar/offset rules as archive provenance',()=>{
 for(const submitted_at of ['2026-02-29T00:00:00Z','2026-12-11T24:00:00Z','2026-12-11T00:00:00+00:60','2026-12-11T00:00:00','2026-12-11','0000-01-01T00:00:00Z'])
  assert.throws(()=>api.parseReceipt({...sample,submitted_at}));
 assert.equal(api.parseReceipt({...sample,submitted_at:'2026-12-11T10:35:00.123456+03:00'}).submitted_at,'2026-12-11T10:35:00.123456+03:00');
});
