const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),u=require('../metallic_return_ui.js');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'return-browser'),dir=path.join(root,'studies/metallic-return'),archive=fs.existsSync(path.join(dir,'index.json'));
const selection=require('./browser-study-source.cjs')(root,'metallic-return',out);
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const v=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+v.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));selection.watch(page);
 await page.goto('http://127.0.0.1:'+server.address().port+'/shell-connections.html');await page.locator('#shellContent').waitFor({state:'visible'});await selection.link(page,'#metallicReturnLink');await page.locator('#metallicReturnLink').click();
 if(!archive){await page.waitForFunction(()=>document.getElementById('returnStatus').textContent.includes('пока недоступна'));assert(!(await page.locator('#returnContent').isVisible()));console.log('No archive: pending state verified; no synthetic field displayed');}
 else{
 const ix=selection.select(JSON.parse(fs.readFileSync(path.join(dir,'index.json')))),s=u.validate(JSON.parse(fs.readFileSync(path.join(dir,ix.path))));
 await page.locator('#returnResults').waitFor({state:'visible'});assert.equal(await page.locator('#returnDirect tbody tr').count(),5);
 for(const [name,c] of Object.entries(u.CASES)){await page.locator('#returnPreset').selectOption(name);const p=u.predict(s.model,100,c.shell_links_microohm,c.return_links_microohm);
 for(const rad of [3,4,5]){await page.locator('#returnRadius').selectOption(String(rad));const q=page.locator('#returnField circle[data-series="0"][data-point="0"]');assert(Math.abs(Number(await q.getAttribute('data-value'))-1000*p.external_samples_mT[(rad-3)*24])<1e-9);}
 assert.equal(await page.locator('#returnCurrents tbody tr').count(),4);assert.equal(await page.locator('#returnLinks tbody tr').count(),8);}
 await page.locator('#returnPreset').selectOption('two_point_defect');await page.locator('#returnClosed1').uncheck();assert(await page.locator('#returnR1_3').isDisabled());assert.equal(await page.locator('#returnDiagram rect[data-end="1"][data-branch="3"]').count(),0);
 await page.locator('#returnLength').fill('0');assert(!(await page.locator('#returnResults').isVisible()));await page.locator('#returnPreset').selectOption('two_point_defect');await page.locator('#returnLength').fill('100');await page.screenshot({path:path.join(out,'metallic-return.png'),fullPage:true});
 console.log('All five direct FEMM cases, branch currents, open-end controls and field probes verified in Chromium.');
 }if(archive)await selection.check(page,'#returnRun');assert.deepEqual(errors,[]);
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
