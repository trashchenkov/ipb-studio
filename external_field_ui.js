/* Direct FEMM external-field samples. No reconstruction from the raster map. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBFieldStudies=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const SCHEMAS=['ipb-nominal-geometry-study-v1','ipb-external-field-sensitivity-v1'];
const RADII=[3,4,5],N=24,COLORS=['#78b5f5','#f1b864'];
const finite=x=>typeof x==='number'&&Number.isFinite(x),nonnegative=x=>finite(x)&&x>=0;
function requireThat(v,m){if(!v)throw Error(m);}
function close(a,b){return finite(a)&&finite(b)&&Math.abs(a-b)<=1e-8*Math.max(1,Math.abs(a),Math.abs(b));}
function validate(study){
 requireThat(SCHEMAS.includes(study?.schema),'Неизвестная схема расчётной серии');
 const pts=study.probes_mm;
 requireThat(Array.isArray(pts)&&pts.length===72,'Ожидаются 72 контрольные точки');
 pts.forEach((p,i)=>{const r=RADII[Math.floor(i/N)]*1000,a=(i%N)*Math.PI*2/N;requireThat(Array.isArray(p)&&p.length===2&&close(p[0],r*Math.cos(a))&&close(p[1],r*Math.sin(a)),'Несовпадение координат контрольных точек');});
 requireThat(Array.isArray(study.cases)&&study.cases.length===24,'Серия должна содержать 24 расчёта');
 const seen=new Set();
 for(const c of study.cases){
  requireThat(typeof c.case==='string'&&!seen.has(c.case),'Повтор или отсутствие идентификатора расчёта');seen.add(c.case);
  requireThat(['circular','four_angles'].includes(c.shape)&&['row','triangle'].includes(c.layout)&&['bonded','isolated'].includes(c.mode)&&[1,2,4].includes(c.mesh_mm),'Недопустимая постановка');
  requireThat(Array.isArray(c.external_samples_mT)&&c.external_samples_mT.length===pts.length&&c.external_samples_mT.every(nonnegative),'Некорректные измерения FEMM');
  requireThat(Array.isArray(c.external_rings)&&c.external_rings.length===3,'Не найдены сводные данные окружностей');
  c.external_rings.forEach((ring,j)=>{const values=c.external_samples_mT.slice(j*N,(j+1)*N);requireThat(ring.radius_m===RADII[j]&&close(ring.max_mT,Math.max(...values))&&close(ring.min_mT,Math.min(...values))&&close(ring.mean_mT,values.reduce((a,b)=>a+b,0)/N)&&close(ring.rms_over_angles_mT,Math.sqrt(values.reduce((a,b)=>a+b*b,0)/N)),'Сводные данные не совпадают с прямыми измерениями');});
 }
 const comparisons=study.mesh_comparisons??study.comparisons;
 requireThat(Array.isArray(comparisons)&&comparisons.length===(study.schema===SCHEMAS[0]?24:20),'Неполная таблица численной устойчивости');
 for(const c of comparisons){requireThat(seen.has(c.case)&&seen.has(c.reference)&&typeof c.loss_field_screen_pass==='boolean'&&nonnegative(c.max_sample_delta_mT)&&nonnegative(c.max_region_loss_delta_percent)&&nonnegative(c.external_delta_relative_to_max_reference_percent),'Некорректные данные о сходимости');}
 return study;
}
function ringSamples(c,r){const i=RADII.indexOf(Number(r));requireThat(i>=0,'Недопустимое расстояние');return c.external_samples_mT.slice(i*N,(i+1)*N).map((v,j)=>({angle:j*360/N,uT:v*1000}));}
function format(n,d=3){return finite(n)?n.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';}
function label(c){const shape=c.shape==='circular'?'Круг':'Четыре уголка',layout=c.layout==='row'?'ряд':'треугольник',mode=c.mode==='bonded'?'соединены':'изолированы';return shape+' · '+layout+' · оболочки '+mode+' · металл '+c.mesh_mm+' мм'+(c.state?' · воздух '+c.external_air_mesh_mm+' мм · R='+c.boundary_radius_m+' м':'');}
function profile(c){return c.external_rings.map(x=>({angle:x.radius_m,uT:x.max_mT*1000}));}
const NS='http://www.w3.org/2000/svg';
function element(doc,svg,tag,attrs={},value){const el=doc.createElementNS(NS,tag);Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,String(v)));if(value!==undefined)el.textContent=value;svg.append(el);return el;}
function plot(doc,svg,series,{height=340,xMin=0,xMax=345,xTicks=[0,60,120,180,240,300,345],xLabel='Угол, °',log=false}={}){
 svg.replaceChildren();const W=900,H=height,L=83,R=25,T=22,B=52,pW=W-L-R,pH=H-T-B;
 const all=series.flatMap(a=>a.map(v=>v.uT)),positive=all.filter(v=>v>0),actualLog=log&&positive.length>0&&positive.length===all.length;
 const max=Math.max(...all,0),min=actualLog?Math.floor(Math.log10(Math.min(...positive))):0;
 const upper=actualLog?Math.max(min+1,Math.ceil(Math.log10(max))):Math.max(max*1.12,1e-6);
 const px=x=>L+(x-xMin)/(xMax-xMin)*pW,py=y=>T+pH*(1-((actualLog?Math.log10(y):y)-min)/(upper-min));
 const text=(x,y,v,anchor='middle',size=12)=>element(doc,svg,'text',{x,y,fill:'#b9d0e0','text-anchor':anchor,'font-size':size},v);
 for(let i=0;i<=5;i++){const y=min+(upper-min)*i/5,screen=T+pH*(1-i/5);element(doc,svg,'line',{x1:L,x2:W-R,y1:screen,y2:screen,stroke:'#345069','stroke-width':1});text(L-9,screen+4,format(actualLog?10**y:y,4),'end');}
 for(const x of xTicks){const p=px(x);element(doc,svg,'line',{x1:p,x2:p,y1:T,y2:H-B,stroke:'#29455d'});text(p,H-B+20,String(x));}
 text(14,16,'B, мкТл','start');text(L+pW/2,H-10,xLabel);
 for(const [i,data] of series.entries()){
  element(doc,svg,'polyline',{points:data.map(v=>px(v.angle)+','+py(v.uT)).join(' '),fill:'none',stroke:COLORS[i],'stroke-width':2.1,'stroke-dasharray':i?'6 3':'none'});
  for(const v of data){const p=element(doc,svg,'circle',{cx:px(v.angle),cy:py(v.uT),r:i?3.1:3.7,fill:COLORS[i],stroke:'#102233','stroke-width':.8});element(doc,p,'title',{},'Вариант '+(i?'B':'A')+': '+format(v.uT,5)+' мкТл; '+v.angle);}
 }
 return actualLog;
}
function table(doc,host,headers,rows){
 host.replaceChildren();const t=doc.createElement('table'),head=doc.createElement('thead'),tr=doc.createElement('tr');
 for(const h of headers){const th=doc.createElement('th');th.textContent=h;tr.append(th);}head.append(tr);t.append(head);const body=doc.createElement('tbody');
 for(const row of rows){const tr=doc.createElement('tr');for(const v of row){const td=doc.createElement('td');td.textContent=String(v);tr.append(td);}body.append(tr);}t.append(body);host.append(t);
}
function caseOrder(study){return [...study.cases].sort((a,b)=>(a.shape==='four_angles'?0:1)-(b.shape==='four_angles'?0:1)||a.layout.localeCompare(b.layout)||a.mode.localeCompare(b.mode)||a.mesh_mm-b.mesh_mm||(b.boundary_radius_m??0)-(a.boundary_radius_m??0)||(a.external_air_mesh_mm??0)-(b.external_air_mesh_mm??0));}
function setupSelect(doc,el,options,preferred){el.replaceChildren();for(const [v,l] of options){const o=doc.createElement('option');o.value=v;o.textContent=l;el.append(o);}if(options.some(x=>x[0]===preferred))el.value=preferred;}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/external-field/';
 const response=await fetcher(prefix+'index.json',{cache:'no-store'});if(!response.ok)throw Error('Публикация расчётных серий ещё недоступна (HTTP '+response.status+')');
 const index=await response.json();requireThat(index.schema==='ipb-field-study-index-v1'&&Array.isArray(index.runs),'Некорректный каталог серий');
 const data=new Map(),failures=[];
 for(const entry of index.runs){
  try{requireThat(Number.isSafeInteger(entry.run_id)&&Archive.summary(entry),'Некорректная запись каталога');const resp=await fetcher(prefix+entry.path,{cache:'no-store'});requireThat(resp.ok,'HTTP '+resp.status);const s=validate(await resp.json());requireThat(Archive.matches(entry,s.provenance),'Не совпадает происхождение серии');data.set(entry.id||String(entry.run_id),{entry,s});}catch(e){failures.push(String(entry.run_id)+': '+e.message);}
 }
 requireThat(data.size>0,'Нет доступных проверенных расчётных серий'+(failures.length?' ('+failures.join('; ')+')':''));
 const options=[...data].map(([id,{entry,s}])=>[id,(s.schema===SCHEMAS[0]?'Геометрия и сетка':'Воздух и внешняя граница')+' · '+Archive.label(entry)]);
 for(const side of ['A','B'])setupSelect(doc,$('study'+side),options,options[0][0]);
 function setCases(side,prefer){const s=data.get($('study'+side).value).s,ordered=caseOrder(s);setupSelect(doc,$('case'+side),ordered.map(c=>[c.case,label(c)]),prefer??ordered[0].case);}
 setCases('A');const sa=data.get($('studyA').value).s,ca=sa.cases.find(c=>c.case===$('caseA').value);
 setCases('B',sa.cases.find(c=>c.shape===ca.shape&&c.layout===ca.layout&&c.mode!==ca.mode&&c.mesh_mm===ca.mesh_mm&&c.state===ca.state)?.case);
 function selected(side){const d=data.get($('study'+side).value);return {...d,c:d.s.cases.find(c=>c.case===$('case'+side).value)};}
 function render(){
  const a=selected('A'),b=selected('B'),radius=Number($('ring').value),log=$('scale').value==='log',rows=[ringSamples(a.c,radius),ringSamples(b.c,radius)];
  for(const [side,x] of [['A',a],['B',b]]){const p=$('source'+side);p.replaceChildren(doc.createTextNode(label(x.c)+' · '));const link=doc.createElement('a');link.href=Archive.sourceURL(x.entry);link.textContent='исходный прогон FEMM';p.append(link);}
  $('comparisonNote').textContent='Сопоставляются одинаковые координаты контрольных точек. Условия: ток 20 кА, 50 Гц, заданные температуры 105/95 °C; форма, схема, сетка и граница зависят от выбранной постановки. При различии нескольких параметров причинный эффект одного параметра не выделяется.';
  const actual=plot(doc,$('anglePlot'),rows,{log});plot(doc,$('radiusPlot'),[profile(a.c),profile(b.c)],{height:300,xMin:3,xMax:5,xTicks:RADII,xLabel:'Расстояние, м',log});
  $('plotNote').textContent='Маркеры — 24 прямых значения FEMM; отрезки соединяют соседние точки, не определяя поле между ними.'+(log&&!actual?' Логарифмическая шкала недоступна для нулевых значений; показана линейная.':'');
  table(doc,$('pointTable'),['Угол, °','A, мкТл','B, мкТл','B − A, мкТл'],rows[0].map((v,i)=>[v.angle,format(v.uT,5),format(rows[1][i].uT,5),format(rows[1][i].uT-v.uT,5)]));
  table(doc,$('ringTable'),['Расстояние, м','Макс. A, мкТл','Макс. B, мкТл','Среднее A, мкТл','Среднее B, мкТл','B/A (макс.)'],RADII.map((r,i)=>{const x=a.c.external_rings[i],y=b.c.external_rings[i];return [r,format(x.max_mT*1000,5),format(y.max_mT*1000,5),format(x.mean_mT*1000,5),format(y.mean_mT*1000,5),x.max_mT>0?format(y.max_mT/x.max_mT,3):'—'];}));
  const seen=new Set(),checks=[];
  for(const d of [a,b]){for(const c of d.s.mesh_comparisons??d.s.comparisons){if(c.case!==d.c.case&&c.reference!==d.c.case)continue;const key=(d.entry.id||d.entry.run_id)+'/'+c.case+'/'+c.reference;if(seen.has(key))continue;seen.add(key);checks.push(['#'+d.entry.run_id+' · '+(c.change??c.case+' ↔ '+c.reference),format(c.max_region_loss_delta_percent,4),format(c.external_delta_relative_to_max_reference_percent,4),format(c.max_sample_delta_mT*1000,5),c.loss_field_screen_pass?'Порог пройден':'Требует уточнения']);}}
  table(doc,$('convergence'),['Сравнение','Макс. Δ потерь, %','ΔB / Bмакс, %','Макс. |ΔB|, мкТл','Порог 1%'],checks.length?checks:[['Нет сопоставимой проверки','—','—','—','—']]);
 }
 for(const side of ['A','B']){$('study'+side).onchange=()=>{setCases(side);render();};$('case'+side).onchange=render;}$('ring').onchange=render;$('scale').onchange=render;
 $('studyContent').hidden=false;$('studyStatus').textContent='Загружено проверенных серий: '+data.size+'. Источник — архивы реальных прогонов FEMM.'+(failures.length?' Не удалось загрузить: '+failures.join('; '):'');render();
 return {data,render};
}
return {validate,ringSamples,profile,label,mount};
});
