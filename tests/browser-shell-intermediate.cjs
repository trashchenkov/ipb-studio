const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),u=require('../shell_intermediate_ui.js'),base=require('../studies/shell-connections/run-47163476667.json'),study=require('../studies/shell-length/run-47174125044.json');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'intermediate-browser'),archive=fs.existsSync(path.join(root,'studies/shell-intermediate/index.json'));
const selection=require('./browser-study-source.cjs')(root,'shell-intermediate',out);
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json'};
const server=http.createServer((req,res)=>{const v=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+v.pathname);if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));selection.watch(page);
 await page.goto('http://127.0.0.1:'+server.address().port+'/shell-connections.html');await page.locator('#shellContent').waitFor({state:'visible'});await selection.link(page,'#shellIntermediateLink');await page.locator('#shellIntermediateLink').click();await page.locator('#interResults').waitFor({state:'visible'});
 if(archive)await page.locator('#interChecks tbody tr').last().waitFor({state:'visible'});
 for(const [name,c] of Object.entries(u.PRESETS)){await page.locator('#interPreset').selectOption(name);const p=u.predict(base,study.response,c.lengths_m,c.links_microohm);
 assert.equal(await page.locator('#interSections tbody tr').count(),c.lengths_m.length);
 assert.equal(await page.locator('#interStations tbody tr').count(),3*(c.lengths_m.length+1));
 for(let i=0;i<c.lengths_m.length;i++){const q=page.locator('#interFieldPlot circle[data-series="0"][data-section="'+i+'"]');assert(Math.abs(Number(await q.getAttribute('data-value'))-Math.max(...p.sections[i].external_samples_mT.slice(0,24))*1000)<1e-9);}
 for(let k=0;k<c.links_microohm.length;k++)for(let i=0;i<3;i++){const q=page.locator('#interDiagram circle[data-station="'+k+'"][data-phase="'+i+'"]');assert(Math.abs(Number(await q.getAttribute('data-loss-W'))-p.station_link_losses_W[k][i])<1e-6);}
 }
 await page.locator('#interPreset').selectOption('ideal_middle');await page.locator('#interCount').selectOption('3');assert.equal(await page.locator('#interSections tbody tr').count(),3);await page.locator('#interL0').fill('0');assert(!(await page.locator('#interResults').isVisible()));await page.locator('#interPreset').selectOption('ideal_middle');await page.screenshot({path:path.join(out,'intermediate.png'),fullPage:true});
 if(archive)await selection.check(page,'#interRun');assert.deepEqual(errors,[]);console.log('Intermediate network: five presets, variable section count, real FEMM response and local station losses verified; archive '+archive);
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
