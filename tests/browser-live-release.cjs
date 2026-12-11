// Local real-Chromium simulation of a mixed edge release. No live claims.
'use strict';
const assert=require('node:assert/strict'),http=require('node:http'),path=require('node:path'),fs=require('node:fs');
const {chromium}=require('playwright'),r=require('./live-site-release.cjs');
const out=path.resolve(process.argv[2]||'browser/live-release');
(async()=>{let browser;let server;try{
 fs.mkdirSync(out,{recursive:true});
 const bytes={},files={},page_scripts={};
 function put(k,v){bytes[k]=Buffer.from(v);files[k]=r.sha(bytes[k]);}
 put('core.js','globalThis.loadedRelease="new";');
 const ref='core.js?v='+files['core.js'].slice(0,16);
 for(const p of r.PAGES){
  const indexes=r.PAGE_INDEXES[p];
  put(p,'<!doctype html><meta charset="utf-8"><script src="./'+ref+'"></script>'+
    '<script>Promise.all('+JSON.stringify(indexes)+'.map(x=>fetch(x))).then(()=>window.ready=true)</script><p>Ready</p>');
  page_scripts[p]=[ref];
 }
 for(const i of r.INDEXES)put(i,'{}');
 const manifest={schema:'ipb-site-release-v1',generator_sha:'a'.repeat(40),files_sha256:files,page_scripts};
 bytes['site-release.json']=Buffer.from(JSON.stringify(manifest));
 let mixedPage=0,mixedScript=0,actualNavigations=0;
 server=http.createServer((req,res)=>{
  const u=new URL(req.url,'http://localhost'),p=u.pathname.slice(1);
  if(!Object.hasOwn(bytes,p)){res.writeHead(404);res.end();return;}
  let body=bytes[p];
  if(p==='distributed-thermal.html'&&!u.search&&mixedPage++===0)body=Buffer.from('<p>old page on edge</p>');
  if(p==='distributed-thermal.html'&&u.search)actualNavigations++;
  if(p==='core.js'&&actualNavigations===1&&mixedScript++===0)body=Buffer.from('globalThis.loadedRelease="old";');
  res.setHeader('Content-Type',p.endsWith('.js')?'text/javascript':p.endsWith('.html')?'text/html; charset=utf-8':'application/json');
  res.end(body);
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const site='http://127.0.0.1:'+server.address().port+'/';
 browser=await chromium.launch({headless:true});
 const context=await browser.newContext();
 const release=await r.waitForRelease(context,site,'a'.repeat(40),{attempts:3,delay:10});
 const selected=site+'distributed-thermal.html?id=exact';
 const {page,guard}=await r.openCoherentPage(browser,site,release,selected,async p=>{
  await p.waitForFunction(()=>window.ready===true);
  assert.equal(await p.evaluate(()=>window.loadedRelease),'new');
 },{attempts:3,delay:10});
 assert.equal(actualNavigations,2,'only the inconsistent first navigation is retried');
 await guard.assertCoherent();await r.assertSameRelease(context,site,release);
 await page.screenshot({path:path.join(out,'coherent.png')});await page.close();
 const before=actualNavigations;
 await assert.rejects(r.openCoherentPage(browser,site,release,selected,async p=>{
  await p.waitForFunction(()=>window.ready===true);
  throw Error('real failure must remain red');
 },{attempts:3,delay:10}),/real failure must remain red/);
 assert.equal(actualNavigations,before+1);
 console.log('Real Chromium release guard: stale HTML readiness, stale script navigation, coherent retry, and unmasked real failure passed.');
 }finally{await browser?.close();server?.close();}})().catch(e=>{console.error(e);process.exitCode=1});
