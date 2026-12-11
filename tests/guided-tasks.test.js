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
