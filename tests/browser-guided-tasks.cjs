const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.resolve(process.argv[2]||'browser/guided-tasks');
const crypto=require('node:crypto');
const types={'.pdf':'application/pdf','.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json','.png':'image/png','.svg':'image/svg+xml'};
const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://localhost'),p=path.resolve(root,'.'+(u.pathname==='/'?'/index.html':u.pathname));if(!p.startsWith(root+path.sep)||!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404);return res.end();}res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');fs.createReadStream(p).pipe(res);});
const read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
(async()=>{let b;try{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port+'/';
 b=await chromium.launch({headless:true});const p=await b.newPage({viewport:{width:1440,height:1000}}),errors=[];
 p.on('pageerror',e=>errors.push(e.message));await p.route('https://api.github.com/**',r=>r.fulfill({json:{workflow_runs:[]}}));
 await p.context().grantPermissions(['clipboard-read','clipboard-write'],{origin:base});
 const card=id=>p.locator('[data-engineering-task="'+id+'"]'),action=name=>p.locator('#engineeringTaskActions').getByRole('button',{name,exact:true});
 await p.goto(base+'index.html#calculate');await card('harmonic').waitFor({state:'visible'});
 assert.equal(await p.locator('[data-engineering-task]').count(),8);
 const originalGeometry=await p.evaluate(()=>IPBGeometry.read(document));
 await p.locator('#copyJobGitHub').click();const nominal=await p.locator('#githubJobJson').inputValue();assert(JSON.parse(nominal).schema==='ipb-femm-job-v1');
 await card('harmonic').click();await action('Общие электрические параметры').click();assert(await p.locator('#jobBaseParameters').isVisible());
 assert(!(await p.locator('#distributedPanel').isVisible()));assert(!(await p.locator('#networkPanel').isVisible()));assert(!(await p.locator('#faultModule').isVisible()));
 await p.locator('#showAllCalculationPanels').check();assert(await p.locator('#networkPanel').isVisible());assert(await p.locator('#faultModule').isVisible());
 await p.locator('#showAllCalculationPanels').uncheck();assert(!(await p.locator('#networkPanel').isVisible()));
 await p.locator('#copyJobGitHub').click();assert.equal(await p.locator('#githubJobJson').inputValue(),nominal);
 await card('distributed').click();assert.equal(await p.locator('#unifiedKind').inputValue(),'distributed');
 assert(await p.locator('#distributedPanel').isVisible());assert(!(await p.locator('#networkPanel').isVisible()));
 assert(await p.locator('#distributedPanel').evaluate(el=>el.open));await p.locator('#copyJobGitHub').click();
 assert.equal(JSON.parse(await p.locator('#githubJobJson').inputValue()).schema,'ipb-distributed-thermal-job-v1');
 const lengths=await p.locator('#networkLengths').inputValue(),links=await p.locator('#networkLinks').inputValue();
 await card('return').click();assert.equal(await p.locator('#networkMode').inputValue(),'return');
 await p.locator('#copyJobGitHub').click();assert.equal(JSON.parse(await p.locator('#githubJobJson').inputValue()).schema,'ipb-return-network-job-v1');
 await card('network').click();assert.equal(await p.locator('#networkMode').inputValue(),'shell');
 assert(await p.locator('#networkPanel').isVisible());assert(!(await p.locator('#coupledNetworkPanel').isVisible()));
 assert.equal(await p.locator('#networkLengths').inputValue(),lengths);assert.equal(await p.locator('#networkLinks').inputValue(),links);
 await p.locator('#copyJobGitHub').click();assert.equal(JSON.parse(await p.locator('#githubJobJson').inputValue()).schema,'ipb-shell-network-job-v1');
 await card('return-thermal').click();assert.equal(await p.locator('#unifiedKind').inputValue(),'return-thermal');assert.equal(await p.locator('#networkMode').inputValue(),'return');
 assert(await p.locator('#coupledNetworkPanel').evaluate(el=>el.open));
 await card('network-thermal').click();assert.equal(await p.locator('#unifiedKind').inputValue(),'network-thermal');assert.equal(await p.locator('#networkMode').inputValue(),'shell');
 assert.equal(await p.locator('#networkLengths').inputValue(),lengths);
 assert.deepEqual(await p.evaluate(()=>IPBGeometry.read(document)),originalGeometry);
 await card('fault').click();assert(await action('Открыть схему КЗ').isVisible());await action('Открыть схему КЗ').click();
 await card('lumped').click();await action('Выбрать исходный результат').click();assert(await p.locator('#resultsPage').isVisible());
 await p.locator('[data-page="calculate"]').click();await card('harmonic').click();
 // Real archived harmonic fault: choosing a nominal task must not silently delete its phase phasors.
 const fixture=read('results/index.json').runs.map(r=>read(r.path)).find(r=>(r.requested_job||r.job).fault_case?.type==='harmonic_section');
 assert(fixture,'No real archived fault');const request=fixture.requested_job||fixture.job;
 await p.locator('#importCalculationJob').setInputFiles({name:'fault-request.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(request))});
 await p.waitForFunction(()=>IPBTaskContext().special==='fault');
 const restored=await p.locator('#githubJobJson').inputValue();assert.deepEqual(JSON.parse(restored),request);
 await card('harmonic').click();assert(await action('Вернуться к номинальному заданию').isVisible());
 await action('Оставить прежнее задание').click();assert.equal(await p.locator('#githubJobJson').inputValue(),restored);
 await card('harmonic').click();await action('Вернуться к номинальному заданию').click();assert.equal(await p.evaluate(()=>IPBTaskContext().special),null);
 await p.locator('#copyJobGitHub').click();assert(!JSON.parse(await p.locator('#githubJobJson').inputValue()).fault_case);
 // Save a real archived network request, reload, restore it exactly, then
 // return to the previous nominal editor for the existing launch checks.
 const savedNominal=JSON.parse(await p.locator('#githubJobJson').inputValue());
 const networkEntry=read('studies/shell-network-thermal/index.json').entries[0];
 const networkRequest=read('studies/shell-network-thermal/'+networkEntry.path).requested_job;
 await p.locator('#importCalculationJob').setInputFiles({name:'network-request.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(networkRequest))});
 await p.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('Исходное задание восстановлено'));
 await p.locator('#projectRequestName').fill('Проверка сети');await p.locator('#saveProjectRequest').click();
 assert.match(await p.locator('#projectRequestStatus').textContent(),/Сохранено/);
 await p.reload();await p.locator('[data-page="design"]').click();
 const savedRequest=p.locator('[data-project-request]');assert.equal(await savedRequest.count(),1);
 const firstProject=await p.locator('#projectSelect').inputValue();
 p.once('dialog',d=>d.accept('Второй проект'));
 await p.locator('#newLocalProject').click();
 const secondProject=await p.locator('#projectSelect').inputValue();assert.notEqual(secondProject,firstProject);
 assert.equal(await savedRequest.count(),0);
 await p.locator('#projectSelect').selectOption(firstProject);assert.equal(await savedRequest.count(),1);
 await p.reload();await p.locator('[data-page="design"]').click();
 assert.equal(await p.locator('#projectSelect').inputValue(),firstProject);assert.equal(await savedRequest.count(),1);
 await p.locator('#projectSelect').selectOption(secondProject);assert.equal(await savedRequest.count(),0);
 await p.locator('#projectSelect').selectOption(firstProject);
 await savedRequest.getByRole('button',{name:'Найти результаты и PDF'}).click();
 await p.waitForFunction(()=>document.querySelector('[data-project-request]')?.textContent.includes('Точных совпадений:'));
 assert(await savedRequest.getByRole('link').count()>=1);
 const [projectPdf]=await Promise.all([p.waitForEvent('download'),savedRequest.getByRole('button',{name:'PDF',exact:true}).first().click()]);
 assert.equal(await projectPdf.failure(),null);
 await savedRequest.getByRole('button',{name:'Восстановить задание'}).click();
 await p.locator('#copyJobGitHub').click();assert.deepEqual(JSON.parse(await p.locator('#githubJobJson').inputValue()),networkRequest);
 await p.locator('#importCalculationJob').setInputFiles({name:'nominal.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(savedNominal))});
 await p.waitForFunction(()=>IPBTaskContext().kind==='femm');
 // Current editor, not stale JSON; native export must preserve exact bytes.
 await p.locator('#localLaunchPanel > summary').click();
 const [jobDownload]=await Promise.all([p.waitForEvent('download'),p.locator('#downloadCloudJob').click()]);
 assert.equal(jobDownload.suggestedFilename(),'ipb-job.json');
 const jobBytes=fs.readFileSync(await jobDownload.path());
 assert.equal(jobBytes.toString('utf8'),await p.locator('#githubJobJson').inputValue());
 const localReceipt={schema:'ipb-cloud-dispatch-receipt-v1',repository:'trashchenkov/ipb-studio',workflow:'unified-calculation.yml',ref:'main',api_version:'2026-03-10',run_id:123456789,run_url:'https://github.com/trashchenkov/ipb-studio/actions/runs/123456789',kind:'femm_harmonic',publish_result:false,request_sha256:crypto.createHash('sha256').update(jobBytes).digest('hex'),request_bytes:jobBytes.length,submitted_at:'2026-12-11T00:00:00Z',status:'dispatch_accepted'};
 // Only the external status transport is stubbed. No POST or real dispatch.
 let exactRequests=0;
 await p.route('https://api.github.com/repos/trashchenkov/ipb-studio/actions/runs/123456789',r=>{
  exactRequests++;assert.equal(r.request().method(),'GET');
  return r.fulfill({json:{id:123456789,path:'.github/workflows/unified-calculation.yml',event:'workflow_dispatch',head_branch:'main',head_repository:{full_name:'trashchenkov/ipb-studio'},run_number:42,run_attempt:1,status:'in_progress',conclusion:null,created_at:'2026-12-11T00:00:00Z'}});
 });
 await p.locator('#importCloudReceipt').setInputFiles({name:'receipt.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(localReceipt))});
 await p.waitForFunction(()=>document.getElementById('githubRunSelect').value==='123456789');
 assert.equal(exactRequests,1);
 assert.match(await p.locator('#localLaunchStatus').textContent(),/совпадает с хешем/);
 assert.equal(await p.locator('#githubJobJson').inputValue(),jobBytes.toString('utf8'));
 await p.locator('#importCloudReceipt').setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({...localReceipt,run_url:'https://example.org/'}))});
 await p.waitForFunction(()=>document.getElementById('localLaunchStatus').textContent.includes('отклонена'));
 assert.equal(exactRequests,1);
 assert.equal(await p.locator('#githubRunSelect').inputValue(),'123456789');
 // Browser reload keeps the exact receipt, not the editor, and exact
 // metadata lookup remains useful if both public workflow lists fail.
 await p.route('https://api.github.com/repos/trashchenkov/ipb-studio/actions/workflows/**',r=>r.fulfill({status:503,body:'list unavailable'}));
 await p.reload();
 await p.waitForFunction(()=>document.getElementById('localLaunchStatus').textContent.includes('Восстановлена локальная квитанция #123456789'));
 assert.equal(await p.locator('#githubRunSelect').inputValue(),'123456789');
 await p.locator('#refreshGitHubResults').click();
 await p.waitForFunction(()=>document.getElementById('githubRunState').textContent.includes('Выбранный расчёт #123456789'));
 assert.equal(exactRequests,2);
 assert.match(await p.locator('#githubRunState').textContent(),/выполняется/);
 // A failed exact fetch must never imply success from a public list.
 await p.unroute('https://api.github.com/repos/trashchenkov/ipb-studio/actions/runs/123456789');
 await p.route('https://api.github.com/repos/trashchenkov/ipb-studio/actions/runs/123456789',r=>r.fulfill({status:403,body:'rate limited'}));
 await p.locator('#refreshGitHubResults').click();
 await p.waitForFunction(()=>document.getElementById('githubRunState').textContent.includes('точный запуск #123456789: HTTP 403'));
 assert.equal(await p.locator('#githubRunSelect').inputValue(),'123456789');
 assert.equal(await p.locator('#githubRunLink a').first().getAttribute('href'),localReceipt.run_url);
 await p.locator('#copyJobGitHub').click();
 assert.equal(await p.evaluate(()=>localStorage.getItem('ipb_studio_local_launch_receipt_v1')),null);
 await p.unroute('https://api.github.com/repos/trashchenkov/ipb-studio/actions/workflows/**');
 await p.screenshot({path:path.join(out,'tasks-desktop.png')});
 // All four indexes, exact selected attempt, real archive and request restoration.
 await p.goto(base+'calculations.html');
 await p.waitForFunction(()=>document.getElementById('catalogStatus').textContent.startsWith('Показано'));
 const sources=require('../catalog_ui.js').sources,total=sources.reduce((n,s)=>n+read(s.path)[s.list].length,0);
 assert.equal(await p.locator('#catalogRows tr').count(),total);assert(!(await p.locator('#catalogIssues').isVisible()));
 await p.locator('#catalogType').selectOption('network-thermal');const entries=read('studies/shell-network-thermal/index.json').entries;
 assert.equal(await p.locator('#catalogRows tr').count(),entries.length);
 const chosen=entries[0];await p.locator('#catalogSearch').fill(String(chosen.run_id));
 const target=p.locator('#catalogRows tr[data-catalog-id="'+chosen.id+'"][data-catalog-source="network-thermal"]');assert.equal(await target.count(),1);assert.match(await target.textContent(),new RegExp(chosen.id));
 const expected='./shell-network-thermal.html?id='+encodeURIComponent(chosen.id);
 assert.equal(await target.getByRole('link',{name:'Открыть расчёт',exact:true}).getAttribute('href'),expected);
 assert.equal(await target.getByRole('link',{name:'Восстановить задание',exact:true}).getAttribute('href'),'./index.html?restore=network-thermal:'+encodeURIComponent(chosen.id)+'#calculate');
 // Summary is built only after verifying the actual source JSON.
 const details=target.locator('[data-catalog-summary]');
 await details.locator('summary').click();await details.locator('[data-summary-verified]').waitFor();
 assert.match(await details.locator('[data-summary-metric="total_losses_W"]').textContent(),/Вт$/);
 assert.match(await details.locator('[data-summary-metric="max_main_C"]').textContent(),/°C$/);
 assert.equal(await details.locator('[data-summary-metric="loss_W_per_m"]').count(),0);
 await details.locator('summary').click();
 // Real stored thermal PDF/result/request, checked byte-for-byte against the archive.
 const archiveBase='studies/shell-network-thermal/'+chosen.id+'/';
 for(const [kind,name] of [['report','report.pdf'],['result','result.json'],['request','request.json']]){
   const spec=target.locator('[data-catalog-download="'+kind+'"]');
   const [download]=await Promise.all([p.waitForEvent('download'),spec.click()]);
   assert.equal(await download.failure(),null);
   const bytes=fs.readFileSync(await download.path());
   assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),chosen.files_sha256[name]);
   assert(bytes.equals(fs.readFileSync(path.join(root,archiveBase,name))));
   await p.waitForFunction(()=>document.querySelector('[data-catalog-download-status]')?.textContent==='SHA-256 файла подтверждён.');
 }
 const badUrl=base+archiveBase+'report.pdf';
 await p.route(badUrl,r=>r.fulfill({status:200,body:'corrupted PDF'}));
 let unexpected=0;const onDownload=()=>unexpected++;p.on('download',onDownload);
 await target.locator('[data-catalog-download="report"]').click();
 await p.waitForFunction(()=>document.querySelector('[data-catalog-download-status]')?.textContent.includes('Контрольная сумма файла не совпадает'));
 assert.equal(unexpected,0);p.off('download',onDownload);await p.unroute(badUrl);
 // Compare two real stored electrical/thermal network records. Different
 // physical modes must be rejected even though both expose losses in W.
 await p.locator('#catalogSearch').fill('');
 const choices=p.locator('#catalogRows [data-catalog-compare]');
 assert(await choices.count()>=2);
 await choices.nth(0).check();await choices.nth(1).check();
 await p.locator('#catalogCompare').click();
 await p.waitForFunction(()=>document.getElementById('catalogComparison').textContent.includes('Разные физические режимы'));
 await p.locator('#catalogCompareClear').click();
 assert(await p.locator('#catalogCompare').isDisabled());
 await p.locator('#catalogSearch').fill(String(chosen.run_id));
 await p.screenshot({path:path.join(out,'catalog-desktop.png')});
 await target.getByRole('link',{name:'Восстановить задание',exact:true}).click();
 await p.waitForFunction(()=>document.getElementById('restoreCalculationStatus').textContent.includes('Исходное задание восстановлено'));
 const restoredNetwork=read('studies/shell-network-thermal/'+chosen.path).requested_job;
 await p.locator('#copyJobGitHub').click();assert.deepEqual(JSON.parse(await p.locator('#githubJobJson').inputValue()),restoredNetwork);
 assert.equal(await p.evaluate(()=>IPBTaskContext().kind),chosen.kind==='femm_return_network_thermal'?'return-thermal':'network-thermal');
 await p.setViewportSize({width:390,height:844});await p.goto(base+'calculations.html');
 await p.waitForFunction(()=>document.getElementById('catalogStatus').textContent.startsWith('Показано'));
 const sizes=await p.evaluate(()=>({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));
 assert(sizes.scroll<=sizes.width+2,'Mobile catalog overflows page: '+JSON.stringify(sizes));
 await p.screenshot({path:path.join(out,'catalog-mobile.png')});
 // Failure of one index is disclosed, never converted to empty successful catalog.
 await p.route('**/studies/networks/index.json',r=>r.fulfill({status:503,body:'unavailable'}));
 await p.reload();await p.waitForFunction(()=>document.getElementById('catalogStatus').textContent.startsWith('Показано'));
 assert(await p.locator('#catalogIssues').isVisible());assert.match(await p.locator('#catalogIssues').textContent(),/503/);
 assert.equal(await p.locator('#catalogRows tr').count(),total-read('studies/networks/index.json').entries.length);
 assert.deepEqual(errors,[]);
 console.log('Guided tasks: eight routes, byte-preserving nominal and restored fault, network mode changes, exact archive catalog, real restore, mobile and partial-index failure passed.');
 }finally{await b?.close();server.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
