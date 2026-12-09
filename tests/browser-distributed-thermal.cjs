const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),ui=require('../distributed_thermal_ui.js');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'distributed-browser'),required=process.argv[3],dir=path.join(root,'studies/distributed-thermal');
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.png':'image/png'};
const server=http.createServer((req,res)=>{const p=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let b;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));b=await chromium.launch({headless:true});
 const p=await b.newPage({viewport:{width:1440,height:1000},acceptDownloads:true}),errors=[];p.on('pageerror',e=>errors.push(e.message));await p.route('https://api.github.com/**',r=>r.fulfill({json:{workflow_runs:[]}}));
 await p.goto('http://127.0.0.1:'+server.address().port+'/index.html#studies');await p.locator('#studyDistributedThermalLink').click();
 const ix=fs.existsSync(path.join(dir,'index.json'))?ui.validateIndex(JSON.parse(fs.readFileSync(path.join(dir,'index.json')))):{entries:[]};
 if(required)assert.ok(ix.entries.some(e=>String(e.run_id)===required),'Requested publication missing');
 if(!ix.entries.length){await p.waitForFunction(()=>document.getElementById('distArchiveStatus').textContent.includes('пока нет'));assert(!(await p.locator('#distArchiveContent').isVisible()));}
 else{
  await p.locator('#distArchiveContent').waitFor({state:'visible'});const entries=required?ix.entries.filter(e=>String(e.run_id)===required):ix.entries.slice(0,3);
  for(const e of entries){
   const pub=ui.validatePublication(JSON.parse(fs.readFileSync(path.join(dir,e.path))),e);
   await p.locator('#distA').selectOption(e.id);await p.locator('#distArchiveContent').waitFor({state:'visible'});
   await p.waitForFunction(src=>{const i=document.getElementById('distImageA');return i&&i.getAttribute('src')===src&&i.complete&&i.naturalWidth>500;},'./studies/distributed-thermal/'+e.id+'/temperature.png');
   assert.equal(await p.locator('#distViewA a[download][href$=".pdf"]').getAttribute('href'),'./reports/thermal/'+e.id+'.pdf');
   const jsonLink=p.locator('#distViewA a[download][href$="/result.json"]');
   assert.equal(await jsonLink.getAttribute('href'),'./studies/distributed-thermal/'+e.path);
   const [download]=await Promise.all([p.waitForEvent('download'),jsonLink.click()]);
   assert.equal(download.suggestedFilename(),'ipb-thermal-'+e.id.replaceAll('/','-')+'-result.json');
   assert.deepEqual(fs.readFileSync(await download.path()),fs.readFileSync(path.join(dir,e.path)),'Downloaded thermal JSON must preserve the complete publication bytes');
   assert.equal(await p.locator('#distRegionsA tbody tr').count(),6);assert.equal(await p.locator('#distHistoryA tbody tr').count(),pub.result.history.length);
   await p.locator('#distMapA').selectOption('metal-detail');
   await p.waitForFunction(src=>{const i=document.getElementById('distImageA');return i&&i.getAttribute('src')===src&&i.complete&&i.naturalWidth>500;},'./studies/distributed-thermal/'+e.id+'/metal-detail.png');
  }
  await p.locator('#distB').selectOption(ix.entries[Math.min(1,ix.entries.length-1)].id);
  await p.locator('#distArchiveContent').waitFor({state:'visible'});
  assert.equal(await p.locator('#distCompare tbody tr').count(),6);
  await p.waitForFunction(()=>['distImageA','distImageB'].every(id=>{const i=document.getElementById(id);return i&&i.complete&&i.naturalWidth>500;}));
  await p.screenshot({path:path.join(out,'distributed.png'),fullPage:true});
 }
 assert.deepEqual(errors,[]);console.log('Distributed thermal browser verified; '+ix.entries.length+' publications');
 }finally{await b?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
