// End-to-end check against a completed actual FEMM field/circuit study.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),ui=require('../shell_connection_ui.js');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'shell-browser'),base=path.join(root,'studies/shell-connections');
const selection=require('./browser-study-source.cjs')(root,'shell-connections',out);
const index=selection.select(JSON.parse(fs.readFileSync(path.join(base,'index.json'),'utf8'))),s=ui.validate(JSON.parse(fs.readFileSync(path.join(base,index.path),'utf8')));
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+u.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1500,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));selection.watch(page);
 await page.route('https://api.github.com/**',route=>route.fulfill({json:{workflow_runs:[]}}));
 await page.goto('http://127.0.0.1:'+server.address().port+'/index.html#studies');await page.locator('#studiesPage').waitFor({state:'visible'});
 await selection.link(page,'#studyShellLink');await page.locator('#studyShellLink').click();await page.locator('#shellContent').waitFor({state:'visible'});
 assert.equal(await page.locator('#shellCurrentPlot circle').count(),18);assert.equal(await page.locator('#shellFieldPlot circle').count(),18);
 assert.equal(await page.locator('#shellLossPlot rect').count(),18);assert.equal(await page.locator('#shellSummary tbody tr').count(),6);
 assert.equal(await page.locator('#shellCase option').count(),7);
 for(const [i,q] of ui.rows(s).entries()){
  const point=page.locator('#shellFieldPlot circle[data-series="0"][data-point="'+i+'"]');assert(Math.abs(Number(await point.getAttribute('data-value'))-q.Bmax_3m_mT*1000)<1e-9);
  await page.locator('#shellCase').selectOption(q.id);
  for(const rad of [3,4,5]){
   await page.locator('#shellRadius').selectOption(String(rad));
   const point=page.locator('#shellAnglePlot circle[data-series="0"][data-point="0"]');assert(Math.abs(Number(await point.getAttribute('data-value'))-q.external_samples_mT[(rad-3)*24]*1000)<1e-9);
  }
  assert.equal(await page.locator('#shellPhasors tbody tr').count(),3);assert.equal(await page.locator('#shellForces tbody tr').count(),6);
 }
 await page.locator('#shellCase').selectOption('bonded');assert.equal(await page.locator('#shellPhasors tbody tr').count(),3);
 await page.locator('#shellCase').selectOption('r10');await page.locator('#shellRadius').selectOption('3');
 await page.screenshot({path:path.join(out,'shell-connections.png'),fullPage:true});
 await selection.check(page,'#shellRun');
 await page.locator('#backToStudies').click();await page.locator('#studiesPage').waitFor({state:'visible'});
 assert.deepEqual(errors,[]);console.log('Actual FEMM study '+index.run_id+': all resistance cases, field probes, currents, forces and navigation verified');
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
