// One coherent Pages release per live test. No response substitution.
// Retries are confined to release propagation before any download click.
'use strict';
const assert=require('node:assert/strict'),crypto=require('node:crypto');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const PAGES=['index.html','distributed-thermal.html','network-results.html','shell-network-thermal.html','calculations.html'];
const INDEXES=['reports/index.json','results/index.json','studies/distributed-thermal/index.json','studies/networks/index.json','studies/shell-network-thermal/index.json'];
const PAGE_INDEXES={
 'index.html':['results/index.json'],
 'distributed-thermal.html':['studies/distributed-thermal/index.json'],
 'network-results.html':['studies/networks/index.json'],
 'shell-network-thermal.html':['studies/shell-network-thermal/index.json'],
 'calculations.html':INDEXES
};
const pause=ms=>new Promise(r=>setTimeout(r,ms));
class ReleaseMismatch extends Error{}
function check(ok,message){if(!ok)throw new ReleaseMismatch(message);}
const safe=v=>typeof v==='string'&&/^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*$/.test(v)&&v.split('/').every(p=>p!=='.'&&p!=='..');
function validateRelease(m,expected=''){
 check(m?.schema==='ipb-site-release-v1'&&/^[a-f0-9]{40}$/.test(m.generator_sha),'Missing release inventory');
 check(!expected||m.generator_sha===expected,'Deployment not yet visible: '+m.generator_sha+' (expected '+expected+')');
 check(m.files_sha256&&typeof m.files_sha256==='object'&&!Array.isArray(m.files_sha256)&&m.page_scripts&&typeof m.page_scripts==='object','Incomplete release inventory');
 for(const [p,h] of Object.entries(m.files_sha256))check(safe(p)&&typeof h==='string'&&/^[a-f0-9]{64}$/.test(h),'Invalid release file/hash: '+p);
 for(const p of INDEXES)check(Object.hasOwn(m.files_sha256,p),'Missing release index: '+p);
 for(const p of PAGES)check(Object.hasOwn(m.page_scripts,p)&&m.page_scripts[p]?.length>0&&Object.hasOwn(m.files_sha256,p),'Missing release page: '+p);
 for(const [p,refs] of Object.entries(m.page_scripts)){
  check(safe(p)&&p.endsWith('.html')&&Object.hasOwn(m.files_sha256,p)&&Array.isArray(refs),'Invalid release page inventory');
  for(const ref of refs){
   const match=typeof ref==='string'&&/^([A-Za-z0-9_-]+\.js)\?v=([a-f0-9]{16})$/.exec(ref);
   check(match&&Object.hasOwn(m.files_sha256,match[1])&&m.files_sha256[match[1]].startsWith(match[2]),'Script reference does not match release: '+ref);
  }
 }
 return m;
}
function relative(site,url){
 const base=new URL(site),u=new URL(url);
 if(u.origin!==base.origin||!u.pathname.startsWith(base.pathname))return null;
 return u.pathname.slice(base.pathname.length);
}
function verifyBytes(m,path,bytes){
 check(Object.hasOwn(m.files_sha256,path),'File absent from release: '+path);
 const actual=sha(bytes);check(actual===m.files_sha256[path],'Mixed release: '+path+' ('+actual+' != '+m.files_sha256[path]+')');
}
async function request(context,site,path){
 const response=await context.request.get(new URL(path,site).href,{headers:{'Cache-Control':'no-cache'},maxRedirects:0,timeout:15000});
 check(response.status()===200,'Release HTTP '+response.status()+': '+path);
 return response.body();
}
async function readRelease(context,site,expected){
 const bytes=await request(context,site,'site-release.json');
 let m;
 try{m=JSON.parse(bytes);}catch(e){throw new ReleaseMismatch('Release inventory is not JSON');}
 return {manifest:validateRelease(m,expected),bytes};
}
async function waitForRelease(context,site,expected='',options={}){
 // All five actual page types, their versioned script requests and four
 // source indexes + report index must agree with the same byte inventory.
 // Only release-readiness failures can retry; no calculation assertions here.
 const attempts=options.attempts??18,delay=options.delay??5000;
 let last;
 for(let n=0;n<attempts;n++){
  try{
   const release=await readRelease(context,site,expected),m=release.manifest;
   const paths=[...new Set([...PAGES,...INDEXES,...PAGES.flatMap(p=>m.page_scripts[p]),...Object.keys(m.files_sha256).filter(p=>/\.(pdf|png)$/.test(p))])];
   // Bounded concurrent requests; use the actual script version query.
   for(let i=0;i<paths.length;i+=8)await Promise.all(paths.slice(i,i+8).map(async p=>{
    verifyBytes(m,p.split('?')[0],await request(context,site,p));
   }));
   const end=await readRelease(context,site,expected);
   check(release.bytes.equals(end.bytes),'Release changed during readiness check');
   return release;
  }catch(e){
   last=e;console.log('Release readiness '+(n+1)+'/'+attempts+': '+e.message);
   if(n+1<attempts)await pause(delay);
  }
 }
 throw new Error('Pages did not expose one coherent release before capture: '+last?.message);
}
function observe(page,site,release,pageName){
 const m=release.manifest,pending=[],seen=new Set(),errors=[];
 page.on('response',response=>{
  const path=relative(site,response.url());
  if(path===null||!Object.hasOwn(m.files_sha256,path))return;
  // The response, not a separate request client or an injected replacement,
  // must match. Defer errors until the caller awaits the guard.
  const work=(async()=>{
   check(response.status()===200,'Browser release HTTP '+response.status()+': '+path);
   if(path.endsWith('.js')){
    const query=new URL(response.url()).search;
    check(query==='?v='+m.files_sha256[path].slice(0,16),'Browser used wrong script version: '+path+query);
   }
   verifyBytes(m,path,await response.body());seen.add(path);
  })().catch(e=>errors.push(e instanceof ReleaseMismatch?e:new ReleaseMismatch('Unreadable browser release file: '+path+'; '+e.message)));
  pending.push(work);
 });
 const required=[pageName,...m.page_scripts[pageName].map(s=>s.split('?')[0]),...PAGE_INDEXES[pageName]];
 return {async assertCoherent(requireAll=true){
  for(let i=0;i<pending.length;i++)await pending[i];
  if(errors.length)throw errors[0];
  if(requireAll)for(const p of required)check(seen.has(p),'Browser did not load required release file: '+p);
 },seen,errors};
}
async function openCoherentPage(browser,site,release,url,ready,options={}){
 const pageName=relative(site,url);
 check(PAGES.includes(pageName),'Unknown live page '+pageName);
 let last;
 for(let n=0;n<(options.attempts??3);n++){
  const page=await browser.newPage({acceptDownloads:true});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const guard=observe(page,site,release,pageName);
  try{
   const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:30000});
   check(response?.status()===200,'Page navigation HTTP '+response?.status());
   await guard.assertCoherent(false);
   try{await ready(page);}catch(e){
    // A timeout alone is not grounds for a retry. Only proven mismatch of
    // the actual response bytes is. Preserve real page/selector failures.
    await guard.assertCoherent(false);throw e;
   }
   await guard.assertCoherent();
   assert.deepEqual(errors,[]);
   return {page,guard,errors};
  }catch(e){
   await page.close();
   if(!(e instanceof ReleaseMismatch))throw e;
   last=e;console.log('Retry navigation before capture: '+pageName+': '+e.message);
   if(n+1<(options.attempts??3))await pause(options.delay??3000);
  }
 }
 throw new Error('No coherent browser navigation: '+last?.message);
}
async function assertSameRelease(context,site,release){
 const end=await readRelease(context,site,release.manifest.generator_sha);
 assert(release.bytes.equals(end.bytes),'Deployment changed during native download test');
 for(const p of INDEXES)verifyBytes(release.manifest,p,await request(context,site,p));
}
module.exports={PAGES,INDEXES,PAGE_INDEXES,ReleaseMismatch,validateRelease,verifyBytes,relative,waitForRelease,openCoherentPage,assertSameRelease,sha};
