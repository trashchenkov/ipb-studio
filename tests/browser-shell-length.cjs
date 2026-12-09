// Browser regression test using the existing real matrix; optional verified complex response.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),u=require('../shell_length_ui.js');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'length-browser'),base=require('../studies/shell-connections/run-47163476667.json');
const selection=require('./browser-study-source.cjs')(root,'shell-length',out);
const dir=path.join(root,'studies/shell-length'),archive=fs.existsSync(path.join(dir,'index.json'));
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const v=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+v.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1500,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));selection.watch(page);
 await page.route('https://api.github.com/**',route=>route.fulfill({json:{workflow_runs:[]}}));
 await page.goto('http://127.0.0.1:'+server.address().port+'/index.html');assert.equal(await page.locator('#mLength').inputValue(),'8');
 await selection.link(page,'#designShellLengthLink');await page.locator('#designShellLengthLink').click();await page.locator('#shellLengthContent').waitFor({state:'visible'});
 if(archive)await page.locator('#shellLengthFieldPanel').waitFor({state:'visible'});
 else assert(!(await page.locator('#shellLengthFieldPanel').isVisible()));
 for(const L of [8,50,100,300]){
  await page.locator('#physicalLength').fill(String(L));await page.locator('#physicalResistance').fill('10');
  const p=u.predict(base,L,10);
  const value=Math.hypot(p.shell_current_rms_A[0].re,p.shell_current_rms_A[0].im)/1000;
  const q=page.locator('#shellLengthCurrentPlot circle[data-series="0"][data-length="'+L+'"]');
  assert(Math.abs(Number(await q.getAttribute('data-value'))-value)<1e-10);
  assert.equal(await page.locator('#shellSummary tbody tr').count(),6,'Historical 100 m archive must remain unchanged');
 }
 await page.locator('#physicalLength').fill('0');assert(!(await page.locator('#shellLengthContent').isVisible()));
 await page.locator('#physicalLength').fill('8');assert((await page.locator('#shellLengthStatus').innerText()).includes('торцевые'));
 await page.locator('#physicalLength').fill('100');await page.screenshot({path:path.join(out,'physical-length.png'),fullPage:true});
 if(archive)await selection.check(page,'#shellLengthRun');
 await page.locator('#backToStudies').click();await page.locator('#studiesPage').waitFor({state:'visible'});
 await page.locator('[data-page="design"]').click();assert.equal(await page.locator('#mLength').inputValue(),'8');
 assert.deepEqual(errors,[]);console.log('Real archived matrix; distinct physical and display lengths verified; response archive '+archive);
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
