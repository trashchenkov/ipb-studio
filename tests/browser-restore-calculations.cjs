const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'browser/restore-calculations');
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.png':'image/png'};
const server=http.createServer((req,res)=>{const p=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let b;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port+'/';
 b=await chromium.launch({headless:true});const p=await b.newPage({viewport:{width:1440,height:1000}}),errors=[];p.on('pageerror',e=>errors.push(e.message));await p.route('https://api.github.com/**',r=>r.fulfill({json:{workflow_runs:[]}}));
 await p.context().grantPermissions(['clipboard-read','clipboard-write'],{origin:base});
 const femmIndex=JSON.parse(fs.readFileSync(path.join(root,'results/index.json')));
 const femmRecords=femmIndex.runs.map(entry=>({entry,record:JSON.parse(fs.readFileSync(path.join(root,entry.path)))}));
 for(const mode of ['harmonic','fault','coupled']){
  const fixture=femmRecords.find(({record})=>{
   const request=record.requested_job||record.job;
   return (request.thermal?.mode==='steady_coupled'?'coupled':request.fault_case?.type==='harmonic_section'?'fault':'harmonic')===mode;
  });
  assert(fixture,'Missing real archived '+mode+' result');
  const {entry,record}=fixture,request=record.requested_job||record.job;
  if(mode==='coupled'){
   assert(record.requested_job,'Coupled fixture must preserve the initial request');
   assert.notDeepEqual(record.job.materials,request.materials,'Coupled fixture must have different initial and solved temperatures');
  }
  for(const previousKind of ['distributed','network']){
   const label=previousKind+' → archived '+mode+' #'+entry.run_id;
   await p.goto(base+'index.html?run='+entry.run_id+'#calculate');
   await p.waitForFunction(id=>Array.from(document.getElementById('resultSelect').options).some(o=>o.value===id),'github-'+entry.run_id);
   await p.locator('#unifiedKind').selectOption(previousKind);
   await p.locator('[data-page="results"]').click();
   assert.equal(await p.locator('#resultSelect').inputValue(),'github-'+entry.run_id,label);
   await p.locator('#restoreSelectedJob').click();
   assert.equal(await p.locator('#designPage').evaluate(el=>el.classList.contains('active')),true,label+' keeps the design view');
   await p.locator('[data-page="calculate"]').click();
   await p.evaluate(marker=>navigator.clipboard.writeText(marker),'before-copy '+label);
   await p.locator('#copyJobGitHub').click();
   await p.waitForFunction(()=>document.getElementById('githubRunHelp').textContent.includes('JSON скопирован'));
   const exported=JSON.parse(await p.locator('#githubJobJson').inputValue());
   assert.equal(exported.schema,'ipb-femm-job-v1',label+' must restore the FEMM calculation kind');
   assert.equal(await p.locator('#unifiedKind').inputValue(),'femm',label);
   assert.deepEqual(exported,request,label+' must preserve the complete original request');
   assert.deepEqual(JSON.parse(await p.evaluate(()=>navigator.clipboard.readText())),request,label+' must copy the complete original request');
  }
 }
 for(const [name,button,field] of [
 ['femm/network_cases/circular-custom.json','exportNetworkJob','networkJson'],
 ['femm/return_network_cases/angles-one-attachment.json','exportReturnNetworkJob','networkJson'],
 ['femm/distributed_cases/four-angles-mixed.json','exportDistributedJob','distributedJson'],
 ['femm/network_thermal_cases/circular-custom.json','exportCoupledNetworkJob','coupledNetworkJson'],
 ['femm/return_thermal_cases/circular-open-middle.json','exportReturnCoupledNetworkJob','coupledNetworkJson'],
 ['femm/return_thermal_cases/angles-one-attachment.json','exportReturnCoupledNetworkJob','coupledNetworkJson']]){
  await p.goto(base+'index.html?smoke='+encodeURIComponent(name)+'#calculate');
  const request=JSON.parse(fs.readFileSync(path.join(root,name)));
  await p.locator('#importCalculationJob').setInputFiles(path.join(root,name));
  await p.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('восстановлено'));
  await p.locator('#'+button).click();
  assert.deepEqual(JSON.parse(await p.locator('#'+field).inputValue()),request);
  assert.deepEqual(JSON.parse(await p.locator('#githubJobJson').inputValue()),request);
 }
 await p.goto(base+'index.html?smoke=coupled#calculate');
 await p.locator('#importCalculationJob').setInputFiles(path.join(root,'femm/network_thermal_cases/circular-custom.json'));
 await p.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('восстановлено'));
 assert.equal(await p.locator('#unifiedKind').inputValue(),'network-thermal');
 await p.locator('#coupledAmbient1').fill('42');
 assert.equal(await p.locator('#githubJobJson').inputValue(),'');
 await p.locator('#exportCoupledNetworkJob').click();
 let coupled=JSON.parse(await p.locator('#githubJobJson').inputValue());
 assert.equal(coupled.section_thermal[1].ambient_C,42);assert.equal(coupled.section_thermal[1].h_out_W_m2K,7);
 await p.locator('#networkMode').selectOption('return');
 await p.locator('#copyJobGitHub').click();assert.equal(await p.locator('#githubJobJson').inputValue(),'');
 assert.match(await p.locator('#githubRunHelp').textContent(),/без G/);
 await p.goto(base+'index.html?smoke=returnthermal#calculate');
 await p.locator('#importCalculationJob').setInputFiles(path.join(root,'femm/return_thermal_cases/circular-loaded-G.json'));
 await p.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('восстановлено'));
 assert.equal(await p.locator('#unifiedKind').inputValue(),'return-thermal');
 await p.locator('#coupledGH0').fill('4');assert.equal(await p.locator('#githubJobJson').inputValue(),'');
 await p.locator('#exportReturnCoupledNetworkJob').click();
 let ground=JSON.parse(await p.locator('#githubJobJson').inputValue());assert.equal(ground.return_thermal[0].h_out_W_m2K,4);assert.equal(ground.return_thermal[0].emissivity,.2);
 await p.locator('#coupledGK0').fill('');await p.locator('#copyJobGitHub').click();assert.equal(await p.locator('#githubJobJson').inputValue(),'');
 assert.match(await p.locator('#githubRunHelp').textContent(),/k_W_mK/);
 await p.goto(base+'index.html?smoke=editor#calculate');
 if(!await p.locator('#networkPanel').evaluate(el=>el.open))await p.locator('#networkPanel summary').first().click();
 await p.locator('#networkMode').selectOption('return');
 await p.locator('#networkSectionCount').selectOption('3');
 assert.equal(await p.locator('#networkLengthTable tbody tr').count(),3);
 assert.equal(await p.locator('#networkContactTable tbody tr').count(),4);
 await p.locator('#networkOpenG1').check();
 await p.locator('#networkOpenG2').uncheck();
 await p.locator('#networkG2').fill('12');
 await p.locator('#networkL2').fill('42');
 await p.locator('#exportReturnNetworkJob').click();
 let j=JSON.parse(await p.locator('#networkJson').inputValue());
 assert.deepEqual(j.lengths_m,[30,70,42]);assert.deepEqual(j.return_links_microohm,[10,null,12,10]);
 assert.deepEqual(JSON.parse(await p.locator('#githubJobJson').inputValue()),j);
 await p.locator('#unifiedKind').selectOption('network');
 await p.locator('#copyJobGitHub').click();
 assert.deepEqual(JSON.parse(await p.locator('#githubJobJson').inputValue()),j);
 await p.locator('#networkG2').fill('');
 assert.equal(await p.locator('#exportReturnNetworkJob').isDisabled(),true);
 await p.locator('#copyJobGitHub').click();assert.equal(await p.locator('#githubJobJson').inputValue(),'');
 assert.match(await p.locator('#githubRunHelp').textContent(),/не подготовлено/);
 await p.locator('#networkG2').fill('12');
 assert.equal(await p.locator('#exportReturnNetworkJob').isDisabled(),false);
 await p.screenshot({path:path.join(out,'network-editor.png'),fullPage:true});
 for(const [kind,folder] of [['network','networks'],['thermal','distributed-thermal']]){
  const dir=path.join(root,'studies',folder),idx=path.join(dir,'index.json');
  if(!fs.existsSync(idx))continue;
  const entries=JSON.parse(fs.readFileSync(idx)).entries;
  const chosen=kind==='network'?[entries.find(e=>e.kind==='shell'),entries.find(e=>e.kind==='return')].filter(Boolean):entries.slice(0,1);
  for(const e of chosen){
   const obj=JSON.parse(fs.readFileSync(path.join(dir,e.path)));
   const request=kind==='network'?obj.requested_job:obj.result.requested_job;
   await p.goto(base+'index.html?restore='+encodeURIComponent(kind+':'+e.id)+'#calculate');
   await p.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('восстановлено'));
   const button=kind==='thermal'?'exportDistributedJob':e.kind==='return'?'exportReturnNetworkJob':'exportNetworkJob';
   await p.locator('#'+button).click();
   assert.deepEqual(JSON.parse(await p.locator(kind==='thermal'?'#distributedJson':'#networkJson').inputValue()),request);
   assert.deepEqual(JSON.parse(await p.locator('#githubJobJson').inputValue()),request);
  }
 }
 assert.deepEqual(errors,[]);console.log('Verified structured network editor, exact archive/file restoration, and copied requests for three archived FEMM modes from distributed/network selection');
 }finally{await b?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
