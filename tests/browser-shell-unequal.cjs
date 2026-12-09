// Real archived matrix and complex field response; direct cases once published.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),u=require('../shell_unequal_ui.js'),base=require('../studies/shell-connections/run-47163476667.json'),study=require('../studies/shell-length/run-47174125044.json');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'unequal-browser'),archive=fs.existsSync(path.join(root,'studies/shell-unequal/index.json'));
const selection=require('./browser-study-source.cjs')(root,'shell-unequal',out);
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const v=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+v.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));selection.watch(page);
 await page.goto('http://127.0.0.1:'+server.address().port+'/shell-connections.html');await page.locator('#shellLengthContent').waitFor({state:'visible'});
 await selection.link(page,'#shellUnequalLink');await page.locator('#shellUnequalLink').click();await page.locator('#unequalResults').waitFor({state:'visible'});
 if(archive)await page.locator('#unequalChecks tbody tr').last().waitFor({state:'visible'});
 for(const [name,values] of Object.entries(u.CASES)){
  await page.locator('#unequalPreset').selectOption(name);
  const p=u.predict(base,study.response,100,values);
  for(let i=0;i<6;i++){const q=page.locator('#unequalDiagram rect[data-contact="'+i+'"]');assert(Math.abs(Number(await q.getAttribute('data-loss-W'))-p.link_losses_W[i])<1e-6);}
  for(const rad of [3,4,5]){
   await page.locator('#unequalRadius').selectOption(String(rad));
   const q=page.locator('#unequalField circle[data-series="0"][data-point="0"]');assert(Math.abs(Number(await q.getAttribute('data-value'))-1000*p.external_samples_mT[(rad-3)*24])<1e-9);
  }
 }
 await page.locator('#unequalPreset').selectOption('b_start200');await page.locator('#unequalRadius').selectOption('3');
 const f=await page.locator('#unequalField circle[data-series="0"]').evaluateAll(v=>v.map(q=>q.getAttribute('data-value')));
 await page.locator('#unequalSwap').click();assert.equal(await page.locator('#link4').inputValue(),'200');assert.deepEqual(await page.locator('#unequalField circle[data-series="0"]').evaluateAll(v=>v.map(q=>q.getAttribute('data-value'))),f);
 await page.locator('#unequalLength').fill('8');assert((await page.locator('#unequalError').innerText()).includes('торцевые'));
 await page.locator('#link1').fill('-1');assert(!(await page.locator('#unequalResults').isVisible()));
 await page.locator('#unequalLength').fill('100');await page.locator('#unequalPreset').selectOption('b_start200');
 await page.screenshot({path:path.join(out,'unequal-links.png'),fullPage:true});
 if(archive)await selection.check(page,'#unequalRun');assert.deepEqual(errors,[]);console.log('Actual FEMM response, all 8 presets, six local losses and end-swap invariance checked; direct archive '+archive);
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
