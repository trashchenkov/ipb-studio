const test=require('node:test'),assert=require('node:assert/strict'),{EventEmitter}=require('node:events');
const r=require('./live-site-release.cjs');
const site='https://example.test/ipb/';
function fixture(){
 const bytes={},files={},page_scripts={};
 const put=(p,b)=>{bytes[p]=Buffer.from(b);files[p]=r.sha(bytes[p]);};
 put('core.js','current script');const ref='core.js?v='+files['core.js'].slice(0,16);
 for(const p of r.PAGES){put(p,'current '+p);page_scripts[p]=[ref];}
 for(const p of r.INDEXES)put(p,'{}');
 put('reports/femm/run-1.pdf','current PDF');
 put('studies/distributed-thermal/run-3/attempt-1/user/temperature.png','current distributed map');
 put('studies/shell-network-thermal/run-2/user/001/temperature.png','current PNG');
 const manifest={schema:'ipb-site-release-v1',generator_sha:'a'.repeat(40),files_sha256:files,page_scripts};
 return {bytes,manifest,release:{manifest,bytes:Buffer.from(JSON.stringify(manifest))},ref};
}
test('release readiness rejects mixed bytes and waits for all five pages and versioned assets',async()=>{
 const f=fixture();let old=1,requests=[];
 const context={request:{get:async url=>{
  const u=new URL(url),p=u.pathname.slice('/ipb/'.length);requests.push(p+u.search);
  const body=p==='site-release.json'?f.release.bytes:p==='distributed-thermal.html'&&old--===1?Buffer.from('old HTML'):f.bytes[p];
  return {status:()=>200,body:async()=>body};
 }}};
 const ready=await r.waitForRelease(context,site,'a'.repeat(40),{attempts:2,delay:0});
 assert.equal(ready.manifest.generator_sha,'a'.repeat(40));assert(requests.includes(f.ref));
 assert(requests.filter(p=>p==='distributed-thermal.html').length>=2);
 assert.throws(()=>r.validateRelease(f.manifest,'b'.repeat(40)),r.ReleaseMismatch);
 assert.throws(()=>r.verifyBytes(f.manifest,'core.js',Buffer.from('stale')),r.ReleaseMismatch);
});
test('browser retry only handles proven pre-download version mismatch, never an ordinary ready assertion',async()=>{
 const f=fixture();let pages=0,readyCalls=0;
 const browser={newPage:async()=>{
  const i=++pages,p=new EventEmitter();p.close=async()=>{};
  p.goto=async url=>{
   const name=r.relative(site,url);
   for(const [file,body,query] of [[name,i===1?Buffer.from('old page'):f.bytes[name],''],
     ['core.js',f.bytes['core.js'],'?v='+f.manifest.files_sha256['core.js'].slice(0,16)],
     ['studies/distributed-thermal/index.json',f.bytes['studies/distributed-thermal/index.json'],'']]){
    p.emit('response',{url:()=>site+file+query,status:()=>200,body:async()=>body});
   }
   return {status:()=>200};
  };return p;
 }};
 const url=site+'distributed-thermal.html?id=run-1';
 const result=await r.openCoherentPage(browser,site,f.release,url,async()=>{readyCalls++;},{attempts:2,delay:0});
 assert.equal(pages,2);assert.equal(readyCalls,1);assert(result.guard.seen.has('core.js'));
 await assert.rejects(r.openCoherentPage(browser,site,f.release,url,async()=>{throw Error('real selector failure');},{attempts:3,delay:0}),/real selector failure/);
 assert.equal(pages,3);
});

test('readiness retries stale binary artifacts before native clicks',async()=>{
 const f=fixture(),pdf='reports/femm/run-1.pdf',png='studies/shell-network-thermal/run-2/user/001/temperature.png';
 let stale=true;const requests=[];
 const context={request:{get:async url=>{
  const p=new URL(url).pathname.slice('/ipb/'.length);requests.push(p);
  const body=p==='site-release.json'?f.release.bytes:p===pdf&&stale?(stale=false,Buffer.from('old PDF')):f.bytes[p];
  return {status:()=>200,body:async()=>body};
 }}};
 await r.waitForRelease(context,site,'a'.repeat(40),{attempts:2,delay:0});
 assert.equal(requests.filter(p=>p===pdf).length,2);assert(requests.includes(png));
});

test('readiness retries stale distributed map',async()=>{
 const f=fixture(),png='studies/distributed-thermal/run-3/attempt-1/user/temperature.png';
 let stale=true,requests=0;
 const context={request:{get:async url=>{
  const p=new URL(url).pathname.slice('/ipb/'.length);
  if(p===png)requests++;
  const body=p==='site-release.json'?f.release.bytes:p===png&&stale?(stale=false,Buffer.from('old distributed map')):f.bytes[p];
  return {status:()=>200,body:async()=>body};
 }}};
 await r.waitForRelease(context,site,'a'.repeat(40),{attempts:2,delay:0});
 assert.equal(requests,2);
});
