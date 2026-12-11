// Reuse actual FEMM result files, exercise the deployed design and inspect pixels.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),geo=require('../geometry_ui.js');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'view-browser');
const ids=[46935699434,47110565550,47110565527],types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.png':'image/png'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+(u.pathname==='/'?'/index.html':u.pathname));if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
(async()=>{let browser;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1500,height:1100}}),errors=[],canvas=page.locator('#modelCanvas');
 page.on('pageerror',e=>errors.push(e.message));await page.route('https://api.github.com/**',route=>route.fulfill({json:{workflow_runs:[]}}));
 await page.goto('http://127.0.0.1:'+server.address().port+'/');await page.waitForFunction(()=>!document.getElementById('publishedStatus').textContent.includes('Загружаются'));
 assert((await page.locator('#mSection').getAttribute('class')).includes('active'));
 const designBeforeStudies=await page.evaluate(()=>IPBGeometry.read(document));
 await page.locator('[data-page="studies"]').click();
 assert(await page.locator('#studiesPage').isVisible());
 assert(!(await page.locator('#designPage').isVisible()));
 await page.screenshot({path:path.join(out,'studies-tab.png'),fullPage:true});
 // Navigate from the hub to actual published data and back, not merely link existence.
 await page.locator('#studyFieldLink').click();
 await page.locator('#studyContent').waitFor({state:'visible'});
 assert(await page.locator('#anglePlot circle').count()>0);
 await page.locator('#backToStudies').click();
 await page.locator('#studiesPage').waitFor({state:'visible'});
 await page.locator('#studyForceLink').click();
 await page.locator('#forceContent').waitFor({state:'visible'});
 assert.equal(await page.locator('#forceSectorPlot circle').count(),144);
 await page.locator('#backToStudies').click();
 await page.locator('#studiesPage').waitFor({state:'visible'});
 await page.locator('[data-page="design"]').click();
 assert.deepEqual(await page.evaluate(()=>IPBGeometry.read(document)),designBeforeStudies);
 const checkControlOrder=async(g)=>{
  const expected=['mShape',...(geo.angles(g)?['mWidth','mHeight','mProfileT','mGapX','mGapY']:['mCondD','mCondT']),'mShellD','mShellT','mLayout','mPitch',...(g.phase_centers_mm?['mCenters']:[]),'mLength','mFocus','mShowShell','mShowConductor'];
  const visible=await page.locator('.modelControls').evaluate(panel=>Array.from(panel.querySelectorAll('input,select')).filter(el=>el.getClientRects().length>0&&getComputedStyle(el).visibility!=='hidden').map(el=>({id:el.id,y:el.getBoundingClientRect().top})));
  assert.deepEqual(visible.map(x=>x.id),expected,'Both conductor shapes must use the same ordered form sections');
  assert(visible.every((v,i)=>i===0||v.y>=visible[i-1].y),'Visual order must match form order');
 };
 const checkPreviewHeight=async()=>{
  const gap=await page.evaluate(()=>document.querySelector('.modelViz').getBoundingClientRect().bottom-document.getElementById('modelLiveDimensions').getBoundingClientRect().bottom);
  assert(Math.abs(gap)<=2,'Preview must end at the geometry status, not stretch to the form: '+gap);
 };
 const initial=await page.evaluate(()=>IPBGeometry.read(document));await checkControlOrder(initial);
 await checkPreviewHeight();
 await page.locator('#mShape').selectOption('four_angles');
 await page.locator('#mWindow').click();await checkPreviewHeight();
 await page.setViewportSize({width:390,height:844});await checkPreviewHeight();
 await page.setViewportSize({width:1500,height:1100});await page.locator('#mSection').click();await checkPreviewHeight();
 const switched=await page.evaluate(()=>IPBGeometry.read(document));await checkControlOrder(switched);
 for(const key of ['shell_outer_diameter_mm','shell_wall_mm','phase_pitch_mm','display_length_m'])assert.equal(switched[key],initial[key]);
 await page.locator('#mShape').selectOption('circular');assert.deepEqual(await page.evaluate(()=>IPBGeometry.read(document)),initial);
 for(const id of ids){
  const file=path.join(root,'results','run-'+id+'.json'),rec=JSON.parse(fs.readFileSync(file)),g=rec.job.geometry;
  assert.equal(rec.provenance.workflow_run_id,id);assert.equal(rec.provenance.status,'validated');
  await page.locator('[data-page="calculate"]').click();await page.locator('#importResult').setInputFiles(file);await page.waitForFunction(()=>document.getElementById('importStatus').textContent.includes('Результат принят'));
  await page.locator('[data-page="results"]').click();await page.waitForFunction(expected=>JSON.stringify(IPBActiveResult.job.geometry)===JSON.stringify(expected),g);
  await page.locator('#restoreSelectedJob').click();
  assert.deepEqual(await page.evaluate(()=>IPBGeometry.read(document)),g);
  await checkControlOrder(g);
  await page.locator('.modelControls').screenshot({path:path.join(out,id+'-form.png')});
  const pixels=()=>canvas.evaluate(c=>c.toDataURL());
  await page.locator('#mSection').click();await page.locator('#mFocus').selectOption('all');const section=await pixels();await canvas.screenshot({path:path.join(out,id+'-section.png')});
  await page.locator('#mFocus').selectOption('1');assert.notEqual(await pixels(),section);await canvas.screenshot({path:path.join(out,id+'-phase-B.png')});
  await page.locator('#mWhole').click();const whole=await pixels();assert.notEqual(whole,section);await canvas.screenshot({path:path.join(out,id+'-whole.png')});
  await page.locator('#mWindow').click();const cut=await pixels();assert.notEqual(cut,whole);await canvas.screenshot({path:path.join(out,id+'-cutaway.png')});
  const cutGeometry=()=>page.evaluate(()=>JSON.stringify(IPBView3D.mesh(IPBGeometry.read(document),IPBGeometry,{mode:'window',yaw:mYaw,pitch:mPitchAngle})));
  const fixedMesh=await cutGeometry();
  const rect=await canvas.boundingBox();await page.mouse.move(rect.x+rect.width*.5,rect.y+rect.height*.5);await page.mouse.down();await page.mouse.move(rect.x+rect.width*.6,rect.y+rect.height*.53,{steps:5});await page.mouse.up();await page.waitForFunction(old=>document.getElementById('modelCanvas').toDataURL()!==old,cut);
  assert.equal(await cutGeometry(),fixedMesh,'Rotating the camera must not move the cut plane or any shell vertices');
  await canvas.screenshot({path:path.join(out,id+'-cutaway-rotated.png')});
  await canvas.dblclick();assert.equal(await pixels(),cut);assert.equal(await cutGeometry(),fixedMesh);
  await page.locator('#mShowShell').uncheck();assert.notEqual(await pixels(),cut);await canvas.screenshot({path:path.join(out,id+'-conductors.png')});
  await page.locator('#mShowShell').check();await page.locator('#mSection').click();await page.locator('#mFocus').selectOption('all');
  await page.locator('[data-page="calculate"]').click();const job=JSON.parse(await page.locator('#githubJobJson').inputValue());assert.deepEqual(job,rec.job,'Display operations must not change the FEMM job');
  const area=geo.area(g);for(const r of rec.result.regions.filter(r=>r.region==='main'))assert(Math.abs(r.area_mm2/area-1)<.002);
  console.log('Actual FEMM result '+id+' passed section, phase detail, 3D, cutaway, rotation, reset, geometry round trip');
 }
 assert.deepEqual(errors,[]);
 }finally{await browser?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
