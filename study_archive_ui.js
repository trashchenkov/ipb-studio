/* Exact source identity for new study archives, with read-only legacy paths. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBStudyArchive=api;})(globalThis,function(){
'use strict';
const ok=(value,message)=>{if(!value)throw Error(message);};
const positive=value=>Number.isSafeInteger(value)&&value>0;
const PROJECT='trashchenkov/ipb-studio',REPO='https://github.com/'+PROJECT+'/actions/runs/';
const canonical=value=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
const same=(a,b)=>JSON.stringify(canonical(a))===JSON.stringify(canonical(b));
function attempt(record){
 const values=['run_attempt','workflow_run_attempt'].filter(k=>Object.hasOwn(record,k)).map(k=>record[k]);
 ok(values.every(positive)&&values.every(v=>v===values[0]),'Некорректная попытка исходного запуска');
 return values.length?values[0]:null;
}
function runId(record){
 const ids=['run_id','workflow_run_id'].filter(k=>Object.hasOwn(record,k)).map(k=>record[k]);
 ok(ids.length&&ids.every(positive)&&ids.every(v=>v===ids[0]),'Некорректный исходный запуск');return ids[0];
}
function sourceURL(record){const n=attempt(record);return REPO+runId(record)+(n===null?'':'/attempts/'+n);}
function sourceTime(value){
 // Date.parse alone rolls an invalid February date into the following month.
 const match=typeof value==='string'&&/^(\d{4}-\d\d-\d\d)T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(value);
 ok(match&&!match[1].startsWith('0000-')&&Number.isFinite(Date.parse(value))&&new Date(match[1]+'T00:00:00Z').toISOString().slice(0,10)===match[1],'Неизвестна дата исходного запуска');
}
function source(record,urlField='run_url'){
 runId(record);attempt(record);ok(typeof record.source_commit_sha==='string'&&/^[0-9a-f]{40}$/.test(record.source_commit_sha),'Некорректный исходный коммит');
 if(Object.hasOwn(record,'source_provenance_version')){
  ok(record.source_provenance_version===2&&attempt(record)!==null,'Неполное происхождение исходного запуска');
  sourceTime(record.created_at);
  ok(!Object.hasOwn(record,'repository')||record.repository===PROJECT,'Не совпадает репозиторий исходного запуска');
  const url=sourceURL(record);
  ok(record[urlField]===url&&['source_run_url','run_url'].every(k=>!Object.hasOwn(record,k)||record[k]===url),'Ссылка не соответствует исходной попытке');
 }
 return record;
}
function networkSource(record){
 // Older network catalogues already used attempt paths, but had no version or source URL.
 if(!Object.hasOwn(record,'source_provenance_version')){
  ok(!['source_run_url','run_url','repository'].some(k=>Object.hasOwn(record,k)),'Не указана версия происхождения сети');
  if(Object.hasOwn(record,'created_at'))sourceTime(record.created_at);
 }else{
  const network=record.kind==='shell'||record.kind==='return';
  ok(!network&&!Object.hasOwn(record,'repository')||record.repository===PROJECT,'Не совпадает репозиторий исходного запуска');
  if(network){
   ok(Object.hasOwn(record,'run_attempt')&&Object.hasOwn(record,'workflow_run_attempt'),'Не указана попытка расчёта сети');
   ok(record.id==='run-'+record.run_id+'/attempt-'+attempt(record)+'/'+record.case,'Неверный адрес попытки расчёта сети');
  }
 }
 return source(record,'source_run_url');
}
function summary(record){
 source(record);const n=attempt(record),legacy='run-'+record.run_id,base=legacy+'/attempt-'+n;
 const modern=n!==null&&record.path===base+'/result.json';
 ok(record.path===legacy+'.json'||modern,'Некорректный адрес серии');
 if(modern)ok(record.id===base&&record.report_path===base+'/REPORT.md'&&record.assets_path===base+'/'&&record.source_provenance_version===2,'Несовпадение адресов попытки');
 return record;
}
function select(index,study,search=globalThis.location?.search||''){
 const params=new URLSearchParams(search);
 if(params.get('study')!==study)return index;
 const id=params.get('source');ok(id,'Не указана исходная попытка серии');
 const candidates=(index.runs||[index]).filter(r=>(r.id||'run-'+r.run_id)===id);
 ok(candidates.length===1,'Запрошенная попытка отсутствует или неоднозначна в архиве');
 return {...candidates[0],schema:index.schema};
}
function matches(record,provenance){
 source(provenance);ok(runId(provenance)===runId(record)&&provenance.source_commit_sha===record.source_commit_sha,'Несовпадение происхождения серии');
 if(attempt(record)!==null)ok(attempt(provenance)===attempt(record),'Несовпадение попытки серии');
 if(record.source_provenance_version===2)ok(provenance.source_provenance_version===2&&provenance.created_at===record.created_at&&provenance.run_url===record.run_url,'Неполное происхождение попытки');
 return provenance;
}
function caseEntry(record){
 source(record);ok(/^[a-z0-9-]{1,80}$/.test(record.case),'Некорректное имя расчёта');
 const legacy='run-'+record.run_id+'/'+record.case,n=attempt(record),modern='run-'+record.run_id+'/attempt-'+n+'/'+record.case;
 ok((record.id===legacy||n!==null&&record.id===modern)&&record.path===record.id+'/result.json','Некорректный адрес архива');
 if(record.id===modern)ok(record.source_provenance_version===2,'Не указано происхождение попытки');
 return record;
}
function thermalIntegrity(e,provenance=null){
 const fields=['files_sha256','source_sha256'];
 if(e.source_provenance_version!==2&&provenance?.source_provenance_version!==2&&!fields.some(k=>Object.hasOwn(e,k)))return;
 for(const [key,names] of Object.entries({files_sha256:['result.json','REPORT.md','temperature.png','metal-detail.png'],source_sha256:['request.json','result.json','thermal-field.npz']})){
  const hashes=e[key];
  ok(hashes&&typeof hashes==='object'&&!Array.isArray(hashes)&&Object.keys(hashes).length===names.length&&names.every(n=>typeof hashes[n]==='string'&&/^[a-f0-9]{64}$/.test(hashes[n])),'Неполный манифест целостности теплового архива');
 }
}
function thermalMatches(e,v){
 caseEntry(e);thermalIntegrity(e,v);
 for(const k of Object.keys(e).filter(k=>!['files_sha256','source_sha256'].includes(k)))
  ok(same(v?.[k],e[k]),'Несовпадение происхождения теплового поля');
 matches(e,v);
 ok(v.run_url===(v.source_provenance_version===2?sourceURL(e):REPO+e.run_id)&&typeof v.final_field_replay_max_K==='number'&&Number.isFinite(v.final_field_replay_max_K)&&v.final_field_replay_max_K>=0&&v.final_field_replay_max_K<=1e-5,'Нет подтверждения повторного расчёта');
 return v;
}
function femmIndex(e){
 if(Object.hasOwn(e,'source_provenance_version')||Object.hasOwn(e,'source_commit_sha')){
  ok(e.source_provenance_version===2&&typeof e.source_commit_sha==='string'&&/^[a-f0-9]{40}$/.test(e.source_commit_sha)&&attempt(e)!==null,'Неполный исходный коммит FEMM в индексе');
 }
 return e;
}
function femmMatches(e,obj){
 femmIndex(e);
 const p=obj?.provenance,j=obj?.job;
 ok(p?.status==='validated'&&runId(p)===runId(e),'Номер исходного запуска не совпадает');
 if(attempt(e)!==null)ok(attempt(p)===attempt(e),'Попытка исходного запуска не совпадает');
 if(Object.hasOwn(p,'source_provenance_version')||Object.hasOwn(e,'source_provenance_version')){
  source(p,'source_run_url');
  ok(e.source_provenance_version===2&&p.source_provenance_version===2&&p.repository===PROJECT&&attempt(e)!==null,'Неполное происхождение FEMM');
  ok(p.source_commit_sha===e.source_commit_sha,'Исходный коммит FEMM не совпадает с индексом');
 }
 ok(j?.electrical?.mode===e.mode&&obj.result?.mode===e.mode&&
    typeof e.mesh_mm==='number'&&Number.isFinite(e.mesh_mm)&&e.mesh_mm>0&&j?.solver?.mesh_mm===e.mesh_mm,'Параметры FEMM не соответствуют индексу');
 return p;
}
function assets(record){return record.assets_path||'run-'+record.run_id+'/';}
function report(record){return record.report_path||'run-'+record.run_id+'.md';}
function label(record){const n=attempt(record);return '#'+runId(record)+(n===null?'':' / попытка '+n);}
function upstream(data,workflow){
 const p=source(data.source_provenance);
 ok(p.source_provenance_version===2&&p.source_workflow===workflow&&p.repository==='trashchenkov/ipb-studio'&&data.source_run_id===runId(p)&&data.source_run_attempt===attempt(p)&&data.source_commit_sha===p.source_commit_sha,'Не совпадает исходная попытка зависимой серии');
 return p;
}
return {attempt,runId,sourceURL,sourceTime,source,networkSource,summary,select,matches,caseEntry,thermalIntegrity,thermalMatches,femmIndex,femmMatches,assets,report,label,upstream,same};
});
