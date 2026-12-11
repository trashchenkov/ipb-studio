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
    href:'./index.html?run='+run+'#results',sourceURL:archive.sourceURL(r)};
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
const api={sources,normalize,row};
if(!root.document)return api;
const doc=root.document,$=id=>doc.getElementById(id);
function node(tag,content,attrs={}){
 const e=doc.createElement(tag);if(content!==null)e.textContent=content;
 for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);return e;
}
function link(label,href){return node('a',label,{href});}
async function boot(){
 const host=$('catalogRows');if(!host)return;
 const select=$('catalogType'),search=$('catalogSearch'),status=$('catalogStatus'),errors=$('catalogIssues');
 const desired=new URLSearchParams(root.location.search).get('type');
 if(sources.some(s=>s.key===desired))select.value=desired;
 let all=[];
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
   tr.append(cell,ident,actions);host.append(tr);
  }
  status.textContent='Показано '+matches.length+' из '+all.length+' записей доступных индексов.';
 }
 select.addEventListener('change',render);search.addEventListener('input',render);
 status.textContent='Загружаются четыре каталога…';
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
 all.sort((a,b)=>b.run-a.run||(b.attempt||0)-(a.attempt||0)||a.id.localeCompare(b.id));
 if(warnings.length){errors.hidden=false;errors.textContent=warnings.join(' · ');}
 render();
}
if(doc.readyState==='loading')doc.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
return api;
});
