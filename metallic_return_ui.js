/* Explicit metallic return, verified FEMM basis only. No conductive earth. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBMetallicReturn=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const CASES={one_point:{shell_links_microohm:[[10,1000,10],[10,10,10]],return_links_microohm:[0,null]},two_point_ideal:{shell_links_microohm:[[0,0,0],[0,0,0]],return_links_microohm:[0,0]},two_point_equal:{shell_links_microohm:[[10,10,10],[10,10,10]],return_links_microohm:[10,10]},two_point_defect:{shell_links_microohm:[[10,1000,10],[10,10,10]],return_links_microohm:[10,10]},two_point_resistive:{shell_links_microohm:[[10,1000,10],[10,10,10]],return_links_microohm:[1000,1000]}};
const LABELS={one_point:'Одноточечная, дефект B',two_point_ideal:'Двухточечная, идеальная',two_point_equal:'Двухточечная, равные связи',two_point_defect:'Двухточечная, дефект B',two_point_resistive:'Двухточечная, сопротивления G'};
const NAMES=['zero','a','b','c'],finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(v,m)=>{if(!v)throw Error(m);};
const z=(re=0,im=0)=>({re,im}),valid=q=>q&&finite(q.re)&&finite(q.im),add=(a,b)=>z(a.re+b.re,a.im+b.im),neg=a=>z(-a.re,-a.im),sub=(a,b)=>add(a,neg(b)),scale=(a,k)=>z(a.re*k,a.im*k),conj=a=>z(a.re,-a.im),mul=(a,b)=>z(a.re*b.re-a.im*b.im,a.re*b.im+a.im*b.re),mag=a=>Math.hypot(a.re,a.im),div=(a,b)=>{const d=mag(b)**2;ok(d>0&&finite(d),'Вырожденная матрица');return scale(mul(a,conj(b)),1/d);};
const sum=a=>a.reduce(add,z()),sn=a=>a.reduce((v,w)=>v+w,0),norm=a=>Math.hypot(...a.map(mag)),dot=(a,b)=>sum(a.map((x,i)=>mul(x,b[i]))),fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
const near=(a,b,t=1e-7)=>finite(a)&&finite(b)&&Math.abs(a-b)<=t*Math.max(1,Math.abs(a),Math.abs(b));
const rel=(a,b)=>norm(a.map((x,i)=>sub(x,b[i])))/Math.max(1,norm(b));
function solveLinear(A,b){
 A=A.map(row=>row.slice());b=b.slice();const n=b.length,s=Math.max(...A.flat().map(mag));ok(s>0,'Нулевая матрица');
 for(let k=0;k<n;k++){let p=k;for(let i=k+1;i<n;i++)if(mag(A[i][k])>mag(A[p][k]))p=i;ok(mag(A[p][k])>1e-13*s,'Вырожденная цепь');[A[k],A[p]]=[A[p],A[k]];[b[k],b[p]]=[b[p],b[k]];
  for(let i=k+1;i<n;i++){const f=div(A[i][k],A[k][k]);for(let j=k;j<n;j++)A[i][j]=sub(A[i][j],mul(f,A[k][j]));b[i]=sub(b[i],mul(f,b[k]));}
 }
 const x=Array(n);for(let i=n-1;i>=0;i--){let q=b[i];for(let j=i+1;j<n;j++)q=sub(q,mul(A[i][j],x[j]));x[i]=div(q,A[i][i]);}return x;
}
function solve(model,L,links,ground){
 ok(finite(L)&&L>0&&Array.isArray(links)&&links.length===2&&links.every(r=>r?.length===3&&r.every(x=>finite(x)&&x>=0))&&ground?.length===2&&ground.every(r=>r===null||finite(r)&&r>=0),'Неверные параметры цепи');
 const r=links[0].map((v,k)=>(v+links[1][k])*1e-6),Z=model.loop_impedance_ohm_per_m,d=model.source_loop_voltage_V_per_m;
 const A=Z.map((row,i)=>row.map((v,j)=>add(scale(v,L),z(i===j?r[i]:0)))),b=d.map(v=>scale(v,-L));let q;
 if(ground.includes(null)){
  const T=Array.from({length:2},(_,i)=>Array.from({length:2},(_,j)=>add(sub(sub(A[i][j],A[i][2]),A[2][j]),A[2][2])));
  const x=solveLinear(T,[sub(b[0],b[2]),sub(b[1],b[2])]);q=[...x,neg(sum(x))];
 }else q=solveLinear(A.map(row=>row.map(v=>add(v,z(sn(ground)*1e-6)))),b);
 return [...q,neg(sum(q))];
}
function predict(model,L,links,ground){
 const I=solve(model,L,links,ground),records=model.basis_records,coeff=I.slice(0,3).map(v=>scale(v,1/model.basis_A_rms));
 const blend=v=>add(v[0],sum(coeff.map((q,i)=>mul(q,sub(v[i+1],v[0])))));
 const B=Array.from({length:72},(_,k)=>1000*Math.hypot(...[0,1].map(j=>mag(blend(NAMES.map(n=>records[n].probe_B_rms_T[k][j]))))));
 const V=Array.from({length:7},(_,k)=>blend(NAMES.map(n=>records[n].terminal_voltage_rms_V_per_m[k])));
 const main=[0,-120,120].map(a=>z(20000*Math.cos(a*Math.PI/180),20000*Math.sin(a*Math.PI/180)));
 const P=dot(V,[...main,...I].map(conj)).re;
 const losses=[0,1].map(k=>[...links[k].map((r,i)=>r*1e-6*mag(I[i])**2),ground[k]===null?0:ground[k]*1e-6*mag(I[3])**2]);
 const end=sn(losses.flat()),D=I.map((v,i)=>add(scale(V[i+3],L),scale(v,i===3?(ground.includes(null)?0:sn(ground)*1e-6):(links[0][i]+links[1][i])*1e-6)));
 const delta=ground.includes(null)?D.slice(0,2).map(v=>sub(v,D[2])):D.slice(0,3).map(v=>sub(v,D[3]));
 const err=norm(delta)/Math.max(1,L*norm(model.source_loop_voltage_V_per_m)),power=L*dot(V.slice(3),I.map(conj)).re+end;
 ok(P>=0&&B.every(finite)&&err<.001&&Math.abs(power)<.005*Math.max(1,end,L*P),'Не замкнут баланс цепи и мощности');
 return {currents_rms_A:I,external_samples_mT:B,terminal_voltage_rms_V_per_m:V,section_loss_W_per_m:P,link_losses_W:losses,end_losses_W:end,total_losses_W:L*P+end,loop_residual_relative:err,power_residual_W:power};
}
function checkRecord(r,mode,geom){
 const j=r.job;ok(j?.electrical?.mode===mode&&j.electrical.phase_current_rms_A===20000&&j.electrical.frequency_hz===50&&j.geometry.conductor_shape==='four_angles'&&!j.geometry.phase_centers_mm&&j.solver.mesh_mm===2&&j.solver.outer_radius_mm===12000,'Не совпадает постановка FEMM');
 ok(JSON.stringify(j.return_path)===JSON.stringify(geom),'Не совпадает геометрия шины');
 const I=r.currents_rms_A,V=r.terminal_voltage_rms_V_per_m,B=r.probe_B_rms_T;
 ok(I?.length===4&&I.every(valid)&&mag(sum(I))<.2&&V?.length===7&&V.every(valid)&&r.loop_conductor_voltage_rms_V_per_m?.length===4&&r.loop_conductor_voltage_rms_V_per_m.every((v,i)=>mag(sub(v,V[i+3]))<1e-8),'Неверные токи или напряжения');
 ok(B?.length===72&&B.every(v=>v?.length===2&&v.every(valid))&&r.external_samples_mT?.length===72&&B.every((v,i)=>near(1000*norm(v),r.external_samples_mT[i])),'Нет комплексных контрольных полей');
 const p=r.losses_W_per_m;ok(['main','shell','return','total'].every(k=>finite(p[k])&&p[k]>=0)&&near(p.main+p.shell+p.return,p.total),'Неверные потери');
 const main=[0,-120,120].map(a=>z(20000*Math.cos(a*Math.PI/180),20000*Math.sin(a*Math.PI/180)));
 ok(Math.abs(dot(V,[...main,...I].map(conj)).re-p.total)<Math.max(.05,.005*p.total),'Нарушен баланс мощности FEMM');
 if(mode==='prescribed_return'){const t=j.electrical.shell_phasors_rms_A;ok(t?.length===3&&t.every(valid)&&rel(I,[...t,neg(sum(t))])<.005,'Не воспроизведены заданные токи');}
 return r;
}
function validate(s){
 const g=s?.return_path,m=s?.model;
 ok(s?.schema==='ipb-metallic-return-study-v1'&&s.length_m===100&&g?.center_mm?.[0]===0&&g.center_mm[1]===-2200&&g.radius_mm===25&&g.rho20_ohm_m===1.724e-8&&g.alpha_per_K===.00393&&g.temperature_C===75,'Неизвестная схема исследования');
 ok(m?.schema==='ipb-metallic-return-basis-v1'&&m.basis_A_rms===10000&&m.loop_impedance_ohm_per_m?.length===3&&m.loop_impedance_ohm_per_m.every(row=>row?.length===3&&row.every(valid))&&m.source_loop_voltage_V_per_m?.length===3&&m.source_loop_voltage_V_per_m.every(valid),'Некорректная матрица');
 for(const [k,mode] of [...NAMES.map(n=>[n,'prescribed_return']),['floating','floating_return'],['ideal','bonded_return']])checkRecord(m.basis_records[k],mode,g);
 const M=m.loop_impedance_ohm_per_m,scaleZ=Math.max(...M.flat().map(mag)),ref=m.basis_records.zero.loop_conductor_voltage_rms_V_per_m;
 for(let i=0;i<3;i++){
  const d=sub(ref[i],ref[3]);ok(mag(sub(d,m.source_loop_voltage_V_per_m[i]))<1e-8,'Неверная ЭДС');
  for(let j=0;j<3;j++){
   const v=m.basis_records[NAMES[j+1]].loop_conductor_voltage_rms_V_per_m;
   const a=scale(sub(sub(v[i],v[3]),d),1/m.basis_A_rms);ok(mag(sub(a,M[i][j]))<1e-10,'Неверный элемент матрицы');
   ok(mag(sub(M[i][j],M[j][i]))/scaleZ<.005,'Нарушена взаимность');
  }
 }
 const H=M.map((row,i)=>row.map((v,j)=>scale(add(v,conj(M[j][i])),.5))),C=Array.from({length:3},()=>Array.from({length:3},()=>z()));
 for(let i=0;i<3;i++)for(let j=0;j<=i;j++){const v=sub(H[i][j],sum(Array.from({length:j},(_,k)=>mul(C[i][k],conj(C[j][k])))));if(i===j){ok(v.re>0&&Math.abs(v.im)<1e-10,'Непассивная матрица');C[i][j]=z(Math.sqrt(v.re));}else C[i][j]=div(v,C[j][j]);}
 for(const [n,rg] of [['floating',[0,null]],['ideal',[0,0]]])ok(rel(solve(m,100,[[0,0,0],[0,0,0]],rg),m.basis_records[n].currents_rms_A)<.005,'Не воспроизведён независимый эталон');
 ok(s.cases?.length===5&&new Set(s.cases.map(a=>a.case)).size===5,'Неполная серия');
 for(const a of s.cases){const c=CASES[a.case];ok(c&&JSON.stringify(a.shell_links_microohm)===JSON.stringify(c.shell_links_microohm)&&JSON.stringify(a.return_links_microohm)===JSON.stringify(c.return_links_microohm),'Несовпадение схемы');
  checkRecord(a.actual,'prescribed_return',g);const j=a.actual.job.shell_connection;ok(j?.type==='metallic_return'&&j.case===a.case&&j.length_m===100&&JSON.stringify(j.shell_links_microohm)===JSON.stringify(c.shell_links_microohm)&&JSON.stringify(j.return_links_microohm)===JSON.stringify(c.return_links_microohm),'Несовпадение задания');
  const p=predict(m,100,c.shell_links_microohm,c.return_links_microohm),b=a.actual.external_samples_mT;
  ok(rel(p.currents_rms_A,a.actual.currents_rms_A)<.005&&Math.max(...b.map((v,i)=>Math.abs(v-p.external_samples_mT[i])))/Math.max(...b)<.005&&Math.abs(p.section_loss_W_per_m/a.actual.losses_W_per_m.total-1)<.005,'Прямой расчёт не подтверждает отклик');
  ok(finite(a.loop_residual_relative)&&a.loop_residual_relative>=0&&a.loop_residual_relative<.001&&finite(a.link_loss_W)&&Math.abs(a.link_loss_W-p.end_losses_W)<Math.max(1,.005*p.end_losses_W)&&finite(a.power_residual_W)&&Math.abs(a.power_residual_W)<.005*Math.max(1,a.link_loss_W,100*a.actual.losses_W_per_m.total),'Нет баланса прямого расчёта');
 }return s;
}
const NS='http://www.w3.org/2000/svg';function el(doc,p,t,a={},v){const n=doc.createElementNS(NS,t);for(const [k,x] of Object.entries(a))n.setAttribute(k,String(x));if(v!==undefined)n.textContent=v;p.append(n);return n;}
function table(doc,host,headers,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of headers){const th=doc.createElement('th');th.textContent=x;tr.append(th);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function cross(doc,svg,j){
 svg.replaceChildren();const s=.085,X=x=>320+x*s,Y=y=>115-y*s,g=j.geometry,rs=g.shell_outer_diameter_mm/2,t=g.shell_wall_mm,half=g.conductor_width_mm/2,th=g.conductor_profile_thickness_mm,gap=g.conductor_gap_x_mm/2;
 for(let i=0;i<3;i++){const cx=(i-1)*g.phase_pitch_mm;el(doc,svg,'circle',{cx:X(cx),cy:Y(0),r:rs*s,fill:'#7295af','fill-opacity':.1,stroke:'#9bb6c9','stroke-width':Math.max(1,t*s)});
  for(const sx of [-1,1])for(const sy of [-1,1]){const points=[[gap,half],[half,half],[half,gap],[half-th,gap],[half-th,half-th],[gap,half-th]].map(([x,y])=>X(cx+sx*x)+','+Y(sy*y)).join(' ');el(doc,svg,'polygon',{points,fill:'#cba268'});}
  el(doc,svg,'text',{x:X(cx),y:Y(rs)-12,'text-anchor':'middle',fill:'#d6e7f2','font-size':12},'ABC'[i]);
 }
 const p=j.return_path;el(doc,svg,'circle',{cx:X(p.center_mm[0]),cy:Y(p.center_mm[1]),r:p.radius_mm*s,fill:'#e9a469',stroke:'#e9a469','data-return':'G'});el(doc,svg,'path',{d:'M'+X(0)+' '+Y(-2200)+' h65',stroke:'#e9a469'});el(doc,svg,'text',{x:X(0)+70,y:Y(-2200)+4,fill:'#d6e7f2','font-size':12},'G · Ø 50 мм');
}
function diagram(doc,svg,p,ground){
 svg.replaceChildren();const ys=[45,95,145,195],txt=(x,y,v)=>el(doc,svg,'text',{x,y,fill:'#d6e7f2','text-anchor':'middle','font-size':12},v);
 for(const x of [65,575])el(doc,svg,'line',{x1:x,x2:x,y1:25,y2:215,stroke:'#8ea9bb','stroke-width':2});
 ys.forEach((y,i)=>{const color=['#e5b86a','#72c6a4','#82bdf1','#cf9869'][i];el(doc,svg,'line',{x1:100,x2:540,y1:y,y2:y,stroke:color,'stroke-width':4});txt(30,y+4,'ABCG'[i]);txt(320,y-9,fmt(mag(p.currents_rms_A[i])/1000,3)+' кА');for(const [k,x,x2] of [[0,65,100],[1,575,540]]){if(i===3&&ground[k]===null){el(doc,svg,'circle',{cx:x2,cy:y,r:4,fill:'#0b1420',stroke:color});}else{el(doc,svg,'line',{x1:x,x2:x2,y1:y,y2:y,stroke:color,'stroke-width':2});el(doc,svg,'rect',{x:(x+x2)/2-8,y:y-6,width:16,height:12,fill:'#20384b',stroke:color,'data-end':k,'data-branch':i});}}});txt(65,237,'Начало');txt(575,237,'Конец');
}
function field(doc,svg,series){
 svg.replaceChildren();const W=800,H=300,L=72,R=24,T=20,B=45,top=Math.max(1e-9,...series.flat())*1.08,X=i=>L+(W-L-R)*i/23,Y=v=>T+(H-T-B)*(1-v/top),txt=(x,y,v,a='middle')=>el(doc,svg,'text',{x,y,fill:'#bcd1df','font-size':11,'text-anchor':a},v);
 for(let k=0;k<=4;k++){const v=top*k/4;el(doc,svg,'line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:'#345069'});txt(L-7,Y(v)+4,fmt(v,2),'end');}
 for(let i=0;i<24;i++)if(i%4===0||i===23)txt(X(i),H-B+20,i*15+'°');txt(6,15,'мкТл','start');txt((L+W-R)/2,H-7,'Угол сечения');
 series.forEach((s,k)=>{const color=['#82bdf1','#e5b86a'][k];el(doc,svg,'polyline',{points:s.map((v,i)=>X(i)+','+Y(v)).join(' '),fill:'none',stroke:color,'stroke-width':2});s.forEach((v,i)=>{const c=el(doc,svg,'circle',{cx:X(i),cy:Y(v),r:3,fill:color,'data-series':k,'data-point':i,'data-value':v});el(doc,c,'title',{},i*15+'°: '+fmt(v)+' мкТл');});});
}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/metallic-return/',get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'нет опубликованного архива');return r.json();};
 const ix=Archive.select(await get(prefix+'index.json'),'metallic-return');ok(ix.schema==='ipb-metallic-return-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');
 const s=validate(await get(prefix+ix.path));ok(Archive.matches(ix,s.provenance),'Несовпадение происхождения');
 const model=s.model,maxB=(p,k=0)=>Math.max(...p.external_samples_mT.slice(24*k,24*(k+1)))*1000;cross(doc,$('returnSection'),model.basis_records.zero.job);
 const read=()=>({L:Number($('returnLength').value||NaN),links:[0,1].map(k=>[0,1,2].map(i=>Number($('returnR'+k+'_'+i).value||NaN))),ground:[0,1].map(k=>$('returnClosed'+k).checked?Number($('returnR'+k+'_3').value||NaN):null)});
 function render(){
  const {L,links,ground}=read();for(const k of [0,1])$('returnR'+k+'_3').disabled=ground[k]===null;
  if(!finite(L)||L<1||L>1000||[...links.flat(),...ground.filter(v=>v!==null)].some(r=>!finite(r)||r<0||r>10000)){$('returnResults').hidden=true;$('returnDiagram').replaceChildren();$('returnError').textContent='Допустимы L 1–1000 м, сопротивления 0–10000 мкОм.';return;}
  const p=predict(model,L,links,ground),b=predict(model,L,links,[null,null]);$('returnError').textContent=L<=10?'Короткий участок: торцевые 3D-эффекты могут быть существенны.':'';
  diagram(doc,$('returnDiagram'),p,ground);const m=$('returnMetrics');m.replaceChildren();
  for(const [label,v] of [['Ток G, А',fmt(mag(p.currents_rms_A[3]),3)],['Макс. ток оболочки, кА',fmt(Math.max(...p.currents_rms_A.slice(0,3).map(mag))/1000)],['Bмакс на 3 м, мкТл',fmt(maxB(p))],['Погонные потери металла, Вт/м',fmt(p.section_loss_W_per_m)],['Потери всех связей, кВт',fmt(p.end_losses_W/1000)],['Полные потери участка, кВт',fmt(p.total_losses_W/1000)]]){const a=doc.createElement('div');a.className='metric';a.textContent=label;const b=doc.createElement('strong');b.textContent=v;a.append(b);m.append(a);}
  table(doc,$('returnCurrents'),['Ветвь','Re I, А','Im I, А','|I|, А'],p.currents_rms_A.map((v,i)=>['ABCG'[i],fmt(v.re),fmt(v.im),fmt(mag(v))]));
  table(doc,$('returnLinks'),['Ветвь / конец','R, мкОм','Потери, Вт'],[0,1].flatMap(k=>[...links[k],ground[k]].map((r,i)=>['ABCG'[i]+' / '+(k?'конец':'начало'),r===null?'Разомкнуто':fmt(r),fmt(p.link_losses_W[k][i])])));
  const n=Number($('returnRadius').value)-3;field(doc,$('returnField'),[p,b].map(q=>q.external_samples_mT.slice(n*24,n*24+24).map(v=>1000*v)));
  $('returnResults').hidden=false;
 }
 function set(name){const c=CASES[name];$('returnLength').value=100;for(let k=0;k<2;k++){for(let i=0;i<3;i++)$('returnR'+k+'_'+i).value=c.shell_links_microohm[k][i];$('returnClosed'+k).checked=c.return_links_microohm[k]!==null;$('returnR'+k+'_3').value=c.return_links_microohm[k]??0;}$('returnPreset').value=name;render();}
 $('returnPreset').onchange=()=>{if(CASES[$('returnPreset').value])set($('returnPreset').value);};
 for(const k of ['returnLength',...Array.from({length:2},(_,k)=>['returnClosed'+k,...Array.from({length:4},(_,i)=>'returnR'+k+'_'+i)]).flat()])$(k).oninput=()=>{$('returnPreset').value='custom';render();};
 $('returnRadius').onchange=render;
 table(doc,$('returnDirect'),['Постановка','|IG|, А','B 3 м, мкТл','Потери шины, Вт/м','Потери связей, кВт'],s.cases.map(a=>[LABELS[a.case],fmt(mag(a.actual.currents_rms_A[3])),fmt(maxB(a.actual)),fmt(a.actual.losses_W_per_m.return),fmt(a.link_loss_W/1000)]));
 table(doc,$('returnChecks'),['Показатель','Значение'],[['Невязка взаимности, %',fmt(100*model.reciprocity_residual,9)],['Эталон общей цепи четырёх ветвей, %',fmt(100*model.ideal_current_relative_error,9)],['Эталон разомкнутой G, %',fmt(100*model.floating_current_relative_error,9)],['Макс. невязка поля / максимум, %',fmt(100*Math.max(...s.cases.map(a=>a.field_error_over_peak)),9)],['Макс. невязка потерь, %',fmt(100*Math.max(...s.cases.map(a=>a.section_loss_error)),9)],['Макс. невязка контуров, %',fmt(100*Math.max(...s.cases.map(a=>a.loop_residual_relative)),9)]]);
 $('returnRun').href=Archive.sourceURL(ix);$('returnReport').href=prefix+Archive.report(ix);
 $('returnStatus').textContent='Опубликован проверенный комплексный отклик: 6 базисных и эталонных постановок, 5 независимых прямых расчётов FEMM. Геометрия шины фиксирована.';$('returnContent').hidden=false;set('one_point');return s;
}
return {CASES,solve,predict,validate,mount};
});
