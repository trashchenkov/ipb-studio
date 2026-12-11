// Real native catalog downloads, independently checked against deployed manifests.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {chromium}=require('playwright');
const releaseCheck=require('./live-site-release.cjs');
const site='https://trashchenkov.github.io/ipb-studio/';
const out=path.resolve(process.argv[2]||'browser/live-catalog');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const expected=process.env.EXPECTED_GENERATOR_SHA||'';
async function get(context,relative){
 const res=await context.request.get(site+relative,{headers:{'Cache-Control':'no-cache'},maxRedirects:0});
 assert.equal(res.status(),200,relative);const bytes=await res.body();
 return {data:JSON.parse(bytes),bytes};
}
(async()=>{const b=await chromium.launch({headless:true});try{
 fs.mkdirSync(out,{recursive:true});
 const c=await b.newContext({acceptDownloads:true});
 const release=await releaseCheck.waitForRelease(c,site,expected);
 const reports=await get(c,'reports/index.json');
 releaseCheck.verifyBytes(release.manifest,'reports/index.json',reports.bytes);
 assert.equal(reports.data.generator_sha,release.manifest.generator_sha);
 assert.equal(reports.data.schema,'ipb-report-index-v1');
 const thermal=await get(c,'studies/shell-network-thermal/index.json');
 releaseCheck.verifyBytes(release.manifest,'studies/shell-network-thermal/index.json',thermal.bytes);
 const {page:p,guard,errors}=await releaseCheck.openCoherentPage(b,site,release,site+'calculations.html',async p=>{
  await p.waitForFunction(()=>document.getElementById('catalogReportStatus')?.textContent.includes('Файлы с контрольными суммами доступны'));
 });
 const cases=[];
 for(const [kind,key] of [['femm','femm'],['distributed','thermal'],['network','network']]){
  const e=reports.data.entries.find(e=>e.kind===kind);
  assert(e,kind);
  const id=e.path.slice(e.path.indexOf('/')+1,-'.pdf'.length);
  cases.push({key,id,files:[{kind:'report',path:'reports/'+e.path,sha:e.pdf_sha256},{kind:'result',path:e.source,sha:e.source_sha256}]});
 }
 for(const e of thermal.data.entries){
  cases.push({key:'network-thermal',id:e.id,files:[['report','report.pdf'],['result','result.json'],['request','request.json']].map(([kind,name])=>({kind,path:'studies/shell-network-thermal/'+e.id+'/'+name,sha:e.files_sha256[name]}))});
 }
 const evidence=[];
 for(const item of cases){
  await p.locator('#catalogType').selectOption(item.key);
  await p.locator('#catalogSearch').fill(item.id);
  const row=p.locator('[data-catalog-source="'+item.key+'"][data-catalog-id="'+item.id+'"]');
  await row.waitFor({state:'visible'});
  assert.equal(await row.count(),1);
  const detail=row.locator('[data-catalog-summary]');
  await detail.locator('summary').click();
  await detail.locator('[data-summary-verified]').waitFor();
  const metricKey=item.key==='network'||item.key==='network-thermal'?'total_losses_W':'loss_W_per_m';
  assert.equal(await detail.locator('[data-summary-metric="'+metricKey+'"]').count(),1);
  await detail.locator('summary').click();
  for(const spec of item.files){
   const button=row.locator('[data-catalog-download="'+spec.kind+'"]');
   const [response,download]=await Promise.all([p.waitForResponse(site+spec.path),p.waitForEvent('download'),button.click()]);
   assert.equal(response.status(),200);assert.equal(sha(await response.body()),spec.sha);
   assert.equal(await download.failure(),null);
   assert(download.url().startsWith('blob:'+new URL(site).origin+'/'));
   const dest=path.join(out,item.key+'-'+item.id.replaceAll('/','-')+'-'+spec.kind+(spec.kind==='report'?'.pdf':'.json'));
   await download.saveAs(dest);
   const bytes=fs.readFileSync(dest);assert.equal(sha(bytes),spec.sha);
   assert.equal(await row.locator('[data-catalog-download-status]').textContent(),'SHA-256 файла подтверждён.');
   evidence.push({source:item.key,id:item.id,kind:spec.kind,url:site+spec.path,sha256:spec.sha,bytes:bytes.length,native_download:true});
  }
 }
 await guard.assertCoherent();
 await releaseCheck.assertSameRelease(c,site,release);
 const after=await get(c,'reports/index.json'),thermalAfter=await get(c,'studies/shell-network-thermal/index.json');
 assert(reports.bytes.equals(after.bytes),'Reports deployment changed during test');
 assert(thermal.bytes.equals(thermalAfter.bytes),'Thermal archive changed during test');
 assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(out,'site-release.json'),release.bytes);
 fs.writeFileSync(path.join(out,'evidence.json'),JSON.stringify({schema:'ipb-live-catalog-downloads-v1',generator_sha:reports.data.generator_sha,site_release_sha256:sha(release.bytes),files:evidence},null,2)+'\n');
 console.log('Live catalog:',cases.length,'exact entries,',evidence.length,'native verified downloads');
 }finally{await b.close();}})().catch(e=>{console.error(e);process.exitCode=1});
