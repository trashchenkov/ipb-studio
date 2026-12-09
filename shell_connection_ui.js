/* Archive-only visualization of the independently verified FEMM/loop study. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBShellStudy=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const RS=[0,1,10,100,1000],COLORS=['#e5b86a','#72c6a4','#82bdf1'];
const finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(a,m)=>{if(!a)throw Error(m);};
const mag=z=>Math.hypot(z.re,z.im),add=(a,b)=>({re:a.re+b.re,im:a.im+b.im}),sum=v=>v.reduce(add,{re:0,im:0}),complex=z=>z&&finite(z.re)&&finite(z.im);
const near=(a,b,rel=1e-8)=>finite(a)&&finite(b)&&Math.abs(a-b)<=rel*Math.max(1,Math.abs(a),Math.abs(b));
const fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
const forceKeys=['Fx_dc_N_per_m','Fy_dc_N_per_m','Fx_2f_re_N_per_m','Fx_2f_im_N_per_m','Fy_2f_re_N_per_m','Fy_2f_im_N_per_m'];
function peak(f){let best=0;for(let k=0;k<720;k++){const a=2*Math.PI*k/720,c=Math.cos(a),s=Math.sin(a);best=Math.max(best,Math.hypot(f[forceKeys[0]]+c*f[forceKeys[2]]-s*f[forceKeys[3]],f[forceKeys[1]]+c*f[forceKeys[4]]-s*f[forceKeys[5]]));}return best;}
function checkRecord(r,mode){
 const j=r.job;ok(j?.electrical?.mode===mode&&j.electrical.phase_current_rms_A===20000&&j.electrical.frequency_hz===50&&j.geometry.conductor_shape==='four_angles'&&!j.geometry.phase_centers_mm&&j.solver.mesh_mm===2&&j.solver.outer_radius_mm===12000,'Несовпадение расчётной постановки');
 const I=r.shell_current_rms_A,V=r.shell_voltage_rms_V_per_m;
 ok(Array.isArray(I)&&I.length===3&&I.every(complex)&&mag(sum(I))<.15,'Нарушен баланс токов оболочек');ok(Array.isArray(V)&&V.length===(mode==='bonded'?1:3)&&V.every(complex),'Неверные комплексные напряжения');
 const f=r.external_samples_mT;ok(Array.isArray(f)&&f.length===72&&f.every(x=>finite(x)&&x>=0),'Неверные контрольные точки');
 [3,4,5].forEach((v,i)=>ok(near(r['Bmax_'+v+'m_mT'],Math.max(...f.slice(24*i,24*(i+1)))),'Несовпадение максимума поля'));
 const p=r.losses_W_per_m;ok(['main','shell','total'].every(k=>finite(p[k])&&p[k]>=0)&&near(p.main+p.shell,p.total)&&finite(r.circuit_real_power_W_per_m)&&Math.abs(r.circuit_real_power_W_per_m-p.total)<=Math.max(.05,.005*p.total),'Неверный баланс активной мощности');
 ok(Array.isArray(r.forces)&&r.forces.length===6&&new Set(r.forces.map(q=>q.region+q.phase)).size===6&&r.forces.every(q=>['main','shell'].includes(q.region)&&'ABC'.includes(q.phase)&&forceKeys.every(k=>finite(q[k]))),'Неверные силы областей');
 if(mode==='prescribed_shells'){const target=j.electrical.shell_phasors_rms_A;ok(Array.isArray(target)&&target.length===3&&target.every(complex)&&I.every((z,i)=>Math.hypot(z.re-target[i].re,z.im-target[i].im)<=Math.max(.05,mag(target[i])*1e-5)),'Не воспроизведены заданные токи');}
 return r;
}
function validate(s){
 ok(s?.schema==='ipb-end-resistance-study-v1'&&s.model?.schema==='ipb-shell-loop-impedance-v1'&&s.model.length_m===100,'Неизвестная схема исследования');
 const m=s.model;ok(Array.isArray(m.loop_impedance_ohm_per_m)&&m.loop_impedance_ohm_per_m.length===2&&m.loop_impedance_ohm_per_m.every(row=>Array.isArray(row)&&row.length===2&&row.every(complex)),'Неверная матрица импедансов');ok(Array.isArray(m.source_loop_voltage_V_per_m)&&m.source_loop_voltage_V_per_m.length===2&&m.source_loop_voltage_V_per_m.every(complex),'Неверная ЭДС');
 for(const [x,lim] of [[m.reciprocity_residual,.005],[m.bonded_current_relative_error,.005],[s.zero_R_field_relative_error,.02],[s.zero_R_loss_relative_error,.005]])ok(finite(x)&&x>=0&&x<lim,'Проверка эталона не пройдена');
 checkRecord(m.basis_records.bonded,'bonded');checkRecord(m.basis_records.isolated,'isolated');
 ok(Array.isArray(s.cases)&&s.cases.length===RS.length,'Неполная серия');
 for(const [i,r] of s.cases.entries()){
  checkRecord(r,'prescribed_shells');ok(r.resistance_mohm_per_shell===RS[i],'Неверное сопротивление');
  const R=RS[i]/1000,L=m.length_m,I=r.shell_current_rms_A,V=r.shell_voltage_rms_V_per_m,P=R*I.reduce((a,z)=>a+mag(z)**2,0);
  ok(near(r.end_losses_W,P,1e-8)&&near(r.system_total_losses_W,L*r.losses_W_per_m.total+P),'Несовпадение потерь в торцевых связях');
  const residual=[0,1].map(k=>({re:L*(V[k].re-V[2].re)+R*(I[k].re-I[2].re),im:L*(V[k].im-V[2].im)+R*(I[k].im-I[2].im)}));
  const ratio=Math.hypot(...residual.map(mag))/Math.max(1,L*Math.hypot(...m.source_loop_voltage_V_per_m.map(mag)));
  const power=L*V.reduce((a,z,k)=>a+z.re*I[k].re+z.im*I[k].im,0)+P;
  ok(near(r.loop_residual_relative,ratio)&&ratio<.001&&near(r.end_power_balance_residual_W,power,1e-6)&&Math.abs(power)<.005*Math.max(1,P,L*r.losses_W_per_m.shell),'Не пройдена проверка контуров или мощности');
 }return s;
}
function rows(s){return [...s.cases.map(r=>({...r,id:'r'+r.resistance_mohm_per_shell,label:String(r.resistance_mohm_per_shell)})),{...s.model.basis_records.isolated,id:'isolated',label:'Изол.',end_losses_W:0,system_total_losses_W:s.model.length_m*s.model.basis_records.isolated.losses_W_per_m.total}];}
const NS='http://www.w3.org/2000/svg';function el(doc,p,t,a={},v){const n=doc.createElementNS(NS,t);for(const [k,x] of Object.entries(a))n.setAttribute(k,String(x));if(v!==undefined)n.textContent=v;p.append(n);return n;}
function table(doc,host,headers,data){host.replaceChildren();const t=doc.createElement('table'),head=doc.createElement('thead'),tr=doc.createElement('tr');for(const h of headers){const n=doc.createElement('th');n.textContent=h;tr.append(n);}head.append(tr);t.append(head);const body=doc.createElement('tbody');for(const row of data){const tr=doc.createElement('tr');for(const v of row){const td=doc.createElement('td');td.textContent=v;tr.append(td);}body.append(tr);}t.append(body);host.append(t);}
function plot(doc,svg,labels,series,unit,{separateLast=false,xLabel='R, мОм (категории)',bars=false}={}){
 svg.replaceChildren();const W=640,H=310,L=78,R=22,T=24,B=48,pW=W-L-R,pH=H-T-B,n=labels.length;
 const max=Math.max(1e-9,...labels.map((_,i)=>bars?series.reduce((a,s)=>a+s.values[i],0):Math.max(...series.map(s=>s.values[i]))))*1.09;
 const X=i=>L+pW*(bars?(i+.5)/n:i/Math.max(1,n-1)),Y=y=>T+pH*(1-y/max);
 function text(x,y,v,anchor='middle',size=11){el(doc,svg,'text',{x,y,fill:'#bcd1df','text-anchor':anchor,'font-size':size},v);}
 for(let k=0;k<=4;k++){const v=k*max/4;el(doc,svg,'line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:'#345069'});text(L-7,Y(v)+4,fmt(v,3),'end');}
 labels.forEach((label,i)=>text(X(i),H-B+19,label));text(9,15,unit,'start');text(L+pW/2,H-7,xLabel);
 if(separateLast&&!bars){const x=(X(n-2)+X(n-1))/2;el(doc,svg,'line',{x1:x,x2:x,y1:T,y2:H-B,stroke:'#63809a','stroke-dasharray':'4 4'});}
 if(bars){labels.forEach((_,i)=>{let offset=0;for(const [k,s] of series.entries()){const v=s.values[i],w=pW/n*.6,rect=el(doc,svg,'rect',{x:X(i)-w/2,y:Y(offset+v),width:w,height:Y(offset)-Y(offset+v),fill:s.color,'data-series':k,'data-point':i,'data-value':v});el(doc,rect,'title',{},s.name+': '+fmt(v)+' '+unit);offset+=v;}});return;}
 for(const [k,s] of series.entries()){
  const path=s.values.slice(0,separateLast?-1:n).map((v,i)=>X(i)+','+Y(v)).join(' ');el(doc,svg,'polyline',{points:path,stroke:s.color,'stroke-width':2,fill:'none'});
  s.values.forEach((v,i)=>{const c=el(doc,svg,'circle',{cx:X(i),cy:Y(v),r:3.5,fill:s.color,'data-series':k,'data-point':i,'data-value':v});el(doc,c,'title',{},s.name+': '+fmt(v)+' '+unit);});
 }
}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/shell-connections/';
 const resp=await fetcher(prefix+'index.json',{cache:'no-store'});ok(resp.ok,'Публикация результатов ещё не завершена (HTTP '+resp.status+')');const ix=Archive.select(await resp.json(),'shell-connections');ok(ix.schema==='ipb-shell-connection-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог исследования');
 const r=await fetcher(prefix+ix.path,{cache:'no-store'});ok(r.ok,'Расчётная серия недоступна');const s=validate(await r.json());ok(Archive.matches(ix,s.provenance),'Несовпадение происхождения расчёта');
 const L=s.model.length_m,all=rows(s),labels=all.map(r=>r.label),ideal=s.model.basis_records.bonded;
 $('shellRun').href=Archive.sourceURL(ix);$('shellReport').href=prefix+Archive.report(ix);
 plot(doc,$('shellCurrentPlot'),labels,[0,1,2].map(i=>({name:'ABC'[i],color:COLORS[i],values:all.map(q=>mag(q.shell_current_rms_A[i])/1000)})),'кА',{separateLast:true});
 plot(doc,$('shellFieldPlot'),labels,[3,4,5].map((v,i)=>({name:v+' м',color:COLORS[i],values:all.map(q=>q['Bmax_'+v+'m_mT']*1000)})),'мкТл',{separateLast:true});
 plot(doc,$('shellLossPlot'),labels,[{name:'Проводники',color:COLORS[2],values:all.map(q=>L*q.losses_W_per_m.main/1000)},{name:'Оболочки',color:COLORS[1],values:all.map(q=>L*q.losses_W_per_m.shell/1000)},{name:'Соединения',color:COLORS[0],values:all.map(q=>q.end_losses_W/1000)}],'кВт',{bars:true});
 table(doc,$('shellSummary'),['R, мОм','Макс. ток, кА','Потери оболочек, Вт/м','Потери связей, кВт','Всего, кВт','Bмакс 3 м, мкТл'],all.map(q=>[q.label,fmt(Math.max(...q.shell_current_rms_A.map(mag))/1000),fmt(q.losses_W_per_m.shell),fmt(q.end_losses_W/1000),fmt(q.system_total_losses_W/1000),fmt(q.Bmax_3m_mT*1000)]));
 const items=[...all,{...ideal,id:'bonded',label:'Эталон идеального соединения',end_losses_W:0,system_total_losses_W:L*ideal.losses_W_per_m.total}];
 for(const q of items){const o=doc.createElement('option');o.value=q.id;o.textContent=q.id==='isolated'?'Эталон изоляции':q.id==='bonded'?q.label:'R = '+q.label+' мОм на оболочку';$('shellCase').append(o);}
 $('shellCase').value='r10';
 table(doc,$('shellChecks'),['Проверка','Фактическое значение'],[
 ['Невязка взаимности матрицы, %',fmt(s.model.reciprocity_residual*100,9)],['R=0: ошибка токов оболочек, %',fmt(s.model.bonded_current_relative_error*100,9)],
 ['R=0: ошибка поля / максимум эталона, %',fmt(s.zero_R_field_relative_error*100,8)],['R=0: ошибка суммарных потерь, %',fmt(s.zero_R_loss_relative_error*100,8)],
 ['Макс. невязка контурных напряжений / ЭДС, %',fmt(100*Math.max(...s.cases.map(q=>q.loop_residual_relative)),8)]]);
 function render(){
  const q=items.find(v=>v.id===$('shellCase').value),rad=Number($('shellRadius').value),offset=(rad-3)*24;
  const metrics=$('shellMetrics');metrics.replaceChildren();
  for(const [label,value] of [['Максимальный ток оболочки',fmt(Math.max(...q.shell_current_rms_A.map(mag))/1000)+' кА'],['Потери торцевых связей',fmt(q.end_losses_W/1000)+' кВт'],['Суммарные потери участка',fmt(q.system_total_losses_W/1000)+' кВт']]){const b=doc.createElement('div');b.className='metric';b.textContent=label;const x=doc.createElement('strong');x.textContent=value;b.append(x);metrics.append(b);}
  table(doc,$('shellPhasors'),['Фаза','Re I, кА','Im I, кА','|I|, кА','Re U, В/м','Im U, В/м'],q.shell_current_rms_A.map((i,k)=>{const v=q.shell_voltage_rms_V_per_m[q.id==='bonded'?0:k];return ['ABC'[k],fmt(i.re/1000),fmt(i.im/1000),fmt(mag(i)/1000),fmt(v.re,7),fmt(v.im,7)];}));
  plot(doc,$('shellAnglePlot'),Array.from({length:24},(_,k)=>k%4===0||k===23?String(k*15)+'°':''),[q,ideal,s.model.basis_records.isolated].map((a,i)=>({name:['Выбранный','Идеальное соединение','Изоляция'][i],color:[COLORS[2],COLORS[0],COLORS[1]][i],values:a.external_samples_mT.slice(offset,offset+24).map(v=>1000*v)})),'мкТл',{xLabel:'Угол сечения'});
  table(doc,$('shellForces'),['Область','Фаза','Средняя Fx, Н/м','Средняя Fy, Н/м','Макс. |F|, Н/м'],q.forces.map(f=>[f.region==='main'?'Проводник':'Оболочка',f.phase,fmt(f.Fx_dc_N_per_m),fmt(f.Fy_dc_N_per_m),fmt(peak(f))]));
 }
 $('shellCase').onchange=render;$('shellRadius').onchange=render;render();$('shellContent').hidden=false;$('shellStatus').textContent='Пять расчётов с заданными сопротивлениями и два независимых эталона FEMM · серия №'+ix.run_id+'.';return s;
}
return {validate,rows,peak,mount};
});
