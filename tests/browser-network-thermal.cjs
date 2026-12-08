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
   assert.equal(g.suggestedFilename(),'return-field.npz');continue;
  }
  await page.getByRole('link',{name:'Восстановить задание'}).click();
  await page.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('восстановлено'));
  assert.deepEqual(JSON.parse(await page.locator('#githubJobJson').inputValue()),JSON.parse(fs.readFileSync(path.join(archive,e.id,'request.json'))));
 }
 await page.route('**/studies/shell-network-thermal/**/temperature.png',r=>r.fulfill({body:'corrupt'}));
 await page.goto(base+'shell-network-thermal.html');await page.waitForFunction(()=>document.getElementById('ntFieldStatus').textContent.includes('не совпадает'));assert.equal(await page.locator('#ntFields').isVisible(),false);
 assert.deepEqual(errors,[]);console.log('Verified coupled network archive, fields, download, restore and rejection of tampered image');
 }finally{await b?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
