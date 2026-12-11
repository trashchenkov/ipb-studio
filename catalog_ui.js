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
const Archive=root.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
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
  archive.femmIndex(r);
  requireValue(r.path==='results/run-'+run+'.json','Некорректный адрес FEMM');
  return {key:src.key,id:'run-'+run,run,attempt,runLabel,title:'FEMM · сохранённое сечение',
    description:[mode(r.mode),Number.isFinite(r.mesh_mm)?'сетка '+fmt(r.mesh_mm)+' мм':''].filter(Boolean).join(' · '),
    href:'./index.html?run='+run+'#results',sourceURL:archive.sourceURL(r),sourcePath:r.path,indexEntry:r};
 }
 requireValue(typeof r.case==='string'&&/^[a-z0-9-]{1,80}$/.test(r.case),'Некорректное имя расчёта');
 const legacy='run-'+run+'/'+r.case,modern='run-'+run+'/attempt-'+attempt+'/'+r.case;
 requireValue((r.id===legacy||attempt!==null&&r.id===modern)&&r.path===r.id+'/result.json','Путь не соответствует запуску');
 let title,description;
 if(src.key==='thermal'){
  archive.caseEntry(r);archive.thermalIntegrity(r);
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
    indexEntry:r,date:text(r.created_at),href:'./'+src.page+'?id='+encodeURIComponent(r.id),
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
 if(r.key==='femm'){
  const indexed=r.indexEntry;
  if(indexed.source_provenance_version===2||Object.hasOwn(e,'source_provenance_version')||Object.hasOwn(e,'source_commit_sha')){
   if(indexed.source_provenance_version!==2||e.source_provenance_version!==2||
      e.source_commit_sha!==indexed.source_commit_sha||e.run_attempt!==r.attempt)return [];
  }
 }
 if(e.kind!==kind||e.run_id!==r.run||e.source!==r.sourcePath||
    (r.key!=='femm'&&e.case!==r.caseName)||!validHash(e.source_sha256)||!validHash(e.pdf_sha256)||
    (r.sourceHash!==undefined&&(!validHash(r.sourceHash)||e.source_sha256!==r.sourceHash)))return [];
 return [file('reports/'+expected,e.pdf_sha256,'pdf','report'),
         file(r.sourcePath,e.source_sha256,'json','result')];
}
// One common presentation of the *verified payload*, never a new solve.
// The labels distinguish W/m from W and calculated maxima from input temperatures.
function summarizeResult(entry,obj){
 const check=(v,message)=>requireValue(v,message);
 const finite=v=>typeof v==='number'&&Number.isFinite(v);
 const number=(v,message)=>{check(finite(v),message);return v;};
 const maximum=(values,message)=>{check(values.length&&values.every(finite),message);return Math.max(...values);};
 const identity=(p,runKey,attemptKey)=>{
  check(p?.[runKey]===entry.run,'Номер исходного запуска не совпадает');
  if(entry.attempt!==null)check(p[attemptKey]===entry.attempt,'Попытка исходного запуска не совпадает');
 };
 let job,title,limit,kind,losses,network=false,sections=null;
 const metrics=[],inputs=[];
 const item=(list,key,label,value,unit='')=>list.push({key,label,value,unit});
 const metric=(key,label,v,unit)=>item(metrics,key,label,number(v,'Нет показателя: '+label),unit);
 const input=(key,label,v,unit='')=>item(inputs,key,label,v,unit);
 const tempMax=(rows,region,label)=>{
  const values=rows.filter(r=>r.region===region).map(r=>r.max_C);
  metric('max_'+region+'_C',label,maximum(values,'Нет температурного поля '+region),'°C');
 };
 if(entry.key==='femm'){
  check(obj.schema==='ipb-femm-result-v2'&&obj.provenance?.status==='validated','Неверный результат FEMM');
  identity(obj.provenance,'workflow_run_id','workflow_run_attempt');
  Archive.femmMatches(entry.indexEntry,obj);
  job=obj.job;const r=obj.result;
  check(Array.isArray(r?.regions)&&r.regions.length===6&&new Set(r.regions.map(v=>v.phase+':'+v.region)).size===6,'Неполные металлические области');
  const t=r.thermal;
  kind=t?'coupled':job.fault_case?.type==='harmonic_section'||job.electrical.fault_phasors_rms_A?'fault':'harmonic';
  title=kind==='coupled'?'Сосредоточенный связанный нагрев':kind==='fault'?'Гармоническое аварийное сечение':'Номинальный магнитный расчёт';
  limit=kind==='coupled'?'Рассчитаны средние температуры металлов, не локальные максимумы.':
    kind==='fault'?'Гармоническая постановка, не переходный процесс КЗ и не проверка механической стойкости.':
    'Температуры заданы для расчёта сопротивления. Силы — погонные электромагнитные нагрузки, не механические напряжения.';
  losses=r.regions.reduce((s,v)=>s+number(v.P_W_per_m,'Неизвестны потери FEMM'),0);
  metric('loss_W_per_m','Суммарные потери трёх фаз',losses,'Вт/м');
  if(obj.field){
   const field=obj.field;
   check(field.unit==='T'&&Array.isArray(field.values)&&field.values.length===field.nx*field.ny,'Неверная выборка магнитного поля');
   const values=field.values.filter(finite);check(values.length>0&&values.every(v=>v>=0),'Нет корректных значений B');
   metric('sampled_B_max_mT','Максимум B RMS по выборке',1000*values.reduce((a,b)=>Math.max(a,b),0),'мТ');
  }
  if(t){
   check(t.converged===true,'Нагрев не согласован');
   const ts=['A','B','C'].map(p=>t.final_temperatures_C[p]);
   metric('max_mean_main_C','Наибольшая средняя T проводника',maximum(ts.map(v=>v.conductor_C),'Нет средних температур'),'°C');
   metric('max_mean_shell_C','Наибольшая средняя T оболочки',maximum(ts.map(v=>v.shell_C),'Нет средних температур'),'°C');
   metric('iterations','Итераций',t.iterations,'');
  }
 }else if(entry.key==='thermal'){
  check(obj.schema==='ipb-distributed-thermal-publication-v1'&&obj.result?.converged===true,'Неверное распределённое решение');
  identity(obj.provenance,'run_id','run_attempt');check(obj.provenance.id===entry.id,'Другой идентификатор температурного поля');
  Archive.thermalMatches(entry.indexEntry,obj.provenance);
  check(obj.result.schema==='ipb-distributed-thermal-result-v1','Неверный тип теплового результата');
  const r=obj.result,h=r.history.at(-1);job=r.final_job;kind='distributed';title='Распределённый связанный нагрев';
  limit='Максимумы дискретного температурного поля; эффективный k зазора, без CFD и осевого переноса.';
  metric('loss_W_per_m','Суммарные потери трёх фаз',h.total_loss_W_per_m,'Вт/м');
  tempMax(h.regions,'main','Максимальная T проводника');
  tempMax(h.regions,'shell','Максимальная T оболочки');
  metric('iterations','Итераций',h.iteration,'');
 }else if(entry.key==='network'||entry.key==='network-thermal'){
  network=true;const heated=entry.key==='network-thermal';
  const abc=heated?'ipb-shell-network-thermal-result-v1':'ipb-shell-network-result-v1';
  const ret=heated?'ipb-return-network-thermal-result-v1':'ipb-return-network-result-v1';
  check([abc,ret].includes(obj.schema),'Неверный тип продольной сети');
  const hasG=obj.schema===ret,req=heated?obj.requested_job.network:obj.requested_job;
  const indexKind=heated?(hasG?'femm_return_network_thermal':'femm_shell_network_thermal'):(hasG?'return':'shell');
  check(entry.indexEntry.kind===indexKind,'Тип сети не соответствует записи архива');
  check(req.schema===(hasG?'ipb-return-network-job-v1':'ipb-shell-network-job-v1'),'Неверный тип задания сети');
  job=req.electromagnetic_job;kind=heated?(hasG?'return-thermal':'network-thermal'):(hasG?'return-network':'network');
  title=(heated?'Электротепловая сеть ':'Электрическая сеть ')+(hasG?'ABC + G':'ABC');
  limit=(heated?'Поперечные температуры участков, без CFD, осевого переноса и тепла контактов.':'Температуры заданы; потери относятся к фактическим длинам участков и связям.')+(hasG?' G — металл, не грунт.':'');
  const final=heated?obj.history.at(-1):obj;
  if(heated)check(obj.converged===true&&final.converged===true,'Сеть не согласована');
  sections=final.sections;const lengths=req.lengths_m;
  check(Array.isArray(lengths)&&lengths.length&&lengths.every(v=>finite(v)&&v>0)&&Array.isArray(sections)&&sections.length===lengths.length,'Неверные длины участков');
  check(sections.every((s,i)=>s.index===i+1&&s.length_m===lengths[i]),'Длины участков не совпадают');
  input('length_m','Физическая длина',lengths.reduce((a,b)=>a+b,0),'м');input('sections','Участков',sections.length);
  const c=final.checks;
  const near=(a,b)=>finite(a)&&finite(b)&&Math.abs(a-b)<=1e-7*Math.max(1,Math.abs(a),Math.abs(b));
  check(sections.length===entry.indexEntry.section_count&&near(lengths.reduce((a,b)=>a+b,0),entry.indexEntry.length_m)&&near(c.total_losses_W,entry.indexEntry.total_losses_W),'Потери или длина не соответствуют записи архива');
  metric('total_losses_W','Полные электрические потери',c.total_losses_W,'Вт');
  metric('metal_losses_W','Потери в металлах',c.metal_losses_W,'Вт');
  const links=c.link_losses_W??c.contact_losses_W;
  if(finite(links))metric('contact_losses_W','Потери связей',links,'Вт');
  if(heated){
   const rows=sections.flatMap(s=>s.thermal.regions);
   tempMax(rows,'main','Максимальная T проводника');
   tempMax(rows,'shell','Максимальная T оболочки');
   if(hasG)metric('max_return_C','Максимальная T шины G',maximum(sections.map(s=>s.return_thermal?.max_C),'Нет температурного поля G'),'°C');
   metric('iterations','Итераций',final.iteration,'');
  }
 }else throw Error('Неизвестный архив');
 check(job?.schema==='ipb-femm-job-v1','Неизвестная электромагнитная постановка');
 const g=job.geometry,e=job.electrical,s=job.solver,m=job.materials;
 check(g&&e&&s&&m,'Неполные исходные условия');
 const conductor=g.conductor_shape||'circular';
 check(['circular','four_angles'].includes(conductor),'Неизвестная форма проводника');
 input('shape','Проводник',shape(conductor));input('layout','Компоновка',Array.isArray(g.phase_centers_mm)?'Заданные центры ABC':'В ряд');
 input('shell_diameter_mm','Наружный диаметр оболочки',number(g.shell_outer_diameter_mm,'Нет диаметра оболочки'),'мм');
 if(conductor==='circular')input('conductor_diameter_mm','Наружный диаметр проводника',number(g.conductor_outer_diameter_mm,'Нет диаметра проводника'),'мм');
 else input('conductor_size_mm','Размер сборки',fmt(number(g.conductor_width_mm,'Нет ширины'))+' × '+fmt(number(g.conductor_height_mm,'Нет высоты')),'мм');
 input('current_A',kind==='fault'?'Максимальный фазный ток RMS':'Заданный ток фазы RMS',number(e.phase_current_rms_A,'Нет фазного тока'),'А');
 input('frequency_hz','Частота',number(e.frequency_hz,'Нет частоты'),'Гц');
 if(!network)input('shell_mode','Связи оболочек',mode(e.mode)||'Неизвестно');
 input('mesh_mm','Сетка металла',number(s.mesh_mm,'Нет размера сетки'),'мм');
 if(kind==='harmonic'||kind==='fault'||kind==='network'||kind==='return-network'){
  const temps=m.phase_temperatures_C;
  for(const [key,name] of [['conductor_C','T проводника'],['shell_C','T оболочки']]){
   const vals=temps?['A','B','C'].map(p=>temps[p][key]):[m[key]];
   check(vals.every(finite),'Неизвестны заданные температуры');
   const lo=Math.min(...vals),hi=Math.max(...vals);
   input('input_'+key,'Заданная '+name,lo===hi?lo:fmt(lo)+' – '+fmt(hi),'°C');
  }
 }
 // Keep the complete requested input for comparison, not the final heated
 // electromagnetic job. Old archives without a request retain their job
 // but are explicitly marked as not having a separately recorded request.
 const request=entry.key==='femm'?(obj.requested_job||obj.job):
   entry.key==='thermal'?(obj.result.requested_job||obj.requested_job||null):obj.requested_job;
 return {kind,title,limit,inputs,metrics,request:request??null,
   requestExplicit:entry.key==='femm'?!!obj.requested_job:!!request};
}
async function verifiedBytes(spec,fetcher=root.fetch,subtle=root.crypto?.subtle){
 requireValue(subtle,'Проверка требует HTTPS');
 const response=await fetcher('./'+spec.path,{cache:'no-cache'});
 requireValue(response.ok,'HTTP '+response.status);
 const bytes=await response.arrayBuffer();
 const digest=Array.from(new Uint8Array(await subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');
 requireValue(digest===spec.sha,'Контрольная сумма файла не совпадает');
 return bytes;
}
// Compare numerical quantities only within the same physical mode, with
// matching metric identifiers AND units. Differences in inputs remain visible.
function compareSummaries(a,b){
 requireValue(a.kind===b.kind,'Разные физические режимы: численные разности не рассчитываются');
 const map=items=>{
  const m=new Map();
  for(const v of items){requireValue(!m.has(v.key),'Повтор показателя');m.set(v.key,v);}
  return m;
 };
 const x=map(a.metrics),y=map(b.metrics);
 const metrics=[];
 for(const key of new Set([...x.keys(),...y.keys()])){
  const u=x.get(key),v=y.get(key);
  if(u&&v)requireValue(u.unit===v.unit,'Несовместимые единицы: '+key);
  const delta=u&&v?v.value-u.value:null;
  metrics.push({key,label:(u||v).label,unit:(u||v).unit,a:u?.value??null,b:v?.value??null,
    delta,percent:delta!==null&&u.value!==0?100*delta/Math.abs(u.value):null});
 }
 // Recursive exact input differences: no rounded display values as equality
 // evidence. Missing keys and null values are distinct.
 const differences=[];
 function walk(u,v,p){
  if(u===v)return;
  if(u!==undefined&&v!==undefined&&u!==null&&v!==null&&typeof u==='object'&&typeof v==='object'&&Array.isArray(u)===Array.isArray(v)){
   for(const k of new Set([...Object.keys(u),...Object.keys(v)]))walk(u[k],v[k],p?p+'.'+k:k);
  }else differences.push({path:p,a:u,b:v});
 }
 if(a.request!==null&&b.request!==null)walk(a.request,b.request,'');
 return {metrics,differences,requestsAvailable:a.request!==null&&b.request!==null,
  requestsExplicit:a.requestExplicit&&b.requestExplicit};
}
function comparisonURL(a,b){
 requireValue(a.key===b.key&&a.id!==b.id,'Нужны две разные записи одного архива');
 const params=new URLSearchParams({compareSource:a.key,a:a.id,b:b.id});
 return './calculations.html?'+params;
}
function fieldComparisonURL(a,b){
 if(a.key!==b.key||a.id===b.id)return null;
 if(a.key==='femm')return './index.html?'+new URLSearchParams({compareA:String(a.run),compareB:String(b.run)})+'#compare';
 if(a.key==='thermal')return './distributed-thermal.html?'+new URLSearchParams({id:a.id,compare:b.id});
 return null;
}
function requestMatches(a,b){
 if(a===b)return true;
 if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
 const x=Object.keys(a),y=Object.keys(b);
 return x.length===y.length&&x.every(k=>Object.hasOwn(b,k)&&requestMatches(a[k],b[k]));
}
async function findProjectResults(request,fetcher=root.fetch,subtle=root.crypto?.subtle){
 const issues=[],matches=[];
 const keys={
  'ipb-femm-job-v1':'femm','ipb-distributed-thermal-job-v1':'thermal',
  'ipb-shell-network-job-v1':'network','ipb-return-network-job-v1':'network',
  'ipb-shell-network-thermal-job-v1':'network-thermal','ipb-return-network-thermal-job-v1':'network-thermal'
 };
 requireValue(Object.hasOwn(keys,request?.schema),'Неизвестная схема задания');
 const src=sources.find(s=>s.key===keys[request.schema]);
 async function json(path){
  const r=await fetcher('./'+path,{cache:'no-cache'});
  requireValue(r.ok,'HTTP '+r.status+' · '+path);return r.json();
 }
 const normalized=normalize(src,await json(src.path),Archive);issues.push(...normalized.issues);
 let manifest=null;
 if(src.key!=='network-thermal')manifest=await json('reports/index.json');
 for(let i=0;i<normalized.rows.length;i+=4){
  await Promise.all(normalized.rows.slice(i,i+4).map(async row=>{
   try{
    const files=filesFor(row,manifest),spec=files.find(f=>f.kind==='result');
    requireValue(spec,'Нет проверяемого JSON');
    const obj=JSON.parse(new TextDecoder().decode(await verifiedBytes(spec,fetcher,subtle)));
    const summary=summarizeResult(row,obj);
    // A coupled result's final job is NOT the requested job.
    if(summary.kind==='coupled'&&!summary.requestExplicit)throw Error('Нет исходного задания связанного расчёта');
    if(requestMatches(request,summary.request))matches.push({row,summary,files});
   }catch(e){issues.push(row.id+': '+e.message);}
  }));
 }
 matches.sort((a,b)=>b.row.run-a.row.run||a.row.id.localeCompare(b.row.id));
 return {matches,issues,checked:normalized.rows.length};
}
const api={sources,normalize,row,filesFor,summarizeResult,verifiedBytes,compareSummaries,requestMatches,findProjectResults,comparisonURL,fieldComparisonURL};
root.IPBCatalog=api;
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
   const bytes=await verifiedBytes(spec);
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
function detailDisclosure(entry,spec){
 const d=node('details',null,{class:'catalog-summary','data-catalog-summary':''});
 d.append(node('summary','Краткие результаты'));
 const content=node('div',null,{class:'catalog-summary-content',role:'status'});
 d.append(content);
 let state='idle';
 function values(items){
  const dl=node('dl',null);
  for(const v of items){
   dl.append(node('dt',v.label),node('dd',(typeof v.value==='number'?fmt(v.value):v.value)+(v.unit?' '+v.unit:''),{'data-summary-metric':v.key}));
  }
  return dl;
 }
 d.addEventListener('toggle',async()=>{
  if(!d.open||state==='loading'||state==='done')return;
  state='loading';content.textContent='Проверяется исходный JSON…';
  try{
   const bytes=await verifiedBytes(spec),obj=JSON.parse(new TextDecoder().decode(bytes));
   const s=summarizeResult(entry,obj);
   content.replaceChildren(node('strong',s.title),node('h4','Основные результаты'),values(s.metrics),
      node('h4','Исходные условия'),values(s.inputs),node('p',s.limit,{class:'muted'}),
      node('p','Исходный JSON: SHA-256 подтверждён. Для подробных полей откройте расчёт.',{class:'muted','data-summary-verified':''}));
   state='done';
  }catch(e){state='idle';content.textContent='Краткий результат не принят: '+e.message+'. Закройте и откройте для повторной проверки.';}
 });
 return d;
}
async function boot(){
 const host=$('catalogRows');if(!host)return;
 const select=$('catalogType'),search=$('catalogSearch'),status=$('catalogStatus'),errors=$('catalogIssues');
 const query=new URLSearchParams(root.location.search),desired=query.get('type');
 const selectedSource=query.get('source'),selectedRecord=query.get('id');
 if(sources.some(s=>s.key===desired))select.value=desired;
 let all=[],manifest=null;
 const chosen=new Map(),compareButton=$('catalogCompare'),compareHost=$('catalogComparison'),compareStatus=$('catalogCompareStatus');
 let comparisonVersion=0,detailVersion=0;
 const detail=$('catalogDetail'),detailBody=$('catalogDetailBody');
 $('catalogDetailClose').addEventListener('click',()=>{detailVersion++;detail.hidden=true;detailBody.replaceChildren();});
 async function openDetail(r){
  const version=++detailVersion;
  detail.hidden=false;detailBody.replaceChildren(node('p','Проверяется исходный JSON…',{role:'status'}));
  detail.scrollIntoView({block:'start'});
  try{
   const files=filesFor(r,manifest),spec=files.find(v=>v.kind==='result');
   requireValue(spec,'Нет проверяемого исходного JSON');
   const s=summarizeResult(r,JSON.parse(new TextDecoder().decode(await verifiedBytes(spec))));
   if(version!==detailVersion)return;
   const values=items=>{
    const dl=node('dl',null,{class:'result-detail-values'});
    for(const v of items)dl.append(node('dt',v.label),node('dd',(typeof v.value==='number'?fmt(v.value,6):v.value)+(v.unit?' '+v.unit:''),{'data-detail-metric':v.key}));
    return dl;
   };
   const links=node('div',null,{class:'result-detail-actions'});
   links.append(link('Поля и подробные численные результаты ↗',r.href),link('Исходный запуск ↗',r.sourceURL));
   if(r.restore)links.append(link('Восстановить исходное задание',r.restore));
   const downloads=node('div',null,{class:'catalog-downloads'}),message=node('p','',{role:'status',class:'muted'});
   for(const f of files)downloads.append(downloadButton(f.kind==='report'?'PDF':f.kind==='request'?'Задание JSON':'Результат JSON',f,message));
   const full=node('details',null);
   full.append(node('summary',s.requestExplicit?'Полное исходное задание':'Сохранённые параметры расчёта'));
   full.append(node('pre',s.request?JSON.stringify(s.request,null,2):'Исходное задание отсутствует.'));
   detailBody.replaceChildren(node('h3',s.title),node('p',r.runLabel+' · '+r.id,{class:'muted'}),node('p','SHA-256 исходного JSON подтверждён.',{'data-detail-verified':'',class:'muted'}),
    node('h4','Результаты'),values(s.metrics),node('h4','Исходные условия'),values(s.inputs),node('p',s.limit,{class:'warning'}),links,downloads,message,full);
  }catch(e){if(version===detailVersion)detailBody.replaceChildren(node('p','Результат не принят: '+e.message,{class:'warning',role:'status'}));}
 }

 const identity=r=>r.key+':'+r.id;
 function syncSelection(){
  comparisonVersion++;
  compareHost.replaceChildren();
  compareButton.disabled=chosen.size!==2;
  compareStatus.textContent='Выбрано '+chosen.size+' из 2. '+[...chosen.values()].map(r=>r.title+' · '+r.id).join(' / ');
  for(const box of host.querySelectorAll('[data-catalog-compare]')){
   box.checked=chosen.has(box.value);box.disabled=chosen.size===2&&!box.checked;
  }
 }
 $('catalogCompareClear').addEventListener('click',()=>{chosen.clear();syncSelection();});
 compareButton.addEventListener('click',async()=>{
  const version=++comparisonVersion,entries=[...chosen.values()];
  if(entries.length!==2)return;
  compareButton.disabled=true;compareHost.replaceChildren(node('p','Проверяются два исходных JSON…',{role:'status'}));
  try{
   const summaries=await Promise.all(entries.map(async r=>{
    const spec=filesFor(r,manifest).find(v=>v.kind==='result');
    requireValue(spec,'Нет проверяемого исходного JSON');
    const bytes=await verifiedBytes(spec);
    return summarizeResult(r,JSON.parse(new TextDecoder().decode(bytes)));
   }));
   if(version!==comparisonVersion)return;
   const c=compareSummaries(...summaries);
   const show=(v,unit='')=>v===null||v===undefined?'—':typeof v==='number'?fmt(v,6)+(unit?' '+unit:''):typeof v==='string'?v:JSON.stringify(v);
   const table=node('table',null),thead=node('thead',null),head=node('tr',null);
   for(const h of ['Показатель','A: '+entries[0].id,'B: '+entries[1].id,'B − A','Изменение, %'])head.append(node('th',h));
   thead.append(head);table.append(thead);const body=node('tbody',null);
   for(const m of c.metrics){
    const tr=node('tr',null,{'data-comparison-metric':m.key});
    for(const v of [m.label,show(m.a,m.unit),show(m.b,m.unit),show(m.delta,m.unit),show(m.percent)])tr.append(node('td',v));
    body.append(tr);
   }
   table.append(body);const wrap=node('div',null,{class:'tablewrap'});wrap.append(table);
   const changes=node('details',null);changes.open=true;
   changes.append(node('summary','Различия исходных данных: '+(c.requestsAvailable?c.differences.length:'не установлены')));
   if(!c.requestsAvailable)changes.append(node('p','Полное исходное задание отсутствует хотя бы у одной записи.'));
   else{
    if(!c.requestsExplicit)changes.append(node('p','Для части записей использовано сохранённое job вместо отдельно записанного исходного задания.'));
    const dl=node('dl',null,{class:'comparison-diff'});
    for(const d of c.differences)dl.append(node('dt',d.path),node('dd','A: '+show(d.a)+'; B: '+show(d.b)));
    changes.append(dl);
   }
   compareHost.replaceChildren(node('h3',summaries[0].title),node('p','SHA-256 обоих JSON подтверждён. Разность B − A; процент от |A|. При нуле A процент не определён.',{class:'muted','data-comparison-verified':''}),
     node('p','Сопоставление архивных чисел, не доказательство эквивалентности условий или сеточной сходимости. '+summaries[0].limit,{class:'warning'}),wrap,changes);
   const routes=node('div',null,{class:'result-detail-actions'});
   routes.append(link('Ссылка на это сравнение',comparisonURL(...entries)));
   const fields=fieldComparisonURL(...entries);
   if(fields)routes.append(link('Сравнить карты выбранных расчётов',fields));
   compareHost.append(routes);
  }catch(e){if(version===comparisonVersion)compareHost.replaceChildren(node('p','Сравнение не выполнено: '+e.message,{class:'warning',role:'status'}));}
  finally{if(version===comparisonVersion)compareButton.disabled=chosen.size!==2;}
 });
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
   const source=downloads.find(v=>v.kind==='result');
   if(source){
    const detailButton=node('button','Сводка расчёта',{type:'button','data-catalog-detail':''});
    detailButton.addEventListener('click',()=>openDetail(r));actions.append(detailButton);
    cell.append(detailDisclosure(r,source));
    const box=node('input',null,{type:'checkbox',value:identity(r),'data-catalog-compare':''});
    box.checked=chosen.has(identity(r));box.disabled=chosen.size===2&&!box.checked;
    box.addEventListener('change',()=>{
     if(box.checked&&chosen.size<2)chosen.set(identity(r),r);else chosen.delete(identity(r));
     syncSelection();
    });
    const label=node('label',null,{class:'catalog-compare-choice'});label.append(box,doc.createTextNode(' Сравнить'));cell.append(label);
   }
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
 if(query.has('compareSource')||query.has('a')||query.has('b')){
  const source=query.get('compareSource'),a=query.get('a'),b=query.get('b');
  const x=all.filter(r=>r.key===source&&r.id===a),y=all.filter(r=>r.key===source&&r.id===b);
  if(x.length===1&&y.length===1&&a!==b&&filesFor(x[0],manifest).some(v=>v.kind==='result')&&filesFor(y[0],manifest).some(v=>v.kind==='result')){
   chosen.set(identity(x[0]),x[0]);chosen.set(identity(y[0]),y[0]);syncSelection();compareButton.click();
  }else compareHost.replaceChildren(node('p','Запрошенная пара отсутствует, неоднозначна или не имеет проверяемых JSON.',{class:'warning',role:'status'}));
 }
 if(selectedSource!==null||selectedRecord!==null){
  const exact=all.filter(r=>r.key===selectedSource&&r.id===selectedRecord);
  if(exact.length===1)await openDetail(exact[0]);
  else{detail.hidden=false;detailBody.replaceChildren(node('p','Запрошенная запись отсутствует или неоднозначна. Выберите расчёт из каталога.',{class:'warning',role:'status'}));}
 }
}
if(doc.readyState==='loading')doc.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
return api;
});
