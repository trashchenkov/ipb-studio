const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]||'.'),out=path.resolve(process.argv[3]||'network-browser'),required=process.argv[4],requiredAttempt=process.argv[5],dir=path.join(root,'studies/networks');
assert(!requiredAttempt||required&&/^[1-9][0-9]*$/.test(requiredAttempt),'An attempt requires a valid source run');
const matches=e=>String(e.run_id)===required&&(!requiredAttempt||String(e.run_attempt)===requiredAttempt);
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.pdf':'application/pdf'};
const server=http.createServer((req,res)=>{const p=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let b;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));b=await chromium.launch({headless:true});
 const p=await b.newPage({viewport:{width:1440,height:1000},acceptDownloads:true}),errors=[];p.on('pageerror',e=>errors.push(e.message));await p.route('https://api.github.com/**',r=>r.fulfill({json:{workflow_runs:[]}}));
 await p.goto('http://127.0.0.1:'+server.address().port+'/network-results.html');
 const ix=fs.existsSync(path.join(dir,'index.json'))?JSON.parse(fs.readFileSync(path.join(dir,'index.json'))):{entries:[]};
 if(required)assert.ok(ix.entries.some(matches),'No publication of the exact requested run and attempt');
 if(!ix.entries.length){await p.waitForFunction(()=>document.getElementById('netStatus').textContent.includes('пока нет'));return;}
 await p.locator('#netContent').waitFor({state:'visible'});
 const grouped=require(path.join(root,'network_results_ui.js')).groupIndex(ix);
 assert.equal(await p.locator('#netSelect option').count(),grouped.entries.length);
 assert.equal(grouped.entries.length,new Set(ix.entries.map(e=>e.kind+':'+e.result_sha256)).size);
 const entries=required?ix.entries.filter(matches):ix.entries;
 for(const original of entries){
  const e=grouped.entries.find(e=>e.id===grouped.canonicalIds.get(original.id));assert.ok(e);
  if(original.id!==e.id){
   await p.goto('http://127.0.0.1:'+server.address().port+'/network-results.html?id='+encodeURIComponent(original.id));
   await p.locator('#netContent').waitFor({state:'visible'});
   assert.equal(await p.locator('#netSelect').inputValue(),e.id);
   const source='https://github.com/trashchenkov/ipb-studio/actions/runs/'+original.run_id+(original.run_attempt===undefined?'':'/attempts/'+original.run_attempt);
   assert.equal(await p.locator('#netLinks a').filter({hasText:'Повторный запуск #'+original.run_id}).evaluateAll((links,url)=>links.filter(a=>a.href===url).length,source),1);
  }
  await p.locator('#netSelect').selectOption(e.id);
  await p.waitForFunction(r=>document.getElementById('netStatus').textContent.includes('#'+r),e.run_id);
  await p.waitForFunction(id=>document.querySelector('#netLinks a[download][href$=".pdf"]')?.getAttribute('href')==='./reports/network/'+id+'.pdf',e.id);
  const jsonLink=p.locator('#netLinks a[download][href$="/result.json"]');
  assert.equal(await jsonLink.getAttribute('href'),'./studies/networks/'+e.path);
  const [download]=await Promise.all([p.waitForEvent('download'),jsonLink.click()]);
  assert.equal(download.suggestedFilename(),'ipb-network-'+e.id.replaceAll('/','-')+'-result.json');
  assert.deepEqual(fs.readFileSync(await download.path()),fs.readFileSync(path.join(dir,e.path)),'Downloaded network JSON must preserve the selected public result bytes');
  const result=JSON.parse(fs.readFileSync(path.join(dir,e.path)));
  assert.equal(await p.locator('#netSections tbody tr').count(),e.section_count);
  for(const s of result.sections){
   await p.locator('#netSection').selectOption(String(s.index));
   await p.waitForFunction(k=>document.getElementById('netFieldInfo').textContent.startsWith('Участок '+k+';'),s.index);
   assert.equal(await p.locator('#netForces tbody tr').count(),e.kind==='return'?7:6);
   const img=await p.locator('#netField').evaluate(c=>c.toDataURL());assert(img.length>3000);
  }
  if(fs.existsSync(path.join(root,'reports/index.json'))){
   const url=await p.locator('#netLinks a[download][href$=".pdf"]').getAttribute('href');
   const res=await p.request.get(new URL(url,p.url()).href);
   assert.equal(res.status(),200);assert.equal((await res.body()).subarray(0,5).toString(),'%PDF-');
   if(original.id!==e.id){
    const previous=await p.request.get(new URL('./reports/network/'+original.id+'.pdf',p.url()).href);
    assert.equal(previous.status(),200);assert.equal((await previous.body()).subarray(0,5).toString(),'%PDF-');
   }
  }
  await p.screenshot({path:path.join(out,e.run_id+'-'+e.case+'.png'),fullPage:true});
 }
 assert.deepEqual(errors,[]);console.log('Verified network archive cases: '+entries.length);
 }finally{await b?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
