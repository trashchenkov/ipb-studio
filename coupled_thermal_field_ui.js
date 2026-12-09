/* Read-only converged coupled-thermal archive. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBCoupledThermal=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const CASES=['circular-bonded-fixed','circular-bonded-surface','four_angles-bonded-fixed','four_angles-bonded-surface','four_angles-isolated-fixed','four_angles-isolated-surface'],BASE=47347137143,SHA='44ab4ad51d05f2bce8959c1fe27569a0260ce8a5';
const finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(v,m)=>{if(!v)throw Error(m);},near=(a,b,t=1e-8)=>finite(a)&&finite(b)&&Math.abs(a-b)<=t*Math.max(1,Math.abs(a),Math.abs(b)),sum=v=>v.reduce((a,b)=>a+b,0),fmt=(x,d=5)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
const keys=['conductor_C','shell_C'],phases=['A','B','C'],flatten=t=>phases.flatMap(p=>keys.map(k=>t[p][k])),delta=(a,b)=>Math.max(...flatten(a).map((v,i)=>Math.abs(v-flatten(b)[i])));
const means=rows=>Object.fromEntries(phases.map((p,i)=>[p,{conductor_C:rows[2*i].mean_C,shell_C:rows[2*i+1].mean_C}]));
function finalStats(c){const h=c.history.at(-1),a=h.regions.filter(r=>r.region==='main'),b=h.regions.filter(r=>r.region==='shell');return {loss:h.total_loss_W_per_m,main:Math.max(...a.map(r=>r.max_C)),shell:Math.max(...b.map(r=>r.max_C)),span:Math.max(...b.map(r=>r.span_K)),residual:h.temperature_residual_K};}
function label(c){return (c.shape==='circular'?'Круг':'4 уголка')+' · '+(c.mode==='bonded'?'соединены':'изолированы')+' · '+(c.cooling==='fixed'?'фикс. зазор':'раздельный обмен');}
function validRadiation(r,shape){
 const n=shape==='circular'?2:5;ok(r?.groups_per_phase===n&&r.labels?.length===3*n&&r.lengths_m?.length===3*n&&r.lengths_m.every(x=>finite(x)&&x>0)&&r.surface_mean_C?.length===3*n&&r.surface_mean_C.every(x=>finite(x)&&x>=24.99999)&&r.net_outgoing_W_per_m?.length===3*n&&r.net_outgoing_W_per_m.every(finite),'Неполный лучистый обмен');
 ok(finite(r.raw_reciprocity_error)&&r.raw_reciprocity_error>=0&&r.raw_reciprocity_error<.005&&finite(r.max_view_factor_correction)&&r.max_view_factor_correction>=0&&r.max_view_factor_correction<.01,'Недопустимая коррекция F');
 ok(r.view_factors_by_phase?.length===3,'Нет матриц F');
 for(let p=0;p<3;p++){const F=r.view_factors_by_phase[p],A=r.lengths_m.slice(p*n,(p+1)*n),Q=r.net_outgoing_W_per_m.slice(p*n,(p+1)*n);
 ok(F?.length===n&&F.every(row=>row?.length===n&&row.every(v=>finite(v)&&v>=0)&&near(sum(row),1,1e-10)),'Не замкнуты угловые коэффициенты');
 for(let i=0;i<n;i++)for(let j=0;j<n;j++)ok(near(A[i]*F[i][j],A[j]*F[j][i],1e-9),'Нарушена взаимность');
 ok(Math.abs(sum(Q))<1e-7*Math.max(1,sum(Q.map(Math.abs))),'Не замкнут лучистый баланс');}
}
function validate(s,expectedCases=CASES){
 ok(expectedCases.every(c=>CASES.includes(c))&&s?.schema==='ipb-coupled-thermal-field-study-v1'&&s.cases?.length===expectedCases.length&&s.cases.every((c,i)=>c.case===expectedCases[i]),'Неполная серия');
 for(const c of s.cases){
 ok(c.schema==='ipb-coupled-thermal-field-v1'&&c.converged===true&&c.base_run_id===BASE&&c.base_commit_sha===SHA&&c.case===c.shape+'-'+c.mode+'-'+c.cooling&&c.settings.temperature_tolerance_K===.05&&c.settings.loss_relative_tolerance===.001&&c.settings.relaxation===.85&&c.settings.max_iterations===12,'Неверная постановка');
 ok(c.history?.length>=2&&c.history.length<=12,'Неполная история');let used=Object.fromEntries(phases.map(p=>[p,{conductor_C:105,shell_C:95}])),prev=null;
 for(const [i,h] of c.history.entries()){
 ok(h.iteration===i+1&&delta(used,h.input_temperatures_C)<1e-8&&h.regions?.length===6,'Нарушена история итерации');
 for(const [k,r] of h.regions.entries())ok(r.group===[1,11,2,12,3,13][k]&&r.phase===phases[Math.floor(k/2)]&&r.region===(k%2?'shell':'main')&&[r.min_C,r.mean_C,r.max_C,r.span_K,r.mapped_loss_W_per_m,r.FEMM_loss_W_per_m,r.J_formula_loss_W_per_m].every(finite)&&r.min_C>=24.99999&&r.min_C<=r.mean_C&&r.mean_C<=r.max_C&&near(r.span_K,r.max_C-r.min_C)&&r.FEMM_loss_W_per_m>0&&r.loss_mapping_relative_error>=0&&r.loss_mapping_relative_error<.001&&r.J_formula_relative_error>=0&&r.J_formula_relative_error<.001&&near(r.loss_mapping_relative_error,Math.abs(r.mapped_loss_W_per_m-r.FEMM_loss_W_per_m)/r.FEMM_loss_W_per_m),'Некорректное поле температуры или потерь');
 const next=means(h.regions);ok(delta(next,h.computed_temperatures_C)<1e-8&&near(h.temperature_residual_K,delta(used,next))&&near(h.total_loss_W_per_m,sum(h.regions.map(r=>r.mapped_loss_W_per_m))),'Не совпадает невязка');
 const d=prev===null?null:Math.max(...h.regions.map((r,k)=>Math.abs(r.mapped_loss_W_per_m-prev[k].mapped_loss_W_per_m)/Math.max(1,prev[k].mapped_loss_W_per_m)));
 ok(d===null?h.loss_relative_change===null:near(d,h.loss_relative_change),'Не совпадает изменение потерь');
 ok(h.phase_heat_balance?.length===3&&h.phase_heat_balance.every((r,k)=>r.phase===phases[k]&&near(r.source_W_per_m,h.regions[2*k].mapped_loss_W_per_m+h.regions[2*k+1].mapped_loss_W_per_m)&&r.outer_convection_W_per_m>=0&&r.outer_radiation_W_per_m>=0&&r.relative_residual>=0&&r.relative_residual<1e-6&&near(r.relative_residual,Math.abs(r.outer_convection_W_per_m+r.outer_radiation_W_per_m-r.source_W_per_m)/Math.max(1,r.source_W_per_m))),'Не замкнут тепловой баланс');
 ok(phases.every(p=>finite(h.gap_k_W_mK_by_phase[p])&&h.gap_k_W_mK_by_phase[p]>0)&&finite(h.gap_k_relative_residual)&&h.gap_k_relative_residual>=0,'Неверная теплопроводность');
 if(c.cooling==='surface')validRadiation(h.radiation,c.shape);else ok(h.radiation===undefined&&h.gap_k_relative_residual===0,'Лишний лучистый источник');
 const done=h.temperature_residual_K<=.05&&h.loss_relative_change!==null&&h.loss_relative_change<=.001&&h.gap_k_relative_residual<=.002;
 ok(done===(i===c.history.length-1),'Неверная сходимость');
 if(!done)used=Object.fromEntries(phases.map(p=>[p,Object.fromEntries(keys.map(k=>[k,used[p][k]+.85*(next[p][k]-used[p][k])]))]));prev=h.regions;
 }
 ok(delta(used,c.final_job.materials.phase_temperatures_C)<1e-8&&c.final_job.electrical.mode===c.mode&&c.final_job.electrical.phase_current_rms_A===20000&&c.final_job.solver.mesh_mm===2,'Не совпадает финальная постановка');
 }return s;
}
const NS='http://www.w3.org/2000/svg';
function el(doc,host,tag,a={},v){const e=doc.createElementNS(NS,tag);for(const [k,x] of Object.entries(a))e.setAttribute(k,String(x));if(v!==undefined)e.textContent=v;host.append(e);return e;}
function table(doc,host,head,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const v of head){const e=doc.createElement('th');e.textContent=v;tr.append(e);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const v of row){const td=doc.createElement('td');td.textContent=v;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function plot(doc,svg,h,key,unit){svg.replaceChildren();const a=h.map(x=>x[key]),lo=0,hi=Math.max(1e-6,...a)*1.08,X=i=>78+542*i/Math.max(1,a.length-1),Y=v=>250-220*(v-lo)/(hi-lo),txt=(x,y,v,anchor='middle')=>el(doc,svg,'text',{x,y,fill:'#b3cbdc','font-size':11,'text-anchor':anchor},v);
 for(let k=0;k<=4;k++){const v=hi*k/4;el(doc,svg,'line',{x1:78,x2:620,y1:Y(v),y2:Y(v),stroke:'#43596a'});txt(68,Y(v)+4,fmt(v,2),'end');}
 const path=a.map((v,i)=>(i?'L':'M')+X(i)+' '+Y(v)).join(' ');el(doc,svg,'path',{d:path,fill:'none',stroke:'#82bdf1','stroke-width':2});a.forEach((v,i)=>{const c=el(doc,svg,'circle',{cx:X(i),cy:Y(v),r:4,fill:'#82bdf1','data-value':v});el(doc,c,'title',{},'Итерация '+(i+1)+': '+fmt(v)+' '+unit);txt(X(i),270,String(i+1));});txt(10,18,unit,'start');txt(350,292,'Итерация');
}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/coupled-thermal-field/',get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'нет опубликованного архива');return r.json();};
 const ix=Archive.select(await get(prefix+'index.json'),'coupled-thermal-field');ok(ix.schema==='ipb-coupled-thermal-field-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');
 const s=validate(await get(prefix+ix.path));ok(Archive.matches(ix,s.provenance),'Неверное происхождение');
 const folder=prefix+Archive.assets(ix);for(const c of s.cases){const o=doc.createElement('option');o.value=c.case;o.textContent=label(c);$('ctCase').append(o);}$('ctCase').value='four_angles-bonded-surface';
 function render(){const c=s.cases.find(v=>v.case===$('ctCase').value),h=c.history.at(-1),v=finalStats(c),kind=$('ctMap').value;
 const m=$('ctMetrics');m.replaceChildren();for(const [name,value] of [['Итераций',c.history.length],['Потери, Вт/м',v.loss],['Макс. проводника, °C',v.main],['Макс. оболочки, °C',v.shell],['Перепад оболочки, К',v.span],['Невязка, К',v.residual]]){const a=doc.createElement('div');a.className='metric';a.textContent=name;const b=doc.createElement('strong');b.textContent=fmt(value);b.dataset.value=value;a.append(b);m.append(a);}
 plot(doc,$('ctLossPlot'),c.history,'total_loss_W_per_m','Вт/м');plot(doc,$('ctResidualPlot'),c.history,'temperature_residual_K','К');
 const img=folder+c.case+'/'+kind+'.png';$('ctImage').src=img;$('ctImageLink').href=img;
 table(doc,$('ctRegions'),['Фаза','Область','Потери, Вт/м','Средняя, °C','Макс., °C','Перепад, К'],h.regions.map(r=>[r.phase,r.region==='main'?'Проводник':'Оболочка',fmt(r.mapped_loss_W_per_m),fmt(r.mean_C),fmt(r.max_C),fmt(r.span_K)]));
 table(doc,$('ctHistory'),['Итерация','Потери, Вт/м','Невязка, К','Изм. потерь, %','Невязка k, %'],c.history.map(r=>[r.iteration,fmt(r.total_loss_W_per_m),fmt(r.temperature_residual_K),r.loss_relative_change===null?'—':fmt(100*r.loss_relative_change,7),fmt(100*r.gap_k_relative_residual,7)]));
 table(doc,$('ctBalance'),['Фаза','Источники, Вт/м','Конвекция, Вт/м','Излучение, Вт/м','Невязка, %','k зазора, Вт/(м·К)'],h.phase_heat_balance.map(r=>[r.phase,fmt(r.source_W_per_m),fmt(r.outer_convection_W_per_m),fmt(r.outer_radiation_W_per_m),fmt(100*r.relative_residual,9),fmt(h.gap_k_W_mK_by_phase[r.phase])]));
 $('ctRadiation').hidden=!h.radiation;
 if(h.radiation){const r=h.radiation,n=r.groups_per_phase,p=phases.indexOf($('ctPhase').value),offset=p*n,labels=r.labels.slice(offset,offset+n);
 table(doc,$('ctViewFactors'),['Из / в',...labels],r.view_factors_by_phase[p].map((row,k)=>[labels[k],...row.map(v=>fmt(v,6))]));
 table(doc,$('ctRadPower'),['Группа','Длина, м','Средняя поверхность, °C','Исходящий поток, Вт/м'],labels.map((l,k)=>[l,fmt(r.lengths_m[offset+k]),fmt(r.surface_mean_C[offset+k]),fmt(r.net_outgoing_W_per_m[offset+k])]));
 $('ctRadCheck').textContent='Макс. поправка углового коэффициента: '+fmt(r.max_view_factor_correction,7)+'; невязка взаимности до коррекции: '+fmt(r.raw_reciprocity_error,7)+'. Положительный поток покидает группу.';}
 $('ctCaseReport').href=folder+c.case+'/REPORT.md';
 }
 for(const id of ['ctCase','ctMap','ctPhase'])$(id).onchange=render;
 table(doc,$('ctCompare'),['Постановка','Итераций','Начальные потери, Вт/м','Итоговые потери, Вт/м','Tмакс пров., °C','Tмакс обол., °C','Перепад обол., К'],s.cases.map(c=>{const a=finalStats(c);return [label(c),c.history.length,fmt(c.history[0].total_loss_W_per_m),fmt(a.loss),fmt(a.main),fmt(a.shell),fmt(a.span)];}));
 $('ctRun').href=Archive.sourceURL(ix);$('ctReport').href=prefix+Archive.report(ix);$('ctStatus').textContent='Шесть сходящихся расчётов FEMM с распределёнными тепловыми источниками. Серия №'+ix.run_id+'.';$('ctContent').hidden=false;render();return s;
}
return {CASES,validate,validRadiation,finalStats,mount};
});
