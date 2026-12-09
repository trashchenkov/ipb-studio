/* Verified FEMM force-study results; no synthetic force reconstruction. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBForceUI=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const keys=['Fx_dc_N_per_m','Fy_dc_N_per_m','Fx_2f_re_N_per_m','Fx_2f_im_N_per_m','Fy_2f_re_N_per_m','Fy_2f_im_N_per_m'];
const cases=['circular-row-bonded-h4','four_angles-row-bonded-h4','four_angles-row-bonded-h2','four_angles-triangle-isolated-h4'];
const seriesCases={nominal:cases,scaling:['bonded','isolated'].flatMap(m=>[[20,2],[100,2],[100,1]].map(([ka,h])=>'ab-'+m+'-'+ka+'ka-h'+h)),agrawal:['circular','four_angles'].flatMap(s=>['bonded','isolated'].flatMap(m=>['ab_test','abc_rating'].map(r=>s+'-'+m+'-'+r)))};
const seriesNames={nominal:'Номинальный режим · ABC 20 кА',scaling:'Масштабирование · AB 20/100 кА',agrawal:'По Агравалу · AB 113,46 / ABC 122 кА'};
const names={'circular-row-bonded-h4':'Круг · ряд · соединены · 4 мм','four_angles-row-bonded-h4':'4 уголка · ряд · соединены · 4 мм','four_angles-row-bonded-h2':'4 уголка · ряд · соединены · 2 мм','four_angles-triangle-isolated-h4':'4 уголка · треугольник · изолированы · 4 мм'};
const finite=n=>typeof n==='number'&&Number.isFinite(n),ok=(v,m)=>{if(!v)throw Error(m);},fmt=(v,d=5)=>finite(v)?v.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
function value(coef,theta,mode='instant'){ok(Array.isArray(coef)&&coef.length===3&&coef.every(finite),'Некорректные коэффициенты силы');return mode==='mean'?coef[0]:coef[0]+coef[1]*Math.cos(2*theta)-coef[2]*Math.sin(2*theta);}
function vector(r,theta,mode='instant'){return [value([r[keys[0]],r[keys[2]],r[keys[3]]],theta,mode),value([r[keys[1]],r[keys[4]],r[keys[5]]],theta,mode)];}
function seriesKey(j){return !j.fault_case?'nominal':j.fault_case.series==='ab_force_density_scaling'?'scaling':j.fault_case.series==='agrawal_rated_harmonic_force'?'agrawal':null;}
function caseKey(j){const g=j.geometry,e=j.electrical,h=j.solver.mesh_mm,s=seriesKey(j);return s==='scaling'?'ab-'+e.mode+'-'+e.phase_current_rms_A/1000+'ka-h'+h:s==='agrawal'?(g.conductor_shape||'circular')+'-'+e.mode+'-'+j.fault_case.scenario:(g.conductor_shape||'circular')+'-'+(g.phase_centers_mm?'triangle':'row')+'-'+e.mode+'-h'+h;}
function balanced(I){return [0,-120,120].map(a=>({re:I*Math.cos(a*Math.PI/180),im:I*Math.sin(a*Math.PI/180)}));}
function phaseCurrents(j){return j.electrical.fault_phasors_rms_A||balanced(j.electrical.phase_current_rms_A);}
function validateExcitation(j){
 const s=seriesKey(j),e=j.electrical,I=e.phase_current_rms_A,g=j.geometry;
 ok(s&&seriesCases[s].includes(caseKey(j))&&e.frequency_hz===50,'Неожиданная постановка FEMM');
 if(s==='nominal'){ok(I===20000&&!e.fault_phasors_rms_A,'Неверный номинальный ток');return;}
 ok(j.fault_case.type==='harmonic_section'&&!g.phase_centers_mm,'Неизвестный аварийный режим');
 const ab=s==='scaling'||j.fault_case.scenario==='ab_test',target=ab?[{re:I,im:0},{re:-I,im:0},{re:0,im:0}]:balanced(I),p=e.fault_phasors_rms_A;
 ok(Array.isArray(p)&&p.length===3&&p.every((q,i)=>finite(q.re)&&finite(q.im)&&Math.hypot(q.re-target[i].re,q.im-target[i].im)<1e-6),'Неверные фазные токи');
 if(s==='scaling')ok(g.conductor_shape==='four_angles'&&[20000,100000].includes(I),'Неверный ток масштабирования');
 if(s==='agrawal')ok(I===(ab?113460:122000)&&j.solver.mesh_mm===2&&j.reference_basis?.rated_short_time_current_A===122000&&j.reference_basis?.derived_ab_test_current_A===113460,'Неверный режим Агравала');
}
function caseLabel(j){const s=seriesKey(j);if(s==='nominal')return names[caseKey(j)];return (j.geometry.conductor_shape==='four_angles'?'4 уголка':'Круг')+' · '+(s==='scaling'||j.fault_case.scenario==='ab_test'?'AB':'ABC')+' '+fmt(j.electrical.phase_current_rms_A/1000,2)+' кА · '+(j.electrical.mode==='bonded'?'соединены':'изолированы')+' · '+j.solver.mesh_mm+' мм';}
function normalizeIndex(index){const runs=index.schema==='ipb-force-index-v1'?[{...index,kind:'nominal'}]:index.schema==='ipb-force-index-v2'?index.runs:null;
 ok(Array.isArray(runs)&&runs.length>0,'Некорректный каталог');const seen=new Set();
 for(const r of runs){Archive.source(r);const expected=seriesCases[r.kind],key=r.kind+'/'+r.run_id+'/'+Archive.attempt(r);ok(!seen.has(key)&&expected&&Array.isArray(r.cases)&&r.cases.length===expected.length&&new Set(r.cases).size===expected.length&&r.cases.every(c=>expected.includes(c)),'Некорректная серия');seen.add(key);
  if(r.source_provenance_version===2)ok(r.id==='run-'+r.run_id+'/attempt-'+Archive.attempt(r)&&r.assets_path===r.id+'/','Некорректный адрес попытки');
 }
 const kinds=new Set();return [...runs].sort((a,b)=>b.run_id-a.run_id||(Archive.attempt(b)||0)-(Archive.attempt(a)||0)).map(r=>{const selection=kinds.has(r.kind)?r.kind+'@'+(r.id||'run-'+r.run_id):r.kind;kinds.add(r.kind);return {...r,selection};});
}
function validate(s,geo){
 ok(s?.schema==='ipb-force-density-v1'&&s.sector_count===72&&s.units.integrated_force==='N/m','Неизвестная схема силовых данных');
 ok(s.job.solver.force_density_export===true&&!s.job.thermal,'Неожиданное задание FEMM');validateExcitation(s.job);
 ok(geo.errors(s.job.geometry).length===0,'Некорректная геометрия');
 const check=r=>{ok(keys.every(k=>finite(r[k]))&&finite(r.area_mm2)&&r.area_mm2>0,'Некорректные интегральные силы');for(const k of keys){const d=r.validation?.[k];ok(d&&finite(d.absolute_error_N_per_m)&&finite(d.tolerance_N_per_m)&&d.absolute_error_N_per_m>=0&&d.tolerance_N_per_m>0&&d.absolute_error_N_per_m<=d.tolerance_N_per_m,'Проверка интеграла отсутствует или не пройдена');}};
 ok(Array.isArray(s.regions)&&s.regions.length===6,'Неполная таблица областей');
 const seen=new Set();
 for(const r of s.regions){check(r);ok(['main','shell'].includes(r.region)&&['A','B','C'].includes(r.phase),'Неизвестная область');seen.add(r.region+r.phase);ok(Array.isArray(r.sectors)&&r.sectors.length===72,'Ожидаются 72 сектора');let area=0;
  r.sectors.forEach((p,i)=>{ok(p.start_deg===5*i&&p.end_deg===5*(i+1)&&finite(p.area_m2)&&p.area_m2>=0,'Некорректный сектор');for(const k of ['radial','tangential'])ok(Array.isArray(p[k])&&p[k].length===3&&p[k].every(finite),'Некорректная эпюра');area+=p.area_m2;});
  ok(Math.abs(area/(r.area_mm2*1e-6)-1)<1e-8,'Площадь секторов не совпадает с площадью области');
 }ok(seen.size===6,'Повтор области');
 const isAngles=geo.angles(s.job.geometry);ok(Array.isArray(s.profiles)&&s.profiles.length===(isAngles?12:0),'Неполный набор профилей');
 if(isAngles)for(const ph of 'ABC'){const main=s.regions.find(r=>r.region==='main'&&r.phase===ph),ps=s.profiles.filter(r=>r.phase===ph);ok(ps.length===4&&new Set(ps.map(p=>p.profile)).size===4&&ps.every(p=>['NE','NW','SW','SE'].includes(p.profile)),'Некорректные профили');for(const p of ps)check(p);
  for(const k of keys){const sum=ps.reduce((a,p)=>a+p[k],0);ok(Math.abs(sum-main[k])<=1e-6*Math.max(1,...ps.map(p=>Math.abs(p[k]))),'Сумма сил профилей не совпадает с фазой');}
 }return s;
}
const NS='http://www.w3.org/2000/svg';
function el(doc,parent,tag,attrs={},text){const n=doc.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;parent.append(n);return n;}
function table(doc,host,headers,rows){host.replaceChildren();const t=doc.createElement('table'),head=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of headers){const n=doc.createElement('th');n.textContent=x;tr.append(n);}head.append(tr);t.append(head);const body=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}body.append(tr);}t.append(body);host.append(t);}
function svgText(doc,svg,x,y,t,anchor='middle',size=12){return el(doc,svg,'text',{x,y,fill:'#c4d9e7','text-anchor':anchor,'font-size':size},t);}
function sectorValues(r,theta,mode){return r.sectors.map(p=>({angle:(p.start_deg+p.end_deg)/2,start:p.start_deg,end:p.end_deg,radial:value(p.radial,theta,mode),tangential:value(p.tangential,theta,mode)}));}
function drawSectors(doc,svg,r,theta,mode){
 svg.replaceChildren();const rows=sectorValues(r,theta,mode),W=640,H=340,L=65,R=20,T=25,B=45,span=H-T-B;
 const max=Math.max(1e-12,...r.sectors.flatMap(p=>['radial','tangential'].map(k=>Math.abs(p[k][0])+(mode==='instant'?Math.hypot(p[k][1],p[k][2]):0))))*1.08;
 const X=x=>L+x/360*(W-L-R),Y=y=>T+span*(1-y/max)/2;
 for(let i=-2;i<=2;i++){const q=i*max/2;el(doc,svg,'line',{x1:L,x2:W-R,y1:Y(q),y2:Y(q),stroke:i===0?'#92a7b9':'#34546b','stroke-width':i===0?1.5:1});svgText(doc,svg,L-7,Y(q)+4,fmt(q,3),'end');}
 for(let a=0;a<=360;a+=60){el(doc,svg,'line',{x1:X(a),x2:X(a),y1:T,y2:H-B,stroke:'#29475d'});svgText(doc,svg,X(a),H-B+18,a+'°');}
 svgText(doc,svg,8,15,'Н/м','start');svgText(doc,svg,(L+W-R)/2,H-7,'Угол сечения');
 for(const [k,color] of [['radial','#81bff7'],['tangential','#efb76a']]){
  el(doc,svg,'polyline',{points:rows.flatMap(p=>[[X(p.start),Y(p[k])],[X(p.end),Y(p[k])]]).map(p=>p.join(',')).join(' '),fill:'none',stroke:color,'stroke-width':2});
  for(const p of rows){const dot=el(doc,svg,'circle',{cx:X(p.angle),cy:Y(p[k]),r:2,fill:color,'data-component':k,'data-sector':p.start,'data-value':p[k]});el(doc,dot,'title',{},p.start+'–'+p.end+'°: '+fmt(p[k])+' Н/м');}
 }return rows;
}
function drawVector(doc,svg,g,geo,region,ps,theta,mode){
 svg.replaceChildren();const W=440,H=420,r=g.shell_outer_diameter_mm/2,s=150/r,cx=W/2,cy=H/2,X=x=>cx+x*s,Y=y=>cy-y*s;
 for(const radius of [r,r-g.shell_wall_mm])el(doc,svg,'circle',{cx,cy,r:radius*s,fill:'none',stroke:'#8ca8bb','stroke-width':1});
 if(geo.angles(g)){for(const p of geo.profiles(g))el(doc,svg,'polygon',{points:p.map(([x,y])=>X(x)+','+Y(y)).join(' '),fill:'#b89150',stroke:'#e5bf7c','stroke-width':.5});}else{for(const radius of [g.conductor_outer_diameter_mm/2,g.conductor_outer_diameter_mm/2-g.conductor_wall_mm])el(doc,svg,'circle',{cx,cy,r:radius*s,fill:'none',stroke:'#e5bf7c','stroke-width':1.3});}
 el(doc,svg,'line',{x1:cx-168,x2:cx+168,y1:cy,y2:cy,stroke:'#456176','stroke-dasharray':'4 4'});el(doc,svg,'line',{x1:cx,x2:cx,y1:cy-168,y2:cy+168,stroke:'#456176','stroke-dasharray':'4 4'});svgText(doc,svg,cx+177,cy+4,'X');svgText(doc,svg,cx,cy-177,'Y');
 const list=ps.length?ps:[region],scaleBase=Math.max(1e-12,...list.map(q=>Math.hypot(q[keys[0]],q[keys[1]])+(mode==='instant'?Math.hypot(q[keys[2]],q[keys[3]],q[keys[4]],q[keys[5]]):0))),scale=60/scaleBase;
 const defs=el(doc,svg,'defs'),mark=el(doc,defs,'marker',{id:'forceArrow',markerWidth:7,markerHeight:7,refX:6,refY:3.5,orient:'auto'});el(doc,mark,'path',{d:'M0 0 L7 3.5 L0 7 Z',fill:'#ff9d83'});
 for(const q of list){
  const f=vector(q,theta,mode),m=Math.hypot(...f);let anchor=[cx,cy];
  if(q.profile){const signs={NE:[1,1],NW:[-1,1],SW:[-1,-1],SE:[1,-1]}[q.profile];anchor=[X(signs[0]*g.conductor_width_mm*.38),Y(signs[1]*g.conductor_height_mm*.38)];}
  const [x,y]=anchor;el(doc,svg,'circle',{cx:x,cy:y,r:2.5,fill:'#fcd9b1'});
  if(m>scaleBase*1e-8)el(doc,svg,'line',{x1:x,y1:y,x2:x+scale*f[0],y2:y-scale*f[1],stroke:'#ff9d83','stroke-width':2.4,'marker-end':'url(#forceArrow)','data-force':q.profile||q.region});
  svgText(doc,svg,x,y-9,(q.profile?q.profile+' · ':'')+fmt(m,3)+' Н/м','middle',11);
 }svgText(doc,svg,cx,H-17,'60 px ≙ '+fmt(scaleBase,4)+' Н/м');
 return list;
}
async function mount(doc,fetcher=fetch,geo=globalThis.IPBGeometry){
 const $=id=>doc.getElementById(id),prefix='./studies/forces/';const resp=await fetcher(prefix+'index.json',{cache:'no-store'});ok(resp.ok,'Архив ещё не опубликован (HTTP '+resp.status+')');
 const runs=normalizeIndex(await resp.json()),data=new Map(),series=$('forceSeries');
 for(const run of runs){
  const option=doc.createElement('option');option.value=run.selection;option.textContent=seriesNames[run.kind]+' · '+Archive.label(run);series.append(option);
  for(const id of run.cases){const folder=prefix+Archive.assets(run)+id+'/',r=await fetcher(folder+'force-study.json',{cache:'no-store'});ok(r.ok,'Отсутствует расчёт '+id);const s=validate(await r.json(),geo);ok(seriesKey(s.job)===run.kind&&caseKey(s.job)===id&&Archive.matches(run,s.provenance),'Несовпадение происхождения данных');data.set(run.selection+':'+id,{s,folder,run,id});}
 }
 series.value=runs.some(r=>r.kind==='nominal')?'nominal':runs[0].kind;
 function populate(){const options=$('forceCase');options.replaceChildren();for(const entry of data.values()){if(entry.run.selection!==series.value)continue;const option=doc.createElement('option');option.value=entry.id;option.textContent=caseLabel(entry.s.job);options.append(option);}
  const preferred={nominal:'four_angles-row-bonded-h2',agrawal:'four_angles-bonded-abc_rating',scaling:'ab-bonded-100ka-h1'}[runs.find(r=>r.selection===series.value).kind];if(data.has(series.value+':'+preferred))options.value=preferred;
 }
 populate();
 function render(){
  const id=$('forceCase').value,{s,folder,run}=data.get(series.value+':'+id),ph=$('forcePhase').value,kind=$('forceRegion').value,mode=$('forceMode').value,deg=Number($('forceAngle').value),theta=deg*Math.PI/180,r=s.regions.find(q=>q.phase===ph&&q.region===kind),ps=kind==='main'?s.profiles.filter(q=>q.phase===ph):[];
  $('forceAngle').disabled=mode==='mean';$('forceTime').textContent=mode==='mean'?'не применяется':deg+'° · '+fmt(deg/360/s.job.electrical.frequency_hz*1000,3)+' мс';
  $('forceSource').textContent=caseLabel(s.job)+' · '+s.job.electrical.frequency_hz+' Гц · T проводника/оболочки '+s.job.materials.conductor_C+'/'+s.job.materials.shell_C+' °C · FEMM #'+run.run_id;
  $('forceRunLink').href=Archive.sourceURL(run);$('forceRunLink').textContent='Исходный прогон FEMM #'+run.run_id;
  $('forceBasis').textContent=run.kind==='agrawal'?'Агравал, пример 31.1, с. 31/945; §32.3.5, с. 32/957. 122 кА — односекундный рейтинг; 113,46 кА — производное испытательное значение. Заданный гармонический режим, не фактический ток КЗ и не проверка стойкости.':run.kind==='scaling'?'Заданные токи AB для проверки F ∝ I² и чувствительности к сетке. Не расчёт тока КЗ сети.':'Симметричный номинальный режим 20 кА, проектный ток примера 31.1 Агравала.';
  table(doc,$('forceCurrents'),['Фаза','Действующий ток, кА','Фазовый угол, °'],phaseCurrents(s.job).map((p,i)=>{const mag=Math.hypot(p.re,p.im);return ['ABC'[i],fmt(mag/1000,3),mag>1e-9?fmt(Math.atan2(p.im,p.re)*180/Math.PI,2):'—'];}));
  const list=drawVector(doc,$('forceVectorPlot'),s.job.geometry,geo,r,ps,theta,mode);
  $('forceVectorNote').textContent=ps.length?'Стрелки показывают результирующие силы отдельных профилей. Точки начала стрелок условны и не являются центрами приложения нагрузки.':'Стрелка показывает результирующую силу области. Положение её начала условно.';
  table(doc,$('forceTable'),['Элемент','Fx, Н/м','Fy, Н/м','|F|, Н/м'],[...list.map(q=>{const f=vector(q,theta,mode);return [q.profile|| (kind==='main'?'Проводник':'Оболочка'),...f.map(x=>fmt(x)),fmt(Math.hypot(...f))];}),...(ps.length?[['Весь проводник',...vector(r,theta,mode).map(x=>fmt(x)),fmt(Math.hypot(...vector(r,theta,mode)))]]:[])]);
  const rows=drawSectors(doc,$('forceSectorPlot'),r,theta,mode);
  table(doc,$('forceSectorTable'),['Сектор, °','Радиальная, Н/м','Тангенциальная, Н/м'],rows.map(p=>[p.start+'–'+p.end,fmt(p.radial),fmt(p.tangential)]));
  const f=vector(r,theta,mode),values=[['Модуль результирующей',Math.hypot(...f)],['Макс. |радиальная| / сектор',Math.max(...rows.map(p=>Math.abs(p.radial)))],['Макс. |тангенциальная| / сектор',Math.max(...rows.map(p=>Math.abs(p.tangential)))]];
  const metrics=$('forceMetrics');metrics.replaceChildren();for(const [n,v] of values){const item=doc.createElement('div');item.className='metric';item.textContent=n;const strong=doc.createElement('strong');strong.textContent=fmt(v)+' Н/м';item.append(strong);metrics.append(item);}
  $('forceValidation').textContent='Все шесть компонент каждой области'+(s.profiles.length?' и 12 отдельных профилей':'')+' прошли проверку интегралов. Для выбранной области максимальная абсолютная невязка: '+fmt(Math.max(...keys.map(k=>r.validation[k].absolute_error_N_per_m)),8)+' Н/м.';
  if($('forceMeanMap').getAttribute('src')!==folder+'mean.png'){$('forceMeanMap').src=folder+'mean.png';$('forceInstantMap').src=folder+'instant_y.png';$('forceReport').href=folder+'REPORT.md';}
 }
 series.onchange=()=>{populate();render();};for(const k of ['forceCase','forcePhase','forceRegion','forceMode'])$(k).onchange=render;$('forceAngle').oninput=render;
 $('forceContent').hidden=false;$('forceStatus').textContent='Проверенные постановки FEMM: '+data.size+' · серии: '+runs.length+'.';render();return {data,render};
}
return {keys,cases,seriesCases,seriesKey,phaseCurrents,caseLabel,value,vector,sectorValues,caseKey,normalizeIndex,validate,mount};
});
