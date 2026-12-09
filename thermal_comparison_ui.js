/* Verified archive comparison, with no computed placeholders. */
(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./coupled_thermal_field_ui.js'):root.IPBCoupledThermal);if(typeof module==='object'&&module.exports)module.exports=api;root.IPBThermalComparison=api;})(globalThis,function(ct){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const TRI_RUN=47356617230,COOL_RUN=47356981307,ROW_RUN=47354845145,EXT_RUN=47359931082;
const TRI_SHA='6b0e638a4e42dd4b26d5ea06b7108d17214ab1eb',COOL_SHA='ad86a9136f56fe6852c284e312fc726d601e7d45',ROW_SHA='e9b3a3d0539b9bad216cee276b1a0b8e080d144d',EXT_SHA='722a4fa18ad02fe8b1dfd45a3ec1d966180588be';
const BASES=['circular-bonded-surface','four_angles-bonded-surface','four_angles-isolated-surface'];
const TRI=['circular-triangle-bonded','circular-triangle-isolated','four_angles-triangle-bonded','four_angles-triangle-isolated'];
const VARIANTS={reference:'Эталон',outside_h5:'Наружная теплоотдача 5',outside_h20:'Наружная теплоотдача 20',outer_eps03:'ε наружная 0,3',outer_eps09:'ε наружная 0,9',conductor_eps01:'ε проводника 0,1',inner_shell_eps01:'ε внутренней оболочки 0,1',gap_half:'Конвекция зазора ×0,5',gap_double:'Конвекция зазора ×2',ambient40:'Окружающая среда 40 °C'};
const finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(v,m)=>{if(!v)throw Error(m);},near=(a,b,t=1e-8)=>finite(a)&&finite(b)&&Math.abs(a-b)<=t*Math.max(1,Math.abs(a),Math.abs(b)),fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—',sum=v=>v.reduce((a,b)=>a+b,0),max=(r,k)=>Math.max(...r.regions.filter(v=>v.region===k).map(v=>v.max_C));
const label=(shape,mode)=>(shape==='circular'?'Круг':'4 уголка')+' · '+(mode==='bonded'?'соединены':'изолированы');
const extLabel=r=>(r.layout==='row'?'Ряд':'Треугольник')+' · '+label(r.shape,r.mode);
function regions(r){ok(r.regions?.length===6&&r.regions.every((v,i)=>v.phase==='ABC'[Math.floor(i/2)]&&v.region===(i%2?'shell':'main')&&[v.min_C,v.mean_C,v.max_C,v.span_K].every(finite)&&v.min_C<=v.mean_C&&v.mean_C<=v.max_C&&near(v.span_K,v.max_C-v.min_C)),'Неверное температурное поле');}
function validate(s,row){
 ok(s?.schema==='ipb-thermal-comparison-v1','Несовпадение исходных прогонов');
 for(const [p,run,sha] of [[s.provenance?.layout,TRI_RUN,TRI_SHA],[s.provenance?.cooling,COOL_RUN,COOL_SHA]]){Archive.source(p);if(p.source_provenance_version!==2)ok(p.run_id===run&&p.source_commit_sha===sha,'Несовпадение исторического источника');}
 row=s.row_source||row;ct.validate(row,s.row_source?BASES:undefined);if(s.row_source)Archive.source(row.provenance);else ok(row.provenance?.workflow_run_id===ROW_RUN&&row.provenance?.source_commit_sha===ROW_SHA,'Неверный архив ряда');
 ok(s.layout?.schema==='ipb-thermal-layout-study-v1'&&s.layout.cases?.length===4&&s.layout.cases.every((r,i)=>r.case===TRI[i]),'Нет четырёх треугольных расчётов');
 for(const r of s.layout.cases){const j=r.final_job,centers=j.geometry.phase_centers_mm,pitch=j.geometry.phase_pitch_mm;ok(r.converged===true&&r.layout==='triangle'&&r.history?.length>=2&&r.history.length<=12&&centers?.length===3&&j.electrical.phase_current_rms_A===20000&&j.electrical.frequency_hz===50&&j.solver.mesh_mm===2,'Неверная компоновка');
 for(const [a,b] of [[0,1],[1,2],[2,0]])ok(near(Math.hypot(...centers[a].map((v,k)=>v-centers[b][k])),pitch),'Неверное расстояние фаз');
 for(const h of r.history){regions(h);ok(h.phase_heat_balance?.length===3&&h.phase_heat_balance.every(v=>v.relative_residual>=0&&v.relative_residual<1e-6)&&h.regions.every(v=>v.loss_mapping_relative_error>=0&&v.loss_mapping_relative_error<.001),'Нет баланса');ct.validRadiation(h.radiation,r.shape);}
 const last=r.history.at(-1);ok(last.temperature_residual_K<=.05&&last.loss_relative_change<=.001&&last.gap_k_relative_residual<=.002,'Нет сходимости');}
 ok(s.cooling?.schema==='ipb-cooling-sensitivity-study-v1'&&s.cooling.cases?.length===3&&s.cooling.cases.every((r,i)=>r.base_case===BASES[i]),'Нет трёх исходных вариантов охлаждения');
 for(const r of s.cooling.cases){if(r.source_provenance){const p=Archive.upstream(r,'IPB coupled distributed thermal field');Archive.matches(p,row.provenance);const original=row.cases.find(c=>c.case===r.base_case);ok(Archive.same(r.source_result,original)&&Archive.same(r.source_job,original.final_job)&&Archive.same(r.source_temperatures_C,original.history.at(-1).computed_temperatures_C),'Подменено исходное поле охлаждения');}
 else ok(r.source_run_id===ROW_RUN&&r.source_commit_sha===ROW_SHA,'Неверный исторический источник охлаждения');
 ok(r.cases?.length===Object.keys(VARIANTS).length&&r.cases.every((a,i)=>a.case===Object.keys(VARIANTS)[i]),'Неверная серия охлаждения');
 const b=r.cases[0];for(const a of r.cases){regions(a);ok(a.converged===true&&a.history.length>=1&&a.history.length<=20&&near(a.total_loss_W_per_m,b.total_loss_W_per_m)&&a.regions.every((v,i)=>near(v.loss_W_per_m,b.regions[i].loss_W_per_m)),'Изменились электрические потери');
 ok(a.phase_heat_balance?.length===3&&a.phase_heat_balance.every((v,i)=>v.phase==='ABC'[i]&&near(v.source_W_per_m,a.regions[2*i].loss_W_per_m+a.regions[2*i+1].loss_W_per_m)&&Math.abs(v.outer_convection_W_per_m+v.outer_radiation_W_per_m-v.source_W_per_m)/Math.max(1,v.source_W_per_m)<1e-6),'Нарушен баланс охлаждения');
 for(const k of ['main','shell'])ok(near(a.delta_max_C[k],max(a,k)-max(b,k)),'Неверное изменение температуры');
 }}return s;
}
function validateExterior(s){
 ok(s?.schema==='ipb-exterior-radiation-study-v1'&&s.cases?.length===6,'Неверная серия взаимного излучения');Archive.source(s.provenance);if(s.provenance.source_provenance_version!==2)ok(s.provenance.run_id===EXT_RUN&&s.provenance.source_commit_sha===EXT_SHA,'Несовпадение исторического источника');
 const expected=['row','triangle'].flatMap(l=>[['circular','bonded'],['four_angles','bonded'],['four_angles','isolated']].map(([g,m])=>l+'-'+g+'-'+m));
 for(const [i,r] of s.cases.entries()){ok(r.case===expected[i]&&r.sectors_per_phase===12,'Неверный источник');
 if(r.source_provenance){Archive.upstream(r,r.layout==='row'?'IPB coupled distributed thermal field':'IPB triangular coupled temperature field');ok(r.source_result?.converged===true&&Archive.same(r.source_result.final_job,r.source_job),'Подменено исходное поле взаимного излучения');}
 else ok(r.source_run_id===(r.layout==='row'?ROW_RUN:TRI_RUN)&&r.source_commit_sha===(r.layout==='row'?ROW_SHA:TRI_SHA),'Неверный исторический источник');
 for(const k of ['independent','mutual']){const a=r[k];regions(a);ok(a.balances?.length===3&&a.balances.every(v=>v.relative_residual<1e-6&&Math.abs(v.convection_W_per_m+v.ambient_radiation_W_per_m+v.mutual_radiation_W_per_m-v.source_W_per_m)/Math.max(1,v.source_W_per_m)<1e-6)&&Math.abs(sum(a.balances.map(v=>v.mutual_radiation_W_per_m)))<1e-6,'Нет теплового баланса');ok(a.phase_view_factors?.length===3&&a.phase_view_factors.every(v=>v.length===4&&v.every(x=>finite(x)&&x>=0)&&near(sum(v),1)),'Нет замыкания F');}
 ok(near(r.independent.total_loss_W_per_m,r.mutual.total_loss_W_per_m)&&r.mutual.regions.every((v,i)=>near(v.loss_W_per_m,r.independent.regions[i].loss_W_per_m)),'Потери изменились');
 for(const k of ['main','shell'])ok(near(r.delta_max_K[k],max(r.mutual,k)-max(r.independent,k)),'Неверная разница');
 }return s;
}
function table(doc,host,head,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');head.forEach(v=>{const th=doc.createElement('th');th.textContent=v;tr.append(th)});h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const v of row){const td=doc.createElement('td');td.textContent=v;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function options(doc,sel,values){for(const [v,l] of values){const o=doc.createElement('option');o.value=v;o.textContent=l;sel.append(o);}}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/thermal-comparison/',get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'нет опубликованного архива');return r.json();};
 const ix=await get(prefix+'index.json');ok(ix.schema==='ipb-thermal-comparison-index-v1','Неверный каталог');
 if(ix.sources){for(const p of Object.values(ix.sources))Archive.source(p);const a=ix.sources.layout,b=ix.sources.cooling,e=ix.sources.exterior;let id='run-'+a.run_id+'/attempt-'+Archive.attempt(a)+'/cooling-'+b.run_id+'-attempt-'+Archive.attempt(b);if(e)id+='/exterior-'+e.run_id+'-attempt-'+Archive.attempt(e);ok(ix.id===id&&ix.path===id+'/comparison.json'&&ix.assets_path===id+'/'&&(!e||ix.exterior_path===id+'/exterior.json'),'Неверные адреса попыток');}
 else ok(ix.path==='comparison.json','Неверный исторический каталог');
 const assets=prefix+(ix.assets_path||'');
 const data=await get(prefix+ix.path),row=data.row_source||await get('./studies/coupled-thermal-field/run-'+ROW_RUN+'.json'),s=validate(data,row);
 if(ix.sources){Archive.matches(ix.sources.layout,s.provenance.layout);Archive.matches(ix.sources.cooling,s.provenance.cooling);}
 for(const [name,p] of [['triangle',s.provenance.layout],['cooling',s.provenance.cooling]]){$(name+'Run').href=Archive.sourceURL(p);$(name+'Report').href=assets+name+'.md';}
 table(doc,$('layoutTable'),['Конструкция','Ряд: T пров., °C','Треугольник: T пров., °C','Ряд: T обол., °C','Треугольник: T обол., °C','Ряд / треугольник, Вт/м'],s.layout.cases.map(r=>{const a=row.cases.find(v=>v.shape===r.shape&&v.mode===r.mode&&v.cooling==='surface'),x=a?.history.at(-1),y=r.history.at(-1);return [label(r.shape,r.mode),fmt(x?max(x,'main'):null),fmt(max(y,'main')),fmt(x?max(x,'shell'):null),fmt(max(y,'shell')),fmt(x?.total_loss_W_per_m)+' / '+fmt(y.total_loss_W_per_m)];}));
 options(doc,$('layoutCase'),s.layout.cases.map(r=>[r.case,label(r.shape,r.mode)]));$('layoutCase').value='four_angles-triangle-isolated';
 function layout(){const r=s.layout.cases.find(v=>v.case===$('layoutCase').value),kind=$('layoutMap').value,url=assets+'triangle/'+r.case+'/'+kind+'.png';$('layoutImage').src=url;$('layoutImageLink').href=url;table(doc,$('layoutRegions'),['Фаза','Область','Средняя, °C','Макс., °C','Перепад, К','Потери, Вт/м'],r.history.at(-1).regions.map(v=>[v.phase,v.region==='main'?'Проводник':'Оболочка',fmt(v.mean_C),fmt(v.max_C),fmt(v.span_K),fmt(v.mapped_loss_W_per_m)]));}
 options(doc,$('coolCase'),s.cooling.cases.map(r=>[r.base_case,label(r.source_job.geometry.conductor_shape||'circular',r.source_job.electrical.mode)]));$('coolCase').value='four_angles-bonded-surface';options(doc,$('coolVariant'),Object.entries(VARIANTS));
 function cooling(){const r=s.cooling.cases.find(v=>v.base_case===$('coolCase').value),k=$('coolRegion').value,host=$('coolBars');host.replaceChildren();const lim=Math.max(1,...r.cases.map(a=>Math.abs(a.delta_max_C[k])));
 for(const a of r.cases){const d=a.delta_max_C[k],row=doc.createElement('div');row.className='barrow';const l=doc.createElement('span');l.textContent=VARIANTS[a.case];const track=doc.createElement('div');track.className='track';const bar=doc.createElement('div');bar.className='bar';bar.style.width=50*Math.abs(d)/lim+'%';bar.style.left=d<0?50-50*Math.abs(d)/lim+'%':'50%';bar.style.background=d<0?'#77bfca':'#d5a45d';bar.dataset.value=d;track.append(bar);const val=doc.createElement('span');val.textContent=(d>0?'+':'')+fmt(d,3)+' К';row.append(l,track,val);host.append(row);}
 table(doc,$('coolTable'),['Вариант','Макс. T пров., °C','Δ, К','Макс. T обол., °C','Δ, К','Итераций'],r.cases.map(a=>[VARIANTS[a.case],fmt(max(a,'main')),fmt(a.delta_max_C.main),fmt(max(a,'shell')),fmt(a.delta_max_C.shell),a.history.length]));
 const a=r.cases.find(a=>a.case===$('coolVariant').value);table(doc,$('coolBalance'),['Фаза','Источники, Вт/м','Конвекция, Вт/м','Излучение, Вт/м','Невязка, %'],a.phase_heat_balance.map(v=>[v.phase,fmt(v.source_W_per_m),fmt(v.outer_convection_W_per_m),fmt(v.outer_radiation_W_per_m),fmt(100*v.relative_residual,9)]));}
 for(const id of ['layoutCase','layoutMap'])$(id).onchange=layout;for(const id of ['coolCase','coolRegion','coolVariant'])$(id).onchange=cooling;
 $('compareStatus').textContent='Четыре связанных расчёта треугольной компоновки и 30 тепловых постановок чувствительности.';$('compareContent').hidden=false;layout();cooling();
 try{ok(!ix.sources||ix.sources.exterior,'Нет опубликованного исходного запуска');const e=validateExterior(await get(prefix+(ix.exterior_path||'exterior.json')));if(ix.sources)Archive.matches(ix.sources.exterior,e.provenance);$('exteriorRun').href=Archive.sourceURL(e.provenance);$('exteriorReport').href=assets+'exterior.md';options(doc,$('exteriorCase'),e.cases.map(r=>[r.case,extLabel(r)]));
 table(doc,$('exteriorTable'),['Постановка','Tмакс пров. без обмена','Tмакс пров. с обменом','Δ, К','Tмакс обол. без обмена','Tмакс обол. с обменом','Δ, К'],e.cases.map(r=>[extLabel(r),fmt(max(r.independent,'main')),fmt(max(r.mutual,'main')),fmt(r.delta_max_K.main),fmt(max(r.independent,'shell')),fmt(max(r.mutual,'shell')),fmt(r.delta_max_K.shell)]));
 function exterior(){const r=e.cases.find(v=>v.case===$('exteriorCase').value);table(doc,$('exteriorFactors'),['Из / в','A','B','C','Окружение'],r.mutual.phase_view_factors.map((v,i)=>['ABC'[i],...v.map(x=>fmt(x,6))]));table(doc,$('exteriorBalance'),['Фаза','Потери, Вт/м','Конвекция','В окружение','Взаимный поток','Невязка, %'],r.mutual.balances.map(v=>[v.phase,fmt(v.source_W_per_m),fmt(v.convection_W_per_m),fmt(v.ambient_radiation_W_per_m),fmt(v.mutual_radiation_W_per_m),fmt(100*v.relative_residual,9)]));}
 $('exteriorCase').onchange=exterior;$('exteriorStatus').textContent='Шесть постановок с двумя вариантами наружного излучения каждая.';$('exteriorContent').hidden=false;exterior();s.exterior=e;
 }catch(e){$('exteriorStatus').textContent='Архив взаимного излучения пока недоступен: '+e.message;}
 return s;
}
return {validate,validateExterior,mount,VARIANTS};
});
