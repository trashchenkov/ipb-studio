/* Actual FEMM heat-conduction archive, no placeholder numerical fields. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBThermalField=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const CASES=['circular-bonded-h2','circular-bonded-h1','four_angles-bonded-h2','four_angles-bonded-h1','four_angles-isolated-h2'];
const SETTINGS={ambient_C:25,metal_k_W_mK:200,cavity_k_W_mK:.026,gap_h_reference_W_m2K:5,h_out_W_m2K:10,eps_conductor:.3,eps_shell_inner:.3,eps_shell_outer:.65,gap_reference_conductor_C:105,gap_reference_shell_C:95};
const finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(v,m)=>{if(!v)throw Error(m);},near=(a,b,t=1e-8)=>finite(a)&&finite(b)&&Math.abs(a-b)<=t*Math.max(1,Math.abs(a),Math.abs(b)),fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
function label(s){const j=s.job;return (j.geometry.conductor_shape==='four_angles'?'4 уголка':'Круг')+' · '+(j.electrical.mode==='bonded'?'соединены':'изолированы')+' · '+j.solver.mesh_mm+' мм';}
function record(s){
 const j=s?.job,shape=j?.geometry?.conductor_shape||'circular',h=j?.solver?.mesh_mm,mode=j?.electrical?.mode;
 ok(s?.schema==='ipb-thermal-field-v1'&&CASES.includes(s.case)&&s.case===shape+'-'+mode+'-h'+h&&j.solver.heat_field_export===true&&j.solver.heat_air_mesh_mm===(h===2?35:17.5)&&j.electrical.phase_current_rms_A===20000&&j.electrical.frequency_hz===50&&j.materials.conductor_C===105&&j.materials.shell_C===95&&!j.geometry.phase_centers_mm&&!j.thermal&&!j.fault_case,'Не совпадает постановка');
 ok(Object.keys(SETTINGS).every(k=>s.settings[k]===SETTINGS[k])&&finite(s.effective_gap_k_W_mK)&&s.effective_gap_k_W_mK>0,'Неверные тепловые параметры');
 ok(s.regions?.length===6&&s.regions.every((r,i)=>r.group===[1,11,2,12,3,13][i]&&r.phase==='ABC'[Math.floor(i/2)]&&r.region===(i%2?'shell':'main')),'Неполные области');
 for(const r of s.regions){
  ok(['min_C','mean_C','max_C','span_K','area_mm2','FEMM_loss_W_per_m','mapped_loss_W_per_m','J_formula_loss_W_per_m','loss_mapping_relative_error','J_formula_relative_error'].every(k=>finite(r[k]))&&r.min_C>=24.99999&&r.max_C>=r.mean_C&&r.mean_C>=r.min_C&&near(r.span_K,r.max_C-r.min_C)&&r.area_mm2>0&&r.FEMM_loss_W_per_m>0&&r.mapped_loss_W_per_m>=0,'Неверные температуры или потери');
  ok(near(r.loss_mapping_relative_error,Math.abs(r.mapped_loss_W_per_m-r.FEMM_loss_W_per_m)/r.FEMM_loss_W_per_m)&&r.loss_mapping_relative_error<.001&&near(r.J_formula_relative_error,Math.abs(r.mapped_loss_W_per_m-r.J_formula_loss_W_per_m)/Math.max(1,r.mapped_loss_W_per_m))&&r.J_formula_relative_error<.001,'Не подтверждён перенос источников');
 }
 ok(s.phase_heat_balance?.length===3&&s.phase_heat_balance.every((b,i)=>b.phase==='ABC'[i]&&finite(b.source_W_per_m)&&finite(b.outer_convection_W_per_m)&&finite(b.outer_radiation_W_per_m)&&b.outer_convection_W_per_m>=0&&b.outer_radiation_W_per_m>=0&&near(b.source_W_per_m,s.regions[2*i].mapped_loss_W_per_m+s.regions[2*i+1].mapped_loss_W_per_m)&&near(b.relative_residual,Math.abs(b.outer_convection_W_per_m+b.outer_radiation_W_per_m-b.source_W_per_m)/Math.max(1,b.source_W_per_m))&&b.relative_residual<1e-6),'Не замкнут тепловой баланс');
 ok(['nodes','triangles','outer_edges'].every(k=>Number.isSafeInteger(s.mesh[k])&&s.mesh[k]>0)&&Number.isSafeInteger(s.newton_iterations)&&s.newton_iterations>=1&&s.newton_iterations<=30&&finite(s.max_nodal_residual_W_per_m)&&s.max_nodal_residual_W_per_m>=0,'Неверная диагностика решателя');return s;
}
function validate(s){
 ok(s?.schema==='ipb-thermal-field-study-v1'&&s.cases?.length===CASES.length&&s.cases.every((r,i)=>r.case===CASES[i]),'Неполная серия');s.cases.forEach(record);
 ok(s.mesh_comparisons?.length===2,'Нет проверки сетки');
 for(const [i,c] of s.mesh_comparisons.entries()){
  const shape=['circular','four_angles'][i];ok(c.shape===shape&&c.coarse_mesh_mm===2&&c.fine_mesh_mm===1&&c.regions?.length===6,'Неверная пара сеток');
  const a=s.cases.find(v=>v.case===shape+'-bonded-h2'),b=s.cases.find(v=>v.case===shape+'-bonded-h1');
  ok(c.regions.every((r,k)=>r.phase===a.regions[k].phase&&r.region===a.regions[k].region&&near(r.mean_delta_K,Math.abs(a.regions[k].mean_C-b.regions[k].mean_C))&&near(r.max_delta_K,Math.abs(a.regions[k].max_C-b.regions[k].max_C))&&near(r.span_delta_K,Math.abs(a.regions[k].span_K-b.regions[k].span_K))),'Не совпадают результаты сравнения сеток');
 }return s;
}
function stats(r){const a=r.regions.filter(v=>v.region==='main'),b=r.regions.filter(v=>v.region==='shell');return [Math.max(...a.map(v=>v.max_C)),Math.max(...b.map(v=>v.max_C)),Math.max(...a.map(v=>v.span_K)),Math.max(...b.map(v=>v.span_K))];}
function table(doc,host,head,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of head){const th=doc.createElement('th');th.textContent=x;tr.append(th);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/thermal-field/',get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'нет опубликованного архива');return r.json();};
 const ix=Archive.select(await get(prefix+'index.json'),'thermal-field');ok(ix.schema==='ipb-thermal-field-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');
 const s=validate(await get(prefix+ix.path));ok(Archive.matches(ix,s.provenance),'Несовпадение происхождения');
 const folder=prefix+Archive.assets(ix);
 for(const r of s.cases){const o=doc.createElement('option');o.value=r.case;o.textContent=label(r);$('heatCase').append(o);}$('heatCase').value='four_angles-bonded-h1';
 function render(){
  const r=s.cases.find(v=>v.case===$('heatCase').value),kind=$('heatMap').value,v=stats(r);ok(['temperature','metal-detail'].includes(kind),'Неверное представление');
  $('heatCaseInfo').textContent=label(r)+' · '+r.mesh.nodes.toLocaleString('ru-RU')+' узлов, '+r.mesh.triangles.toLocaleString('ru-RU')+' элементов · k экв. зазора '+fmt(r.effective_gap_k_W_mK)+' Вт/(м·К)';
  const img=folder+r.case+'/'+kind+'.png';$('heatImage').src=img;$('heatMapLink').href=img;
  $('heatMapCaption').textContent=kind==='temperature'?'Температура на сетке, °C. Поле зазора условное.':'Отклонение от средней по площади температуры металлической области, К.';
  const m=$('heatMetrics');m.replaceChildren();['Максимум проводника, °C','Максимум оболочки, °C','Макс. перепад в проводнике, К','Макс. перепад в оболочке, К'].forEach((name,i)=>{const a=doc.createElement('div');a.className='metric';a.textContent=name;const b=doc.createElement('strong');b.textContent=fmt(v[i],5);b.dataset.value=v[i];a.append(b);m.append(a);});
  table(doc,$('heatRegions'),['Фаза','Область','Потери, Вт/м','Мин., °C','Средняя, °C','Макс., °C','Перепад, К'],r.regions.map(v=>[v.phase,v.region==='main'?'Проводник':'Оболочка',fmt(v.mapped_loss_W_per_m),fmt(v.min_C),fmt(v.mean_C),fmt(v.max_C),fmt(v.span_K,6)]));
  table(doc,$('heatBalance'),['Фаза','Источники, Вт/м','Конвекция, Вт/м','Излучение, Вт/м','Невязка, %'],r.phase_heat_balance.map(v=>[v.phase,fmt(v.source_W_per_m),fmt(v.outer_convection_W_per_m),fmt(v.outer_radiation_W_per_m),fmt(100*v.relative_residual,9)]));
  table(doc,$('heatChecks'),['Показатель','Значение'],[['Макс. ошибка переноса потерь, %',fmt(100*Math.max(...r.regions.map(v=>v.loss_mapping_relative_error)),9)],['Макс. ошибка формулы через J, %',fmt(100*Math.max(...r.regions.map(v=>v.J_formula_relative_error)),9)],['Макс. невязка теплового баланса, %',fmt(100*Math.max(...r.phase_heat_balance.map(v=>v.relative_residual)),9)],['Итерации Ньютона',r.newton_iterations],['Макс. узловая невязка, Вт/м',fmt(r.max_nodal_residual_W_per_m,10)]]);
  $('heatCaseReport').href=folder+r.case+'/REPORT.md';
 }
 $('heatCase').onchange=render;$('heatMap').onchange=render;
 table(doc,$('heatComparison'),['Постановка','Макс. T пров., °C','Макс. T обол., °C','Перепад пров., К','Перепад обол., К'],s.cases.map(r=>[label(r),...stats(r).map(v=>fmt(v,6))]));
 table(doc,$('heatMesh'),['Форма','Изменение средней, К','Изменение максимума, К','Изменение перепада, К'],s.mesh_comparisons.map(c=>[c.shape==='circular'?'Круг':'4 уголка',...['mean_delta_K','max_delta_K','span_delta_K'].map(k=>fmt(Math.max(...c.regions.map(r=>r[k])),6))]));
 $('heatRun').href=Archive.sourceURL(ix);$('heatReport').href=prefix+Archive.report(ix);
 $('heatStatus').textContent='Пять проверенных постановок: источники FEMM, температурное поле и тепловой баланс. Серия №'+ix.run_id+'.';$('heatContent').hidden=false;render();return s;
}
return {CASES,record,validate,stats,mount};
});
