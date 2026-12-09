// Run the actual browser on a result from the Windows FEMM workflow.
const { chromium } = require('playwright');
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const geom=require('../geometry_ui.js');
const input=process.argv[2],target=path.resolve(process.argv[3]||'browser-smoke');
const rec=JSON.parse(fs.readFileSync(input,'utf8')),g=rec.job.geometry;
assert.equal(g.conductor_shape,'four_angles');assert.equal(geom.errors(g).length,0);
const area=geom.area(g);
for(const ph of 'ABC'){
 const region=rec.result.regions.find(r=>r.phase===ph&&r.region==='main');
 assert(region,'Missing phase '+ph);assert(Math.abs(region.area_mm2/area-1)<.002,'Metal area mismatch '+ph);
 assert(Math.abs(Math.hypot(region.I_re_peak_A,region.I_im_peak_A)/Math.SQRT2/rec.job.electrical.phase_current_rms_A-1)<.01);
}
assert(rec.field.values.some(v=>v>0),'Missing magnetic field');
const root=path.resolve(__dirname,'..'),types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+(u.pathname==='/'?'/index.html':u.pathname));if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);res.end();return;}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let b;try{
 fs.mkdirSync(target,{recursive:true});await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));b=await chromium.launch({headless:true});
 const page=await b.newPage({viewport:{width:1500,height:1000},acceptDownloads:true}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));await page.route('https://api.github.com/**',route=>route.fulfill({json:{workflow_runs:[]}}));
 // Without an archive or imported result, the page must remain usable and
 // empty. Legacy embedded fields must not create a result or block startup.
 await page.route('**/results/index.json',route=>route.fulfill({json:{schema:'ipb-results-index-v1',runs:[]}}));
 await page.goto('http://127.0.0.1:'+server.address().port+'/#results');
 await page.waitForFunction(()=>document.getElementById('publishedStatus').textContent.includes('новых записей в нём нет'));
 assert.equal(await page.locator('#rawData').count(),0);
 assert.equal(await page.locator('#resultSelect option').count(),0);
 assert.match(await page.locator('#resultInfo').textContent(),/Нет загруженных проверенных результатов/);
 assert.equal(await page.locator('#restoreSelectedJob').isDisabled(),true);
 assert.equal(await page.locator('#downloadResultPdf').isVisible(),false);
 assert.equal(await page.locator('#downloadResultJson').isVisible(),false);
 assert.equal(await page.evaluate(()=>window.IPBActiveResult),null);
 assert.deepEqual(errors,[],'Browser startup without archived results');
 await page.unroute('**/results/index.json');
 await page.goto('http://127.0.0.1:'+server.address().port+'/');
 await page.locator('#publishedStatus').waitFor({state:'attached'});
 await page.waitForFunction(()=>!document.getElementById('publishedStatus').textContent.includes('Загружаются'));
 // Check the published PDF using an actual archive entry. A new Windows
 // result has no publication provenance yet: this source-run gate must pass
 // before publish-results is allowed to create that provenance/archive entry.
 // Archived-fixture runs still check the exact supplied publication.
 const archivedIndex=JSON.parse(fs.readFileSync(path.join(root,'results/index.json'),'utf8'));
 const publishedRun=rec.provenance?.workflow_run_id??archivedIndex.runs[0]?.run_id;
 assert(Number.isSafeInteger(publishedRun)&&publishedRun>0,'Missing real archived PDF fixture');
 const archivedEntry=archivedIndex.runs.find(e=>e.run_id===publishedRun);
 assert(archivedEntry,'Supplied publication is absent from the archive');
 const archivedRecord=JSON.parse(fs.readFileSync(path.join(root,archivedEntry.path),'utf8'));
 assert.equal(archivedRecord.provenance.workflow_run_id,publishedRun);
 assert.equal(archivedRecord.provenance.status,'validated');
 await page.locator('[data-page="results"]').click();
 const publishedId='github-'+publishedRun;
 await page.waitForFunction(id=>Array.from(document.getElementById('resultSelect').options).some(o=>o.value===id),publishedId);
 await page.locator('#resultSelect').evaluate((el,id)=>{el.value=id;el.dispatchEvent(new Event('change'));},publishedId);
 assert.equal(await page.locator('#downloadResultPdf').getAttribute('href'),'./reports/femm/run-'+publishedRun+'.pdf');
 assert.equal(await page.locator('#downloadResultPdf').isVisible(),true);
 assert.equal(await page.locator('#downloadResultJson').getAttribute('href'),'./'+archivedEntry.path);
 const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#downloadResultJson').click()]);
 assert.equal(download.suggestedFilename(),'ipb-run-'+publishedRun+'-result.json');
 assert.deepEqual(fs.readFileSync(await download.path()),fs.readFileSync(path.join(root,archivedEntry.path)),'Downloaded FEMM JSON must preserve the exact public result bytes');
 await page.locator('[data-page="calculate"]').click();
 await page.locator('#importResult').setInputFiles(input);
 await page.waitForFunction(()=>document.getElementById('importStatus').textContent.includes('Результат принят'));
 await page.locator('[data-page="results"]').click();
 await page.waitForFunction(()=>window.IPBActiveResult?.job?.geometry?.conductor_shape==='four_angles');
 const selected=await page.evaluate(()=>window.IPBActiveResult);
 assert.deepEqual(selected.job,rec.job);assert.deepEqual(selected.regions,rec.result.regions);
 assert.equal(await page.locator('#downloadResultPdf').isVisible(),false);
 assert.equal(await page.locator('#downloadResultJson').isVisible(),false);
 assert.equal(await page.locator('#downloadResultJson').getAttribute('href'),null);
 assert.equal(await page.locator('#thermalCompute').isDisabled(),true);
 const actualMap=await page.locator('#resultMap').evaluate(c=>({view:c._ipbView,image:c.toDataURL()}));
 assert(actualMap.view&&actualMap.image.length>2000);
 await page.screenshot({path:path.join(target,'results.png'),fullPage:true});
 await page.locator('#restoreSelectedJob').click();
 assert.equal(await page.locator('#mShape').inputValue(),'four_angles');
 assert.equal(await page.locator('#mLayout').inputValue(),g.phase_centers_mm?'custom':'row');
 await page.locator('#mSection').click();
 const shape=await page.evaluate(()=>({geometry:IPBGeometry.read(document),area:IPBGeometry.area(IPBGeometry.read(document)),img:document.getElementById('modelCanvas').toDataURL()}));
 assert.deepEqual(shape.geometry,g);assert(Math.abs(shape.area-area)<1e-6);
 await page.screenshot({path:path.join(target,'section.png'),fullPage:true});
 await page.locator('#mWhole').click();await page.locator('#mShowShell').uncheck();
 const angle3d=await page.locator('#modelCanvas').evaluate(c=>c.toDataURL());assert.notEqual(angle3d,shape.img);
 await page.screenshot({path:path.join(target,'three-dimensional.png'),fullPage:true});
 await page.locator('#mShape').selectOption('circular');
 const round=await page.locator('#modelCanvas').evaluate(c=>c.toDataURL());assert.notEqual(round,angle3d);
 await page.locator('#mShape').selectOption('four_angles');
 await page.locator('#mLayout').selectOption('triangle');
 const tri=await page.evaluate(()=>IPBGeometry.read(document));assert.equal(tri.phase_centers_mm.length,3);assert.deepEqual(geom.errors(tri),[]);
 await page.locator('#mSection').click();
 await page.screenshot({path:path.join(target,'triangle.png'),fullPage:true});
 await page.locator('[data-page="calculate"]').click();
 assert.equal(await page.locator('#exportLua').isDisabled(),true);
 const exported=JSON.parse(await page.locator('#githubJobJson').inputValue());
 assert.deepEqual(exported.geometry,tri);
 assert.deepEqual(errors,[],'Browser script errors');
 const metrics=rec.result.regions.map(x=>({phase:x.phase,region:x.region,area_mm2:x.area_mm2,P_W_per_m:x.P_W_per_m,I_rms_A:Math.hypot(x.I_re_peak_A,x.I_im_peak_A)/Math.SQRT2}));
 fs.writeFileSync(path.join(target,'metrics.json'),JSON.stringify({geometry:g,mode:rec.job.electrical.mode,mesh_mm:rec.job.solver.mesh_mm,metrics},null,2));
 console.log('Real FEMM result + browser passed',JSON.stringify(metrics));
 }finally{await b?.close();server.close()}})().catch(e=>{console.error(e);process.exitCode=1;});
