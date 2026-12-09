/* Longitudinal floating bonding network, using verified complex FEMM basis. */
(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./shell_length_ui.js'):root.IPBShellLength,typeof module==='object'&&module.exports?require('./shell_connection_ui.js'):root.IPBShellStudy);if(typeof module==='object'&&module.exports)module.exports=api;root.IPBIntermediate=api;})(globalThis,function(length,baseUI){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const PRESETS={
 no_middle:{lengths_m:[100],links_microohm:[[10,1000,10],[10,10,10]]},
 symmetric:{lengths_m:[50,50],links_microohm:[[10,10,10],[10,10,10],[10,10,10]]},
 ideal_middle:{lengths_m:[50,50],links_microohm:[[10,1000,10],[0,0,0],[10,10,10]]},
 finite_middle:{lengths_m:[50,50],links_microohm:[[10,1000,10],[1000,1000,1000],[10,10,10]]},
 off_center:{lengths_m:[20,80],links_microohm:[[200,10,10],[10,10,10],[10,10,10]]}
};
const NAMES=['isolated','basis_a','basis_b'],COLORS=['#e5b86a','#72c6a4','#82bdf1'],finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(x,m)=>{if(!x)throw Error(m);};
const z=(re=0,im=0)=>({re,im}),add=(a,b)=>z(a.re+b.re,a.im+b.im),neg=a=>z(-a.re,-a.im),sub=(a,b)=>add(a,neg(b)),scale=(a,k)=>z(a.re*k,a.im*k),conj=a=>z(a.re,-a.im),mul=(a,b)=>z(a.re*b.re-a.im*b.im,a.re*b.im+a.im*b.re),mag=a=>Math.hypot(a.re,a.im),div=(a,b)=>{const d=mag(b)**2;ok(d>0&&finite(d),'Вырожденная матрица');return scale(mul(a,conj(b)),1/d);};
const sum=v=>v.reduce(add,z()),norm=v=>Math.hypot(...v.map(mag)),loops=v=>[sub(v[0],v[2]),sub(v[1],v[2])],fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
const sn=v=>v.reduce((a,b)=>a+b,0),dot=(a,b)=>sum(a.map((x,i)=>mul(x,b[i])));
function parameters(L,R){ok(Array.isArray(L)&&L.length>=1&&L.length<=20&&L.every(x=>finite(x)&&x>0)&&Array.isArray(R)&&R.length===L.length+1&&R.every(v=>Array.isArray(v)&&v.length===3&&v.every(x=>finite(x)&&x>=0)),'Нужны положительные длины и три неотрицательных сопротивления в каждом узле');}
function solve(base,L,R){
 parameters(L,R);const n=L.length,N=n*2,M=base.model.loop_impedance_ohm_per_m,D=base.model.source_loop_voltage_V_per_m;
 const W=R.map(([a,b,c])=>[[1e-6*(a+c),1e-6*c],[1e-6*c,1e-6*(b+c)]]),A=Array.from({length:N},()=>Array.from({length:N},()=>z())),rhs=[];
 for(let s=0;s<n;s++)for(let i=0;i<2;i++){
  rhs.push(scale(D[i],-L[s]));
  for(let j=0;j<2;j++){A[2*s+i][2*s+j]=add(scale(M[i][j],L[s]),z(W[s][i][j]+W[s+1][i][j]));if(s>0)A[2*s+i][2*(s-1)+j]=z(-W[s][i][j]);if(s<n-1)A[2*s+i][2*(s+1)+j]=z(-W[s+1][i][j]);}
 }
 const original=A.map(row=>row.slice()),origRhs=rhs.slice(),aScale=Math.max(...A.flat().map(mag));
 for(let k=0;k<N;k++){
  let p=k;for(let i=k+1;i<N;i++)if(mag(A[i][k])>mag(A[p][k]))p=i;
  ok(mag(A[p][k])>1e-13*aScale,'Вырожденная цепь');
  [A[k],A[p]]=[A[p],A[k]];[rhs[k],rhs[p]]=[rhs[p],rhs[k]];
  for(let i=k+1;i<N;i++){const f=div(A[i][k],A[k][k]);for(let j=k;j<N;j++)A[i][j]=sub(A[i][j],mul(f,A[k][j]));rhs[i]=sub(rhs[i],mul(f,rhs[k]));}
 }
 const x=Array(N);for(let i=N-1;i>=0;i--){let a=rhs[i];for(let j=i+1;j<N;j++)a=sub(a,mul(A[i][j],x[j]));x[i]=div(a,A[i][i]);}
 ok(norm(original.map((row,i)=>sub(dot(row,x),origRhs[i])))<1e-9*Math.max(1,norm(origRhs)),'Не замкнуты контурные уравнения');
 return Array.from({length:n},(_,i)=>[x[2*i],x[2*i+1],neg(add(x[2*i],x[2*i+1]))]);
}
function section(response,I){
 const a=scale(I[0],1/response.basis_A_rms),b=scale(I[1],1/response.basis_A_rms),basis=response.basis;
 const blend=v=>add(v[0],add(mul(a,sub(v[1],v[0])),mul(b,sub(v[2],v[0]))));
 const B=Array.from({length:72},(_,k)=>1000*Math.hypot(...[0,1].map(j=>mag(blend(NAMES.map(n=>basis[n].probe_B_rms_T[k][j]))))));
 const V=Array.from({length:6},(_,k)=>blend(NAMES.map(n=>basis[n].terminal_voltage_rms_V_per_m[k])));
 const main=[0,-120,120].map(a=>z(20000*Math.cos(a*Math.PI/180),20000*Math.sin(a*Math.PI/180)));
 const P=dot(V,[...main,...I].map(conj)).re;ok(P>=0&&B.every(finite),'Некорректный полевой отклик');
 return {shell_current_rms_A:I,external_samples_mT:B,section_loss_W_per_m:P,terminal_voltage_rms_V_per_m:V};
}
function predict(base,response,L,R){
 const I=solve(base,L,R),sections=I.map(v=>section(response,v)),n=L.length;
 const J=R.map((_,k)=>[0,1,2].map(i=>sub(k?I[k-1][i]:z(),k<n?I[k][i]:z())));
 const U=J.map((v,k)=>v.map((j,i)=>scale(j,R[k][i]*1e-6)));
 const P=J.map((v,k)=>v.map((j,i)=>mag(j)**2*R[k][i]*1e-6));
 const link=sn(P.map(sn)),metal=sn(sections.map((s,k)=>s.section_loss_W_per_m*L[k])),V=sections.map(s=>s.terminal_voltage_rms_V_per_m.slice(3));
 const residual=L.map((l,k)=>norm(loops(V[k]).map((v,i)=>sub(scale(v,l),sub(loops(U[k])[i],loops(U[k+1])[i]))))/Math.max(1,l*norm(base.model.source_loop_voltage_V_per_m)));
 const shell=sn(V.map((v,i)=>L[i]*dot(v,I[i].map(conj)).re)),kcl=Math.max(...[...I,...J].map(v=>mag(sum(v))));
 ok(kcl<.3&&Math.max(...residual)<.001&&Math.abs(shell+link)<.005*Math.max(1,link,metal),'Нарушен баланс цепи');
 return {lengths_m:L,links_microohm:R,sections,station_current_rms_A:J,station_link_losses_W:P,station_link_voltage_rms_V:U,link_losses_W:link,metal_losses_W:metal,total_losses_W:link+metal,max_kcl_residual_A:kcl,section_loop_residual_relative:residual,shell_power_balance_residual_W:shell+link};
}
function validate(s,base,response){
 ok(s?.schema==='ipb-intermediate-bonds-study-v1'&&s.base_run_id===base.provenance.workflow_run_id&&s.response_run_id===47174125044&&s.response_commit_sha==='1dc2e89df61401c22efd2711d57e3792ed4204a5'&&s.prior_unequal_run_id===47335831401,'Неверное происхождение серии');
 ok(s.cases?.length===4&&new Set(s.cases.map(a=>a.case)).size===4,'Неполная серия');
 for(const a of s.cases){
  const c=PRESETS[a.case];ok(c&&a.case!=='no_middle'&&JSON.stringify(a.lengths_m)===JSON.stringify(c.lengths_m)&&JSON.stringify(a.links_microohm)===JSON.stringify(c.links_microohm)&&a.direct_sections?.length===2,'Несовпадение постановки');
  const p=predict(base,response,a.lengths_m,a.links_microohm);
  for(let i=0;i<2;i++){const j=a.direct_sections[i].job.shell_connection;ok(j.type==='floating_intermediate_bonds'&&j.case===a.case&&j.section_index===i&&j.section_length_m===a.lengths_m[i]&&JSON.stringify(j.station_links_microohm)===JSON.stringify(a.links_microohm),'Несовпадение задания FEMM');length.compare(p.sections[i],a.direct_sections[i]);}
  const v=a.network;ok(v.station_current_rms_A?.length===3&&v.station_current_rms_A.every((q,k)=>norm(q.map((x,i)=>sub(x,p.station_current_rms_A[k][i])))<.3)&&v.section_loop_residual_relative.every(x=>finite(x)&&x>=0&&x<.001)&&Math.abs(v.link_losses_W-p.link_losses_W)<Math.max(1,.005*p.link_losses_W),'Нет подтверждения баланса всей цепи');
 }return s;
}
const NS='http://www.w3.org/2000/svg';function el(doc,p,t,a={},v){const n=doc.createElementNS(NS,t);for(const [k,x] of Object.entries(a))n.setAttribute(k,String(x));if(v!==undefined)n.textContent=v;p.append(n);return n;}
function table(doc,host,headers,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of headers){const th=doc.createElement('th');th.textContent=x;tr.append(th);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function positions(L){let x=0;return [0,...L.map(l=>(x+=l))];}
function diagram(doc,svg,p){
 svg.replaceChildren();const pos=positions(p.lengths_m),X=x=>60+880*x/pos.at(-1),ys=[73,121,169],max=Math.max(1,...p.station_link_losses_W.flat());
 const txt=(x,y,v,a='middle')=>el(doc,svg,'text',{x,y,fill:'#c6d9e8','font-size':12,'text-anchor':a},v);
 for(let i=0;i<3;i++){el(doc,svg,'line',{x1:60,x2:940,y1:ys[i],y2:ys[i],stroke:COLORS[i],'stroke-width':4});txt(32,ys[i]+4,'ABC'[i]);}
 for(let k=0;k<pos.length;k++){const x=X(pos[k]);el(doc,svg,'line',{x1:x,x2:x,y1:40,y2:194,stroke:'#a0b4c6','stroke-width':2,'stroke-dasharray':'4 3'});for(let i=0;i<3;i++)el(doc,svg,'circle',{cx:x,cy:ys[i],r:8,fill:'rgba(228,140,70,'+(.15+.8*p.station_link_losses_W[k][i]/max)+')',stroke:'#d1a773','data-station':k,'data-phase':i,'data-loss-W':p.station_link_losses_W[k][i]});txt(x,23,'Узел '+k);txt(x,217,fmt(pos[k],2)+' м');txt(x,235,fmt(sn(p.station_link_losses_W[k])/1000,2)+' кВт');}
}
function chart(doc,svg,L,series,unit){
 svg.replaceChildren();const W=640,H=300,left=68,right=20,top=22,bottom=43,pos=positions(L),total=pos.at(-1),max=Math.max(1e-9,...series.flat())*1.08;
 const X=x=>left+(W-left-right)*x/total,Y=v=>top+(H-top-bottom)*(1-v/max),txt=(x,y,v,a='middle')=>el(doc,svg,'text',{x,y,fill:'#bcd1df','font-size':11,'text-anchor':a},v);
 for(let k=0;k<=4;k++){const v=max*k/4;el(doc,svg,'line',{x1:left,x2:W-right,y1:Y(v),y2:Y(v),stroke:'#345069'});txt(left-6,Y(v)+4,fmt(v,2),'end');}
 pos.forEach(x=>{el(doc,svg,'line',{x1:X(x),x2:X(x),y1:top,y2:H-bottom,stroke:'#566d80','stroke-dasharray':'4 4'});});for(let k=0;k<=4;k++)txt(X(total*k/4),H-bottom+16,fmt(total*k/4,1));txt(6,15,unit,'start');txt((left+W-right)/2,H-7,'Координата вдоль участка, м');
 series.forEach((v,k)=>v.forEach((a,i)=>{const x=(pos[i]+pos[i+1])/2;el(doc,svg,'line',{x1:X(pos[i]),x2:X(pos[i+1]),y1:Y(a),y2:Y(a),stroke:COLORS[k],'stroke-width':2.5});const c=el(doc,svg,'circle',{cx:X(x),cy:Y(a),r:3,fill:COLORS[k],'data-series':k,'data-section':i,'data-value':a});el(doc,c,'title',{},'Участок '+(i+1)+': '+fmt(a)+' '+unit);}));
}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'Нет '+url);return r.json();};
 const base=baseUI.validate(await get('./studies/shell-connections/run-47163476667.json')),study=length.validateStudy(await get('./studies/shell-length/run-47174125044.json'),base);
 ok(study.provenance?.workflow_run_id===47174125044&&study.provenance?.source_commit_sha==='1dc2e89df61401c22efd2711d57e3792ed4204a5','Не совпадает архив');
 const response=study.response;
 let n=2;
 const Bmax=(a,k)=>Math.max(...a.external_samples_mT.slice(k*24,(k+1)*24))*1000;
 const input=(id,v,min,max)=>{const a=doc.createElement('input');a.id=id;a.type='number';a.min=min;a.max=max;a.step='any';a.value=v;a.setAttribute('aria-label',id);a.oninput=()=>{$('interPreset').value='custom';render();};return a;};
 function fields(L,R){
  n=L.length;$('interCount').value=String(n);
  function build(host,head,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');head.forEach(v=>{const x=doc.createElement('th');x.textContent=v;tr.append(x);});h.append(tr);t.append(h);const b=doc.createElement('tbody');rows.forEach(row=>{const tr=doc.createElement('tr');row.forEach(v=>{const d=doc.createElement('td');if(typeof v==='string')d.textContent=v;else d.append(v);tr.append(d);});b.append(tr);});t.append(b);host.append(t);}
  build($('interLengths'),['Участок','L, м'],L.map((v,i)=>[String(i+1),input('interL'+i,v,1,1000)]));
  build($('interLinks'),['Узел','A','B','C'],R.map((r,k)=>[String(k),...r.map((v,i)=>input('interR'+k+'_'+i,v,0,10000))]));
 }
 const read=()=>({L:Array.from({length:n},(_,i)=>Number($('interL'+i).value||NaN)),R:Array.from({length:n+1},(_,k)=>Array.from({length:3},(_,i)=>Number($('interR'+k+'_'+i).value||NaN)))});
 function render(){
  const {L,R}=read();
  if(L.some(x=>!finite(x)||x<1||x>1000)||R.flat().some(x=>!finite(x)||x<0||x>10000)){$('interError').textContent='Допустимы длины 1–1000 м на участок и сопротивления 0–10000 мкОм.';$('interResults').hidden=true;$('interDiagram').replaceChildren();return;}
  $('interError').textContent=L.some(x=>x<=10)?'Короткий участок: трёхмерные эффекты вблизи связей могут быть существенными.':'';
  const p=predict(base,response,L,R),pos=positions(L);diagram(doc,$('interDiagram'),p);
  const m=$('interMetrics');m.replaceChildren();for(const [label,v] of [['Полная длина',fmt(pos.at(-1))+' м'],['Макс. ток оболочки',fmt(Math.max(...p.sections.flatMap(s=>s.shell_current_rms_A.map(mag)))/1000)+' кА'],['Макс. B на 3 м',fmt(Math.max(...p.sections.map(s=>Bmax(s,0))))+' мкТл'],['Потери в металле',fmt(p.metal_losses_W/1000)+' кВт'],['Потери всех связей',fmt(p.link_losses_W/1000)+' кВт'],['Полные потери',fmt(p.total_losses_W/1000)+' кВт']]){const a=doc.createElement('div');a.className='metric';a.textContent=label;const b=doc.createElement('strong');b.textContent=v;a.append(b);m.append(a);}
  chart(doc,$('interCurrentPlot'),L,[0,1,2].map(i=>p.sections.map(s=>mag(s.shell_current_rms_A[i])/1000)),'кА');
  chart(doc,$('interFieldPlot'),L,[0,1,2].map(i=>p.sections.map(s=>Bmax(s,i))),'мкТл');
  table(doc,$('interSections'),['Участок, м','IA, кА','IB, кА','IC, кА','B 3 м, мкТл','B 4 м, мкТл','B 5 м, мкТл','Потери металла, кВт'],p.sections.map((s,k)=>[fmt(pos[k])+'–'+fmt(pos[k+1]),...s.shell_current_rms_A.map(i=>fmt(mag(i)/1000)),...([0,1,2].map(i=>fmt(Bmax(s,i)))),fmt(s.section_loss_W_per_m*L[k]/1000)]));
  table(doc,$('interStations'),['Узел / фаза','Координата, м','R, мкОм','Re j, кА','Im j, кА','|j|, кА','Потери, кВт'],p.station_current_rms_A.flatMap((v,k)=>v.map((j,i)=>[k+' / '+'ABC'[i],fmt(pos[k]),fmt(R[k][i]),fmt(j.re/1000),fmt(j.im/1000),fmt(mag(j)/1000),fmt(p.station_link_losses_W[k][i]/1000)])));
  $('interResults').hidden=false;
 }
 function set(name){const c=PRESETS[name];fields(c.lengths_m,c.links_microohm);$('interPreset').value=name;render();}
 $('interPreset').onchange=()=>{if(PRESETS[$('interPreset').value])set($('interPreset').value);};
 $('interCount').onchange=()=>{const {L,R}=read(),k=Number($('interCount').value),total=L.every(x=>finite(x)&&x>=1&&x<=1000)?sn(L):100;
  const l=Math.min(1000,Math.max(1,total/k)),edge=v=>v.every(x=>finite(x)&&x>=0&&x<=10000)?v:[10,10,10];
  fields(Array(k).fill(l),[edge(R[0]),...Array.from({length:k-1},()=>[10,10,10]),edge(R.at(-1))]);$('interPreset').value='custom';render();};
 $('interStatus').textContent='Расчёт по ранее проверенному комплексному отклику FEMM; промежуточные связи — совместное решение продольных цепей.';
 $('interVerification').textContent='Прямые проверки новой схемы ещё не опубликованы. Токи и поле получены из базовых решений FEMM, а не из новых независимых полевых расчётов.';
 $('interContent').hidden=false;set('ideal_middle');
 try{const prefix='./studies/shell-intermediate/',r=await fetcher(prefix+'index.json',{cache:'no-store'});if(!r.ok)return;const ix=Archive.select(await r.json(),'shell-intermediate');ok(ix.schema==='ipb-intermediate-bonds-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');const s=validate(await get(prefix+ix.path),base,response);ok(Archive.matches(ix,s.provenance),'Несовпадение происхождения');
 table(doc,$('interChecks'),['Постановка','Участок','Поле / максимум, %','Погонные потери, %','Невязка контура, %'],s.cases.flatMap(a=>{const p=predict(base,response,a.lengths_m,a.links_microohm);return a.direct_sections.map((v,i)=>{const e=length.compare(p.sections[i],v);return [a.case,i+1,fmt(100*e.field_error_over_peak,9),fmt(100*e.section_loss_relative_error,9),fmt(100*a.network.section_loop_residual_relative[i],9)];});}));
 $('interVerification').textContent='Восемь прямых расчётов FEMM проверили четыре схемы по два участка. Проверены также токи в промежуточных связях, напряжения контуров и баланс мощности. Более сложные цепи используют ту же модель; это не отдельная полевая валидация всех возможных схем.';
 $('interRun').href=Archive.sourceURL(ix);$('interRun').hidden=false;$('interReport').href=prefix+Archive.report(ix);$('interReport').hidden=false;
 }catch(e){$('interVerification').textContent='Новая проверочная серия не принята: '+e.message+'. Используется исходный комплексный отклик.';}
}
return {PRESETS,solve,predict,validate,mount};
});
