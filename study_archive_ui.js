/* Exact source identity for new study archives, with read-only legacy paths. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBStudyArchive=api;})(globalThis,function(){
'use strict';
const ok=(value,message)=>{if(!value)throw Error(message);};
const positive=value=>Number.isSafeInteger(value)&&value>0;
const REPO='https://github.com/trashchenkov/ipb-studio/actions/runs/';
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
function source(record){
 runId(record);attempt(record);ok(/^[0-9a-f]{40}$/.test(record.source_commit_sha),'Некорректный исходный коммит');
 if(Object.hasOwn(record,'source_provenance_version')){
  ok(record.source_provenance_version===2&&attempt(record)!==null,'Неполное происхождение исходного запуска');
  ok(typeof record.created_at==='string'&&/T.*(?:Z|[+-]\d\d:\d\d)$/.test(record.created_at)&&Number.isFinite(Date.parse(record.created_at)),'Неизвестна дата исходного запуска');
  ok(record.run_url===sourceURL(record),'Ссылка не соответствует исходной попытке');
 }
 return record;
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
function assets(record){return record.assets_path||'run-'+record.run_id+'/';}
function report(record){return record.report_path||'run-'+record.run_id+'.md';}
function label(record){const n=attempt(record);return '#'+runId(record)+(n===null?'':' / попытка '+n);}
function upstream(data,workflow){
 const p=source(data.source_provenance);
 ok(p.source_provenance_version===2&&p.source_workflow===workflow&&p.repository==='trashchenkov/ipb-studio'&&data.source_run_id===runId(p)&&data.source_run_attempt===attempt(p)&&data.source_commit_sha===p.source_commit_sha,'Не совпадает исходная попытка зависимой серии');
 return p;
}
return {attempt,runId,sourceURL,source,summary,select,matches,caseEntry,assets,report,label,upstream,same};
});
