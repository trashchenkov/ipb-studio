// End-to-end check against actual archived FEMM study data, never a synthetic curve.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),ui=require('../external_field_ui.js');
const runId=Number(process.argv[2]),root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[3]||'field-browser');
const base=path.join(root,'studies/external-field'),ix=JSON.parse(fs.readFileSync(path.join(base,'index.json'),'utf8')),attempt=process.argv[4]?Number(process.argv[4]):null;
const entry=ix.runs.filter(e=>e.run_id===runId&&(attempt===null||e.run_attempt===attempt)).sort((a,b)=>(b.run_attempt||0)-(a.run_attempt||0))[0];assert(entry,'Requested source attempt missing');
const study=ui.validate(JSON.parse(fs.readFileSync(path.join(base,entry.path),'utf8')));
assert.equal(study.provenance.workflow_run_id,runId);
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+u.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:'+server.address().port+'/external-field.html');
 await page.locator('#studyContent').waitFor({state:'visible'});
 await page.locator('#studyA').selectOption(entry.id||String(runId));await page.locator('#studyB').selectOption(entry.id||String(runId));
 const a=study.cases[0],b=study.cases.find(c=>c.case!==a.case);
 await page.locator('#caseA').selectOption(a.case);await page.locator('#caseB').selectOption(b.case);
 for(const r of [3,4,5]){
  await page.locator('#ring').selectOption(String(r));
  assert.equal(await page.locator('#anglePlot circle').count(),48);
  assert.equal(await page.locator('#pointTable tbody tr').count(),24);
  const rows=await page.locator('#pointTable tbody tr').allTextContents();
  const values=ui.ringSamples(a,r);
  assert(rows[0].includes(values[0].uT.toLocaleString('ru-RU',{maximumFractionDigits:5})));
  const first=await page.locator('#anglePlot circle title').first().textContent();assert(first.includes(values[0].uT.toLocaleString('ru-RU',{maximumFractionDigits:5})));
 }
 await page.locator('#scale').selectOption('log');assert.equal(await page.locator('#radiusPlot circle').count(),6);
 assert.equal(await page.locator('#ringTable tbody tr').count(),3);
 assert((await page.locator('#sourceA').innerText()).includes('FEMM'));
 assert((await page.locator('#convergence').innerText()).includes('Порог 1%'));
 await page.screenshot({path:path.join(out,'external-field.png'),fullPage:true});
 assert.deepEqual(errors,[]);
 console.log('Real FEMM study '+runId+': 24 cases, 72 exact samples per case; browser graphs and values passed');
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
