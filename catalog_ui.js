/* A directory of published runs, not a replacement for the validated viewers. */
(function(root,factory){
 const api=factory(root);if(typeof module==='object'&&module.exports)module.exports=api;
})(globalThis,function(root){
'use strict';
const sources=[
 {key:'femm',title:'Магнитные, аварийные и сосредоточенные тепловые расчёты',path:'results/index.json',schema:'ipb-results-index-v1',list:'runs'},
 {key:'thermal',title:'Распределённый нагрев',path:'studies/distributed-thermal/index.json',schema:'ipb-distributed-thermal-index-v1',list:'entries',page:'distributed-thermal.html'},
 {key:'network',title:'Продольные электрические сети',path:'studies/networks/index.json',schema:'ipb-network-index-v1',list:'entries',page:'network-results.html'},
 {key:'network-thermal',title:'Продольные электротепловые сети',path:'studies/shell-network-thermal/index.json',schema:'ipb-shell-network-thermal-index-v1',list:'entries',page:'shell-network-thermal.html'}
];
const positive=n=>Number.isSafeInteger(n)&&n>0;
const validHash=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const validCommit=v=>typeof v==='string'&&/^[a-f0-9]{40}$/.test(v);
const requireValue=(v,message)=>{if(!v)throw Error(message);};
const text=v=>typeof v==='string'?v:'';
const fmt=(v,n=2)=>Number.isFinite(v)?v.toLocaleString('ru-RU',{maximumFractionDigits:n}):'—';
const mode=v=>v==='bonded'?'соединённые оболочки':v==='isolated'?'изолированные оболочки':'';
const shape=v=>v==='four_angles'?'четыре уголка':v==='circular'?'круглый проводник':'';
function row(src,r,archive){
 requireValue(r&&typeof r==='object'&&positive(r.run_id),'Некорректный номер запуска');
 const attempt=archive.attempt(r);
 const run=r.run_id,runLabel='#'+run+(attempt===null?' · попытка неизвестна':' · попытка '+attempt);
 if(src.key==='femm'){
  requireValue(r.path==='results/run-'+run+'.json','Некорректный адрес FEMM');
  return {key:src.key,id:'run-'+run,run,attempt,runLabel,title:'FEMM · сохранённое сечение',
    description:[mode(r.mode),Number.isFinite(r.mesh_mm)?'сетка '+fmt(r.mesh_mm)+' мм':''].filter(Boolean).join(' · '),
    href:'./index.html?run='+run+'#results',sourceURL:archive.sourceURL(r),sourcePath:r.path};
 }
 requireValue(typeof r.case==='string'&&/^[a-z0-9-]{1,80}$/.test(r.case),'Некорректное имя расчёта');
 const legacy='run-'+run+'/'+r.case,modern='run-'+run+'/attempt-'+attempt+'/'+r.case;
 requireValue((r.id===legacy||attempt!==null&&r.id===modern)&&r.path===r.id+'/result.json','Путь не соответствует запуску');
 let title,description;
 if(src.key==='thermal'){
  archive.caseEntry(r);
  title='Распределённый нагрев';
  description=[shape(r.shape),mode(r.mode),Number.isFinite(r.current_rms_A)?fmt(r.current_rms_A/1000)+' кА RMS':''].filter(Boolean).join(' · ');
 }else{
  archive.networkSource(r);requireValue(r.status==='validated','Запись не подтверждена индексом');
  const electrical=src.key==='network';
  requireValue(electrical?['shell','return'].includes(r.kind):['femm_shell_network_thermal','femm_return_network_thermal'].includes(r.kind),'Неизвестный тип сети');
  const ret=['return','femm_return_network_thermal'].includes(r.kind);
  title=(electrical?'Электрическая сеть ':'Электротепловая сеть ')+(ret?'ABC + G':'ABC');
  description=[positive(r.section_count)?'участков: '+r.section_count:'',Number.isFinite(r.length_m)?fmt(r.length_m)+' м':''].filter(Boolean).join(' · ');
 }
 return {key:src.key,id:r.id,run,attempt,runLabel,title,description,caseName:r.case,
    date:text(r.created_at),href:'./'+src.page+'?id='+encodeURIComponent(r.id),
    sourcePath:src.path.slice(0,-'index.json'.length)+r.path,
    sourceHash:src.key==='network'?r.result_sha256:r.files_sha256?.['result.json'],
    storedPdfHash:src.key==='network-thermal'?r.files_sha256?.['report.pdf']:undefined,
    requestHash:src.key==='network-thermal'?r.files_sha256?.['request.json']:undefined,
    restore:'./index.html?restore='+src.key+':'+encodeURIComponent(r.id)+'#calculate',sourceURL:archive.sourceURL(r)};
}
function normalize(src,index,archive){
 requireValue(index?.schema===src.schema&&Array.isArray(index[src.list]),'Неизвестный формат индекса');
 const rows=[],issues=[],seen=new Set();
 for(const item of index[src.list]){
  try{
   const r=row(src,item,archive);requireValue(!seen.has(r.id),'Повтор идентификатора');
   seen.add(r.id);rows.push(r);
  }catch(e){issues.push(String(e.message||e));}
 }
 return {rows,issues};
}
// Generated reports are linked only by exact, locally derived archive paths.
function filesFor(r,manifest){
 const filename=r.id.replaceAll('/','-');
 const file=(path,sha,ext,kind)=>({path,sha,kind,filename:filename+'-'+kind+'.'+ext,
     type:ext==='pdf'?'application/pdf':'application/json'});
 if(r.key==='network-thermal'){
  const base=r.sourcePath.slice(0,-'result.json'.length);
  if(!validHash(r.sourceHash)||!validHash(r.storedPdfHash)||!validHash(r.requestHash))return [];
  return [file(base+'report.pdf',r.storedPdfHash,'pdf','report'),
          file(r.sourcePath,r.sourceHash,'json','result'),
          file(base+'request.json',r.requestHash,'json','request')];
 }
 if(manifest?.schema!=='ipb-report-index-v1'||!validCommit(manifest.generator_sha)||!Array.isArray(manifest.entries))return [];
 const expected=(r.key==='femm'?'femm':r.key==='thermal'?'thermal':'network')+'/'+r.id+'.pdf';
 const kind=r.key==='thermal'?'distributed':r.key;
 const candidates=manifest.entries.filter(e=>e&&e.path===expected);
 if(candidates.length!==1)return [];
 const e=candidates[0];
 if(e.kind!==kind||e.run_id!==r.run||e.source!==r.sourcePath||
    (r.key!=='femm'&&e.case!==r.caseName)||!validHash(e.source_sha256)||!validHash(e.pdf_sha256)||
    (r.sourceHash!==undefined&&(!validHash(r.sourceHash)||e.source_sha256!==r.sourceHash)))return [];
 return [file('reports/'+expected,e.pdf_sha256,'pdf','report'),
         file(r.sourcePath,e.source_sha256,'json','result')];
}
const api={sources,normalize,row,filesFor};
if(!root.document)return api;
const doc=root.document,$=id=>doc.getElementById(id);
function node(tag,content,attrs={}){
 const e=doc.createElement(tag);if(content!==null)e.textContent=content;
 for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);return e;
}
function link(label,href){return node('a',label,{href});}
function downloadButton(label,spec,status){
 const b=node('button',label,{type:'button','data-catalog-download':spec.kind});
 b.addEventListener('click',async()=>{
  b.disabled=true;status.textContent='Проверяется SHA-256 файла…';
  try{
   if(!root.crypto?.subtle)throw Error('Проверка требует HTTPS');
   const response=await fetch('./'+spec.path,{cache:'no-cache'});
   requireValue(response.ok,'HTTP '+response.status);
   const bytes=await response.arrayBuffer();
   const digest=Array.from(new Uint8Array(await root.crypto.subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');
   requireValue(digest===spec.sha,'Контрольная сумма файла не совпадает');
   if(spec.type==='application/pdf')requireValue(new TextDecoder().decode(bytes.slice(0,5))==='%PDF-','Некорректный PDF');
   else JSON.parse(new TextDecoder().decode(bytes));
   const url=URL.createObjectURL(new Blob([bytes],{type:spec.type}));
   const a=node('a',null,{href:url,download:spec.filename});doc.body.append(a);a.click();a.remove();
   setTimeout(()=>URL.revokeObjectURL(url),5000);
   status.textContent='SHA-256 файла подтверждён.';
  }catch(e){status.textContent='Файл не принят: '+e.message;}
  finally{b.disabled=false;}
 });
 return b;
}
async function boot(){
 const host=$('catalogRows');if(!host)return;
 const select=$('catalogType'),search=$('catalogSearch'),status=$('catalogStatus'),errors=$('catalogIssues');
 const desired=new URLSearchParams(root.location.search).get('type');
 if(sources.some(s=>s.key===desired))select.value=desired;
 let all=[],manifest=null;
 function render(){
  const tokens=search.value.toLocaleLowerCase('ru').trim().split(/\s+/).filter(Boolean);
  const matches=all.filter(r=>(select.value==='all'||select.value===r.key)&&tokens.every(t=>[r.title,r.description,r.runLabel,r.id,r.date].join(' ').toLocaleLowerCase('ru').includes(t)));
  host.replaceChildren();
  for(const r of matches){
   const tr=node('tr',null,{'data-catalog-id':r.id,'data-catalog-source':r.key});
   const cell=node('td',null);
   cell.append(node('strong',r.title),node('div',r.description,{class:'muted'}));
   const ident=node('td',null);ident.append(node('div',r.runLabel),node('small',r.id,{class:'muted'}));
   if(r.date)ident.append(node('div',r.date.slice(0,10),{class:'muted'}));
   const actions=node('td',null,{class:'catalog-actions'});
   actions.append(link('Открыть расчёт',r.href));
   if(r.restore)actions.append(link('Восстановить задание',r.restore));
   actions.append(link('Исходный запуск ↗',r.sourceURL));
   const downloads=filesFor(r,manifest);
   if(downloads.length){
    const group=node('div',null,{class:'catalog-downloads'});
    const message=node('div','',{role:'status',class:'muted','data-catalog-download-status':''});
    for(const spec of downloads){
     const label=spec.kind==='report'?'PDF':spec.kind==='request'?'Задание JSON':'Результат JSON';
     group.append(downloadButton(label,spec,message));
    }
    actions.append(group,message);
   }
   tr.append(cell,ident,actions);host.append(tr);
  }
  status.textContent='Показано '+matches.length+' из '+all.length+' записей доступных индексов.';
 }
 select.addEventListener('change',render);search.addEventListener('input',render);
 status.textContent='Загружаются четыре каталога…';
 const reportPromise=fetch('./reports/index.json',{cache:'no-store'}).then(async response=>{
   requireValue(response.ok,'HTTP '+response.status);
   const m=await response.json();
   requireValue(m.schema==='ipb-report-index-v1'&&validCommit(m.generator_sha)&&Array.isArray(m.entries),'Неверный манифест отчётов');
   return m;
 }).catch(()=>null);
 const loaded=await Promise.allSettled(sources.map(async src=>{
   const res=await fetch('./'+src.path,{cache:'no-store'});
   requireValue(res.ok,'HTTP '+res.status);
   return normalize(src,await res.json(),root.IPBStudyArchive);
 }));
 const warnings=[];
 for(let i=0;i<loaded.length;i++){
  const r=loaded[i],s=sources[i];
  if(r.status!=='fulfilled')warnings.push(s.title+': индекс недоступен — '+r.reason.message);
  else{
   all.push(...r.value.rows);
   if(r.value.issues.length)warnings.push(s.title+': отклонено записей '+r.value.issues.length+'; '+r.value.issues[0]);
  }
 }
 manifest=await reportPromise;
 const count=all.filter(r=>filesFor(r,manifest).length>0).length;
 $('catalogReportStatus').textContent=manifest?
   'Файлы с контрольными суммами доступны для '+count+' из '+all.length+' записей. SHA-256 проверяется при скачивании.':
   'Индекс генерируемых PDF недоступен; прямое скачивание доступно для '+count+' записей с сохранёнными отчётами. Остальные открываются в штатных просмотрщиках.';
 all.sort((a,b)=>b.run-a.run||(b.attempt||0)-(a.attempt||0)||a.id.localeCompare(b.id));
 if(warnings.length){errors.hidden=false;errors.textContent=warnings.join(' · ');}
 render();
}
if(doc.readyState==='loading')doc.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
return api;
});
