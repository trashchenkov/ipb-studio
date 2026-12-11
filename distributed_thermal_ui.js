/* Archive of verified user-defined distributed thermal fields. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else api.mount(document);})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const ok=(v,m)=>{if(!v)throw Error(m);},finite=x=>typeof x==='number'&&Number.isFinite(x),near=(a,b,t=1e-8)=>finite(a)&&finite(b)&&Math.abs(a-b)<=t*Math.max(1,Math.abs(a),Math.abs(b)),sum=a=>a.reduce((x,y)=>x+y,0);
const P=['A','B','C'],K=['conductor_C','shell_C'],flat=t=>P.flatMap(p=>K.map(k=>t[p][k]));
const delta=(a,b)=>Math.max(...flat(a).map((v,i)=>Math.abs(v-flat(b)[i])));
const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):x;
const same=(a,b)=>JSON.stringify(canonical(a))===JSON.stringify(canonical(b));
const fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
const mode=e=>e==='bonded'?'соединённые оболочки':'изолированные оболочки';
const shape=e=>e==='four_angles'?'4 уголка':'круглый проводник';
const integrityFields=['files_sha256','source_sha256'];
function validateIntegrity(e,provenance=null){
 if(e.source_provenance_version!==2&&provenance?.source_provenance_version!==2&&!integrityFields.some(k=>Object.hasOwn(e,k)))return;
 for(const [key,names] of Object.entries({files_sha256:['result.json','REPORT.md','temperature.png','metal-detail.png'],source_sha256:['request.json','result.json','thermal-field.npz']})){
  const hashes=e[key];ok(hashes&&typeof hashes==='object'&&Object.keys(hashes).length===names.length&&names.every(n=>/^[a-f0-9]{64}$/.test(hashes[n])),'Неполный манифест целостности теплового архива');
 }
}
function validateIndex(s){
 ok(s?.schema==='ipb-distributed-thermal-index-v1'&&Array.isArray(s.entries),'Некорректный индекс');
 const seen=new Set();
 for(const e of s.entries){
  Archive.caseEntry(e);validateIntegrity(e);ok(!seen.has(e.id),'Повторяющийся адрес архива');
  ok(['circular','four_angles'].includes(e.shape)&&['bonded','isolated'].includes(e.mode)&&finite(e.current_rms_A)&&e.current_rms_A>0&&finite(e.frequency_hz)&&e.frequency_hz>0,'Неверные параметры записи');
  seen.add(e.id);
 }
 return s;
}
function finalStats(r){
 const h=r.history.at(-1),a=h.regions.filter(x=>x.region==='main'),b=h.regions.filter(x=>x.region==='shell');
 return {loss:h.total_loss_W_per_m,main:Math.max(...a.map(x=>x.max_C)),shell:Math.max(...b.map(x=>x.max_C)),
         span:Math.max(...h.regions.map(x=>x.span_K)),iterations:r.history.length,residual:h.temperature_residual_K};
}
function validatePublication(p,e){
 ok(p?.schema==='ipb-distributed-thermal-publication-v1','Неизвестный формат результата');
 const v=p.provenance,r=p.result;
 validateIntegrity(e,v);
 for(const k of Object.keys(e).filter(k=>!integrityFields.includes(k)))ok(same(v?.[k],e[k]),'Несовпадение происхождения');
 Archive.matches(e,v);
 ok(v.run_url===(v.source_provenance_version===2?Archive.sourceURL(e):'https://github.com/trashchenkov/ipb-studio/actions/runs/'+e.run_id)&&finite(v.final_field_replay_max_K)&&v.final_field_replay_max_K>=0&&v.final_field_replay_max_K<=1e-5,'Нет подтверждения повторного расчёта');
 ok(r?.schema==='ipb-distributed-thermal-result-v1'&&r.converged===true&&r.requested_job?.schema==='ipb-distributed-thermal-job-v1','Нет подтверждённого решения');
 const j=r.requested_job.electromagnetic_job,g=j.geometry,m=j.materials,t=r.settings,f=r.final_job;
 ok((g.conductor_shape||'circular')===e.shape&&j.electrical.mode===e.mode&&j.electrical.phase_current_rms_A===e.current_rms_A&&j.electrical.frequency_hz===e.frequency_hz,'Исходные данные не соответствуют индексу');
 ok(same(g,f.geometry)&&same(j.electrical,f.electrical),'Изменились неизменяемые параметры');
 const hist=r.history;ok(Array.isArray(hist)&&hist.length>=2&&hist.length<=t.max_iterations,'Неполная история');
 let used=m.phase_temperatures_C||Object.fromEntries(P.map(p=>[p,{conductor_C:m.conductor_C,shell_C:m.shell_C}])),prev=null;
 for(const [i,h] of hist.entries()){
  ok(h.iteration===i+1&&delta(used,h.input_temperatures_C)<1e-8&&h.regions?.length===6,'Неполная история температур');
  const rows=Object.fromEntries(h.regions.map(x=>[x.phase+'/'+x.region,x]));
  const next={};
  for(const p of P){next[p]={};for(const region of ['main','shell']){
   const a=rows[p+'/'+region];
   ok(a&&[a.min_C,a.mean_C,a.max_C,a.span_K,a.mapped_loss_W_per_m,a.FEMM_loss_W_per_m,a.loss_mapping_relative_error,a.J_formula_relative_error].every(finite)&&
      a.min_C>=t.ambient_C-1e-6&&a.min_C<=a.mean_C&&a.mean_C<=a.max_C&&a.max_C<=200&&near(a.span_K,a.max_C-a.min_C)&&
      a.mapped_loss_W_per_m>=0&&a.FEMM_loss_W_per_m>=0&&a.loss_mapping_relative_error>=0&&a.loss_mapping_relative_error<.001&&a.J_formula_relative_error>=0&&a.J_formula_relative_error<.001,
      'Недопустимые температуры/потери');
   next[p][region==='main'?'conductor_C':'shell_C']=a.mean_C;
  }}
  ok(delta(next,h.computed_temperatures_C)<1e-8&&near(h.temperature_residual_K,delta(used,next))&&near(h.total_loss_W_per_m,sum(h.regions.map(a=>a.mapped_loss_W_per_m))),'Не совпадают температуры и потери');
  const loss=prev===null?null:Math.max(...h.regions.map((a,k)=>Math.abs(prev[k].mapped_loss_W_per_m-a.mapped_loss_W_per_m)/Math.max(1,prev[k].mapped_loss_W_per_m)));
  ok(loss===null?h.loss_relative_change===null:near(loss,h.loss_relative_change),'Некорректная невязка потерь');
  ok(h.phase_heat_balance?.length===3&&h.phase_heat_balance.every(b=>[b.source_W_per_m,b.outer_convection_W_per_m,b.outer_radiation_W_per_m].every(finite)&&Math.abs(b.source_W_per_m-b.outer_convection_W_per_m-b.outer_radiation_W_per_m)/Math.max(1,b.source_W_per_m)<1e-6),'Не замкнут тепловой баланс');
  const done=h.temperature_residual_K<=t.temperature_tolerance_K&&loss!==null&&loss<=t.loss_relative_tolerance&&finite(h.gap_k_relative_residual)&&h.gap_k_relative_residual<=t.gap_relative_tolerance;
  if(i===hist.length-1)ok(done&&delta(used,f.materials.phase_temperatures_C)<1e-8,'Нет сходимости последней итерации');
  else{ok(!done,'История продолжается после сходимости');used=Object.fromEntries(P.map(p=>[p,Object.fromEntries(K.map(k=>[k,used[p][k]+t.relaxation*(next[p][k]-used[p][k])]))]));}
  prev=h.regions;
 }
 return p;
}
function comparison(a,b){
 const x=finalStats(a),y=finalStats(b);
 return [['Суммарные потери, Вт/м',x.loss,y.loss],['Макс. температура проводника, °C',x.main,y.main],['Макс. температура оболочки, °C',x.shell,y.shell],['Макс. перепад температуры металла, К',x.span,y.span],['Итерации',x.iterations,y.iterations],['Невязка температуры, К',x.residual,y.residual]];
}
function mount(doc){
 const $=id=>doc.getElementById(id),status=$('distArchiveStatus'),content=$('distArchiveContent'),cache=new Map();
 const el=(tag,text,parent)=>{const x=doc.createElement(tag);if(text!==null&&text!==undefined)x.textContent=text;if(parent)parent.append(x);return x;};
 function table(parent,heads,rows,id){const wrap=el('div',null,parent);wrap.className='tablewrap';const t=el('table',null,wrap);if(id)t.id=id;const tr=el('tr',null,el('thead',null,t));heads.forEach(h=>el('th',h,tr));const body=el('tbody',null,t);for(const row of rows){const line=el('tr',null,body);row.forEach(v=>el('td',String(v),line));}return t;}
 const root='./studies/distributed-thermal/';
 function label(e){return Archive.label(e)+' / '+e.case+' · '+shape(e.shape)+' · '+fmt(e.current_rms_A/1000,3)+' кА';}
 async function load(e){if(!cache.has(e.id)){const p=fetch(root+e.path,{cache:'no-cache'}).then(async r=>{
  if(!r.ok)throw Error('HTTP '+r.status);
  if(!e.files_sha256)return r.json();
  ok(globalThis.crypto?.subtle,'Проверка целостности недоступна');const bytes=await r.arrayBuffer();
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(v=>v.toString(16).padStart(2,'0')).join('');
  ok(hash===e.files_sha256['result.json'],'Хэш теплового результата не совпадает');return JSON.parse(new TextDecoder().decode(bytes));
 }).then(r=>validatePublication(r,e)).catch(err=>{cache.delete(e.id);throw err;});cache.set(e.id,p);}return cache.get(e.id);}
 function link(parent,url,text){const a=el('a',text,parent);a.href=url;return a;}
 function render(target,p,side){target.replaceChildren();const v=p.provenance,r=p.result,j=r.requested_job.electromagnetic_job,g=j.geometry,t=r.settings,h=r.history.at(-1),s=finalStats(r);
  el('p',shape(v.shape)+' · '+mode(v.mode)+' · '+fmt(v.current_rms_A/1000,4)+' кА RMS · '+fmt(v.frequency_hz,2)+' Гц',target);
  el('p','Воздух '+fmt(t.ambient_C,2)+' °C; наружная теплоотдача '+fmt(t.h_out_W_m2K,2)+' Вт/(м²·К); модель зазора '+(t.gap_model==='effective_k'?'заданный k = '+fmt(t.gap_k_W_mK)+' Вт/(м·К)':'корреляция Агравала')+'.',target);
  table(target,['Показатель','Значение'],[['Потери, Вт/м',fmt(s.loss)],['Пик проводника, °C',fmt(s.main)],['Пик оболочки, °C',fmt(s.shell)],['Итерации',s.iterations],['Повторное решение поля, макс. ΔT, К',fmt(v.final_field_replay_max_K,9)]],'distMetrics'+side);
  el('h3','Температурная карта',target);const sel=el('select',null,target);sel.id='distMap'+side;for(const [value,label] of [['temperature','Абсолютные температуры'],['metal-detail','Локальные перепады в металле']]){const opt=el('option',label,sel);opt.value=value;}
  const img=el('img',null,target);img.id='distImage'+side;img.alt='Температурное поле варианта '+side;
  function map(){img.src=root+v.id+'/'+sel.value+'.png';}sel.onchange=map;map();
  el('p','Шкала карты индивидуальна для этого расчёта; шкалы фаз внутри карты согласованы.',target).className='note';
  table(target,['Фаза','Область','Средняя, °C','Макс., °C','ΔT, К','Потери, Вт/м'],h.regions.map(a=>[a.phase,a.region==='main'?'проводник':'оболочка',fmt(a.mean_C),fmt(a.max_C),fmt(a.span_K),fmt(a.mapped_loss_W_per_m)]),'distRegions'+side);
  el('h3','История согласования',target);
  table(target,['Итерация','Потери, Вт/м','Невязка T, К','ΔP, %'],r.history.map(a=>[a.iteration,fmt(a.total_loss_W_per_m),fmt(a.temperature_residual_K),a.loss_relative_change===null?'—':fmt(100*a.loss_relative_change,6)]),'distHistory'+side);
  const d=el('details',null,target);el('summary','Полные исходные данные и условия охлаждения',d);el('pre',JSON.stringify({electromagnetic_job:j,thermal:t},null,2),d);
  const links=el('div',null,target);links.className='links';const result=link(links,root+v.path,'JSON результата');result.download='ipb-thermal-'+v.id.replaceAll('/','-')+'-result.json';link(links,'./index.html?restore='+encodeURIComponent('thermal:'+v.id)+'#calculate','Восстановить исходное задание');link(links,root+v.id+'/REPORT.md','Отчёт (текст)');const pdf=link(links,'./reports/thermal/'+v.id+'.pdf','Скачать отчёт (PDF) ↓');pdf.download='ipb-'+v.run_id+'-'+v.case+'.pdf';link(links,v.run_url,'Исходные артефакты GitHub');
 }
 let generation=0;
 (async()=>{try{
  const res=await fetch(root+'index.json',{cache:'no-cache'});if(res.status===404){status.textContent='Проверенных пользовательских расчётов пока нет.';return;}
  if(!res.ok)throw Error('HTTP '+res.status);
  const ix=validateIndex(await res.json()),entries=ix.entries;
  if(!entries.length){status.textContent='Проверенных пользовательских расчётов пока нет.';return;}
  for(const side of ['A','B'])for(const e of entries){const opt=el('option',label(e),$('dist'+side));opt.value=e.id;}
  const wanted=new URLSearchParams(globalThis.location?.search||'').get('id');if(entries.some(e=>e.id===wanted))$('distA').value=wanted;
  const compare=new URLSearchParams(globalThis.location?.search||'').get('compare');
  if(compare!==null&&(!entries.some(e=>e.id===wanted)||!entries.some(e=>e.id===compare)||wanted===compare)){status.textContent='Запрошенная пара отсутствует или неоднозначна.';return;}
  $('distB').value=compare??entries.find(e=>e.id!==$('distA').value)?.id??entries[0].id;
  async function refresh(){const token=++generation;status.textContent='Загрузка выбранных полей…';
   // Keep selectors available but clear stale displayed results during fetch.
   $('distViewA').replaceChildren();$('distViewB').replaceChildren();$('distCompare').replaceChildren();$('distCompareNote').textContent='';
   try{
    const a=entries.find(e=>e.id===$('distA').value),b=entries.find(e=>e.id===$('distB').value);
    const [p,q]=await Promise.all([load(a),load(b)]);if(token!==generation)return;
    render($('distViewA'),p,'A');render($('distViewB'),q,'B');
    $('distCompare').replaceChildren();table($('distCompare'),['Показатель','А','Б','Б − А'],comparison(p.result,q.result).map(row=>[row[0],fmt(row[1],6),fmt(row[2],6),fmt(row[2]-row[1],6)]));
    $('distCompareNote').textContent=same(p.result.requested_job,q.result.requested_job)?'Исходные задания совпадают.':'Исходные задания различаются. Разность не является чистым эффектом одного параметра; проверьте исходные данные обоих вариантов.';
    status.textContent='В архиве '+entries.length+' проверенных расчётов. Показаны выбранные сохранённые результаты, не текущая конструкция.';content.hidden=false;
   }catch(err){if(token===generation){status.textContent='Результат не принят: '+err.message;content.hidden=false;$('distViewA').replaceChildren();$('distViewB').replaceChildren();$('distCompare').replaceChildren();}}
  }
  $('distA').onchange=$('distB').onchange=refresh;await refresh();
 }catch(e){status.textContent='Архив недоступен: '+e.message;}})();
}
return {validateIndex,validateIntegrity,validatePublication,finalStats,comparison,mount};
});
