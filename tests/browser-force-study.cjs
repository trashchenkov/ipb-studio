// Exercise every actual archived FEMM force case in Chromium.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),ui=require('../force_ui.js'),geo=require('../geometry_ui.js');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'force-browser'),base=path.join(root,'studies/forces'),index=JSON.parse(fs.readFileSync(path.join(base,'index.json')));
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.png':'image/png'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+u.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);res.end();return;}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});const page=await browser.newPage({viewport:{width:1500,height:1050}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:'+server.address().port+'/forces.html');await page.locator('#forceContent').waitFor({state:'visible'});
 const runs=ui.normalizeIndex(index);
 assert.equal(await page.locator('#forceSeries option').count(),runs.length);
 for(const run of runs){
 await page.locator('#forceSeries').selectOption(run.selection);
 assert.equal(await page.locator('#forceCase option').count(),run.cases.length);
 for(const id of run.cases){
  const s=ui.validate(JSON.parse(fs.readFileSync(path.join(base,run.assets_path||'run-'+run.run_id,id,'force-study.json'))),geo);
  await page.locator('#forceCase').selectOption(id);await page.locator('#forcePhase').selectOption('A');await page.locator('#forceRegion').selectOption('main');await page.locator('#forceMode').selectOption('mean');
  assert.equal(await page.locator('#forceSectorPlot circle').count(),144);
  assert.equal(await page.locator('#forceRunLink').getAttribute('href'),require('../study_archive_ui.js').sourceURL(run));
  const table=await page.locator('#forceCurrents tbody tr').allTextContents();
  assert.equal(table.length,3);for(const [i,p] of ui.phaseCurrents(s.job).entries())assert(table[i].includes((Math.hypot(p.re,p.im)/1000).toLocaleString('ru-RU',{maximumFractionDigits:3})));
  if(run.kind==='agrawal')assert((await page.locator('#forceBasis').innerText()).includes('122 кА'));
  assert.equal(await page.locator('#forceSectorTable tbody tr').count(),72);
  assert.equal(await page.locator('#forceTable tbody tr').count(),s.profiles.length?5:1);
  const r=s.regions.find(q=>q.phase==='A'&&q.region==='main');
  const dot=page.locator('#forceSectorPlot circle[data-component="radial"][data-sector="0"]');
  assert(Math.abs(Number(await dot.getAttribute('data-value'))-r.sectors[0].radial[0])<1e-10);
  await page.locator('#forceMode').selectOption('instant');await page.locator('#forceAngle').evaluate(el=>{el.value=45;el.dispatchEvent(new Event('input',{bubbles:true}));});
  assert(Math.abs(Number(await dot.getAttribute('data-value'))-ui.value(r.sectors[0].radial,Math.PI/4))<1e-10);
  assert((await page.locator('#forceTime').innerText()).includes('45°'));
  await page.waitForFunction(()=>['forceMeanMap','forceInstantMap'].every(id=>{const img=document.getElementById(id);return img.complete&&img.naturalWidth>500;}));
  await page.screenshot({path:path.join(out,run.kind+'-'+id+'.png'),fullPage:true});
  await page.locator('#forceRegion').selectOption('shell');assert.equal(await page.locator('#forceTable tbody tr').count(),1);
  console.log('Actual FEMM case '+id+' validated in Chromium, angular sector values and time dependence');
 }}
 assert.deepEqual(errors,[]);
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
