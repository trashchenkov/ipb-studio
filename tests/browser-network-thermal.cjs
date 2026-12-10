const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),archive=path.resolve(process.argv[2]),out=path.resolve(process.argv[3]||'browser/network-thermal'),ix=JSON.parse(fs.readFileSync(path.join(archive,'index.json')));
const prefix='/studies/shell-network-thermal/',types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.png':'image/png','.pdf':'application/pdf'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost').pathname,base=u.startsWith(prefix)?archive:root,p=path.resolve(base,'.'+(u.startsWith(prefix)?'/'+u.slice(prefix.length):u));if(!p.startsWith(base+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let b;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));b=await chromium.launch({headless:true});const page=await b.newPage({viewport:{width:1440,height:1050},acceptDownloads:true}),errors=[];page.on('pageerror',e=>errors.push(e.message));await page.route('https://api.github.com/**',r=>r.fulfill({json:{workflow_runs:[]}}));
 const base='http://127.0.0.1:'+server.address().port+'/';assert(ix.entries.length>=1);
 for(const e of ix.entries){
  await page.goto(base+'shell-network-thermal.html?id='+encodeURIComponent(e.id));
  await page.locator('#ntContent').waitFor({state:'visible'});assert.equal(await page.locator('#ntSelect').inputValue(),e.id);
  if(e.source_provenance_version===2){
   const link=page.getByRole('link',{name:/Исходные артефакты/});
   assert.equal(await link.getAttribute('href'),e.source_run_url);
   assert.equal(e.source_run_url,`https://github.com/trashchenkov/ipb-studio/actions/runs/${e.run_id}/attempts/${e.run_attempt}`);
  }
  assert.equal(await page.locator('#ntSections tbody tr').count(),e.section_count);assert.equal(await page.locator('#ntHistory tbody tr').count(),e.iterations);
  for(let k=1;k<=e.section_count;k++){
   await page.locator('#ntSection').selectOption(String(k));await page.waitForFunction(n=>document.getElementById('ntFieldStatus').textContent==='Участок '+n+' — файлы проверены.',k);
   assert.equal(await page.locator('#ntRegions tbody tr').count(),e.kind==='femm_return_network_thermal'?7:6);
   assert.equal(await page.locator('#ntReturnPanel').isVisible(),e.kind==='femm_return_network_thermal');
   await page.waitForFunction(()=>[...document.querySelectorAll('#ntFields img')].filter(x=>x.getClientRects().length).every(x=>x.complete&&x.naturalWidth>0));
   assert((await page.locator('#ntMagnetic').evaluate(c=>c.toDataURL())).length>2000);
  }
  const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:'Скачать PDF'}).click()]);
  assert.equal(download.suggestedFilename(),'report.pdf');assert.equal((await page.locator('#ntDownloadStatus').textContent()),'SHA-256 файла подтверждён.');
  await page.screenshot({path:path.join(out,e.case+'.png'),fullPage:true});
  if(e.kind==='femm_return_network_thermal'){
   const [g]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:'Численное поле G NPZ'}).click()]);
   assert.equal(g.suggestedFilename(),'return-field.npz');
  }
  await page.getByRole('link',{name:'Восстановить задание'}).click();
  await page.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('восстановлено'));
  assert.deepEqual(JSON.parse(await page.locator('#githubJobJson').inputValue()),JSON.parse(fs.readFileSync(path.join(archive,e.id,'request.json'))));
 }
 await page.route('**/studies/shell-network-thermal/**/temperature.png',r=>r.fulfill({body:'corrupt'}));
 await page.goto(base+'shell-network-thermal.html');await page.waitForFunction(()=>document.getElementById('ntFieldStatus').textContent.includes('не совпадает'));assert.equal(await page.locator('#ntFields').isVisible(),false);
 // Intercept the index only. The original result and all of its file digests remain valid.
 const entry=ix.entries.find(e=>e.source_provenance_version===2) || ix.entries[0];
 const exact={...entry,source_provenance_version:2,source_run_url:`https://github.com/trashchenkov/ipb-studio/actions/runs/${entry.run_id}/attempts/${entry.run_attempt}`};
 let changed;
 await page.route('**/studies/shell-network-thermal/index.json',r=>r.fulfill({json:{...ix,entries:[changed]}}));
 const payloads=[];
 page.on('request',req=>{if(req.url().endsWith(prefix+entry.path))payloads.push(req.url());});
 for(const change of [{source_run_url:exact.source_run_url+'0'},{created_at:'2026-02-29T00:00:00Z'},{source_provenance_version:3}]){
  changed={...exact,...change};
  await page.goto(base+'shell-network-thermal.html?id='+encodeURIComponent(entry.id));
  await page.waitForFunction(()=>document.getElementById('ntStatus').textContent.startsWith('Архив недоступен'));
  assert.equal(await page.locator('#ntContent').isVisible(),false);
  await page.goto(base+'index.html?restore='+encodeURIComponent('network-thermal:'+entry.id)+'#calculate');
  await page.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('Неверное происхождение'));
 }
 assert.deepEqual(payloads,[],'Reject invalid provenance before fetching the result');
 assert.deepEqual(errors,[]);console.log('Verified coupled networks, downloads, restore, changed image and refusal of wrong URL, date and version before fetching results');
 }finally{await b?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
