/* Bind browser checks to the requested publication, independently of latest. */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const archive=require('../study_archive_ui.js');
module.exports=function(root,study,out,argv=process.argv.slice(3)){
 const [run,attempt]=argv;
 if(run!==undefined){assert.match(run,/^[1-9][0-9]*$/);assert.match(attempt||'',/^[1-9][0-9]*$/);}
 const requested=run===undefined?null:`run-${run}/attempt-${attempt}`;
 const search=requested?'?'+new URLSearchParams({study,source:requested}):'';
 const observed=new Set();
 function select(index){return archive.select(index,study,search);}
 function watch(page){page.on('response',response=>{if(response.ok())observed.add(new URL(response.url()).pathname);});}
 async function link(page,selector){if(requested)await page.locator(selector).evaluate((element,query)=>{const url=new URL(element.href);url.search=query;element.href=url.href;},search);}
 async function check(page,selector){
  const directory=path.join(root,'studies',study),index=JSON.parse(fs.readFileSync(path.join(directory,'index.json'),'utf8')),entry=archive.summary(select(index));
  const expected=archive.sourceURL(entry),source='studies/'+study+'/'+entry.path;
  await page.waitForFunction(({selector,expected})=>document.querySelector(selector)?.getAttribute('href')===expected,{selector,expected});
  assert(observed.has('/'+source),'Browser did not fetch the selected publication: '+source);
  if(requested){const url=new URL(page.url());assert.equal(url.searchParams.get('study'),study);assert.equal(url.searchParams.get('source'),requested);}
  const evidence={schema:'ipb-study-browser-source-v1',study,requested_source:requested,selected_source:entry.id||'run-'+entry.run_id,
   run_id:entry.run_id,run_attempt:archive.attempt(entry),source_commit_sha:entry.source_commit_sha,run_url:expected,
   source_path:source,source_sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(root,source))).digest('hex'),
   index_latest_source:index.id||'run-'+index.run_id,selected_source_fetched:true,exact_source_link_verified:true};
  fs.mkdirSync(out,{recursive:true});fs.writeFileSync(path.join(out,'selected-source.json'),JSON.stringify(evidence,null,2)+'\n');
  console.log('Browser source verified: '+evidence.selected_source+'; index latest '+evidence.index_latest_source);
  return evidence;
 }
 return {requested,search,select,watch,link,check};
};
