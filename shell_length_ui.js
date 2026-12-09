/* Physical length in the validated uniform-section shell circuit. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBShellLength=api;})(globalThis,function(){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const NAMES=['isolated','basis_a','basis_b'],LENGTHS=[8,25,50,100,200,300],COLORS=['#e5b86a','#72c6a4','#82bdf1'];
const finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(x,m)=>{if(!x)throw Error(m);};
const z=(re=0,im=0)=>({re,im}),valid=x=>x&&finite(x.re)&&finite(x.im);
const add=(a,b)=>z(a.re+b.re,a.im+b.im),neg=a=>z(-a.re,-a.im),sub=(a,b)=>add(a,neg(b)),scale=(a,k)=>z(a.re*k,a.im*k),conj=a=>z(a.re,-a.im),mul=(a,b)=>z(a.re*b.re-a.im*b.im,a.re*b.im+a.im*b.re),mag=a=>Math.hypot(a.re,a.im),div=(a,b)=>{const d=b.re*b.re+b.im*b.im;ok(d>0&&finite(d),'Вырожденная матрица');return scale(mul(a,conj(b)),1/d);};
const sum=v=>v.reduce(add,z()),norm=v=>Math.hypot(...v.map(mag)),fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
function solve(model,L,R){
 ok(finite(L)&&L>0&&finite(R)&&R>=0,'Введите положительную длину и неотрицательное сопротивление');
 const M=model.loop_impedance_ohm_per_m,D=model.source_loop_voltage_V_per_m,r=R/1000;
 ok(M?.length===2&&M.every(q=>q?.length===2&&q.every(valid))&&D?.length===2&&D.every(valid),'Неверная матрица импедансов');
 const a=add(scale(M[0][0],L),z(2*r)),b=add(scale(M[0][1],L),z(r)),c=add(scale(M[1][0],L),z(r)),d=add(scale(M[1][1],L),z(2*r)),f=scale(D[0],-L),g=scale(D[1],-L),det=sub(mul(a,d),mul(b,c)),i=div(sub(mul(f,d),mul(b,g)),det),j=div(sub(mul(a,g),mul(f,c)),det);
 return [i,j,neg(add(i,j))];
}
function predict(base,L,R,response=null){
 const I=solve(base.model,L,R),end=R/1000*I.reduce((p,q)=>p+mag(q)**2,0),result={shell_current_rms_A:I,end_losses_W:end};
 if(!response)return result;
 const basis=response.basis,A=I[0],B=I[1],q=scale(A,1/response.basis_A_rms),r=scale(B,1/response.basis_A_rms);
 const blend=arr=>add(arr[0],add(mul(q,sub(arr[1],arr[0])),mul(r,sub(arr[2],arr[0]))));
 const samples=Array.from({length:72},(_,k)=>1000*Math.hypot(...[0,1].map(j=>mag(blend(NAMES.map(n=>basis[n].probe_B_rms_T[k][j]))))));
 const V=Array.from({length:6},(_,k)=>blend(NAMES.map(n=>basis[n].terminal_voltage_rms_V_per_m[k])));
 const main=[0,-120,120].map(a=>z(20000*Math.cos(a*Math.PI/180),20000*Math.sin(a*Math.PI/180)));
 const P=V.reduce((p,v,k)=>p+mul(v,conj([...main,...I][k])).re,0);
 ok(P>=0&&samples.every(finite),'Некорректная активная мощность');
 return {...result,external_samples_mT:samples,section_loss_W_per_m:P,total_losses_W:L*P+end};
}
function compare(pred,a){
 const f=a.external_samples_mT;
 ok(f?.length===72&&f.every(x=>finite(x)&&x>=0)&&Math.max(...f)>0,'Нет прямых данных поля');
 const field=Math.max(...f.map((x,k)=>Math.abs(x-pred.external_samples_mT[k])))/Math.max(...f);
 const loss=Math.abs(pred.section_loss_W_per_m/a.losses_W_per_m.total-1);
 const I=a.shell_current_rms_A;ok(I?.length===3&&I.every(valid),'Нет прямых токов');
 const current=norm(I.map((i,k)=>sub(i,pred.shell_current_rms_A[k])))/Math.max(1,norm(I));
 ok(field<.005&&loss<.005&&current<.005,'Прямые расчёты не подтверждают модель отклика');
 return {field_error_over_peak:field,section_loss_relative_error:loss,shell_current_relative_error:current};
}
function validateStudy(s,base){
 ok(s?.schema==='ipb-shell-length-study-v1'&&s.base_run_id===base.provenance.workflow_run_id&&s.base_commit_sha===base.provenance.source_commit_sha,'Не совпадает исходная полевая серия');
 const r=s.response;ok(r?.schema==='ipb-shell-linear-response-v1'&&r.base_run_id===s.base_run_id&&r.base_commit_sha===s.base_commit_sha&&r.basis_A_rms===base.model.basis_A_rms,'Неверный отклик FEMM');
 if(r.initial_source_provenance){const p=Archive.source(r.initial_source_provenance),a=r.initial_artifact_selection;ok(p.source_provenance_version===2&&p.source_workflow==='IPB finite end resistance study'&&p.repository==='trashchenkov/ipb-studio'&&a?.schema==='ipb-workflow-artifact-selection-v1'&&a.run_id===Archive.runId(p)&&a.run_attempt===Archive.attempt(p)&&a.source_commit_sha===p.source_commit_sha&&a.artifacts?.length&&a.artifacts.every(v=>Number.isSafeInteger(v.id)&&v.id>0&&/^sha256:[a-f0-9]{64}$/.test(v.digest)&&v.run_attempt===Archive.attempt(p)),'Неверная исходная попытка комплексного базиса');}
 for(const n of NAMES){const b=r.basis[n];ok(b?.probe_B_rms_T?.length===72&&b.probe_B_rms_T.every(v=>v?.length===2&&v.every(valid))&&b.terminal_voltage_rms_V_per_m?.length===6&&b.terminal_voltage_rms_V_per_m.every(valid),'Нет комплексных базисных полей');}
 for(const a of base.cases)compare(predict(base,base.model.length_m,a.resistance_mohm_per_shell,r),a);
 const expected=[8,50,300].flatMap(L=>[1,10].map(R=>'l'+L+'-r'+R));
 ok(s.cases?.length===6&&new Set(s.cases.map(a=>a.case)).size===6,'Неполная проверочная серия');
 for(const a of s.cases){ok(expected.includes(a.case)&&a.case==='l'+a.length_m+'-r'+a.resistance_mohm_per_shell&&finite(a.loop_residual_relative)&&a.loop_residual_relative>=0&&a.loop_residual_relative<.001,'Неверная проверочная постановка');
  const j=a.actual.job;ok(j.shell_connection?.physical_length_m===a.length_m&&j.shell_connection.end_resistance_mohm_per_shell===a.resistance_mohm_per_shell&&j.shell_connection.basis_run_id===s.base_run_id&&j.geometry.display_length_m===8,'Перепутаны расчётная и отображаемая длины');
  compare(predict(base,a.length_m,a.resistance_mohm_per_shell,r),a.actual);
 }return s;
}
const NS='http://www.w3.org/2000/svg';
function el(doc,p,t,a={},v){const n=doc.createElementNS(NS,t);for(const [k,x] of Object.entries(a))n.setAttribute(k,String(x));if(v!==undefined)n.textContent=v;p.append(n);return n;}
function table(doc,host,headers,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of headers){const th=doc.createElement('th');th.textContent=x;tr.append(th);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function chart(doc,svg,lengths,series,unit){
 svg.replaceChildren();const W=640,H=300,L=68,R=20,T=22,B=42,hi=Math.max(...lengths),max=Math.max(1e-10,...series.flat())*1.08,X=x=>L+(W-L-R)*x/hi,Y=y=>T+(H-T-B)*(1-y/max);
 const txt=(x,y,v,a='middle')=>el(doc,svg,'text',{x,y,fill:'#bcd1df','font-size':11,'text-anchor':a},v);
 for(let i=0;i<=4;i++){const v=max*i/4;el(doc,svg,'line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:'#345069'});txt(L-6,Y(v)+4,fmt(v,2),'end');}
 for(const x of [0,...[50,100,200,300,500,750,1000].filter(v=>v<hi),hi])txt(X(x),H-B+16,fmt(x,1));txt(7,15,unit,'start');txt((L+W-R)/2,H-7,'L, м');
 series.forEach((s,k)=>{el(doc,svg,'polyline',{points:s.map((v,i)=>X(lengths[i])+','+Y(v)).join(' '),fill:'none',stroke:COLORS[k],'stroke-width':2});s.forEach((v,i)=>{const c=el(doc,svg,'circle',{cx:X(lengths[i]),cy:Y(v),r:3.2,fill:COLORS[k],'data-series':k,'data-length':lengths[i],'data-value':v});el(doc,c,'title',{},'L='+lengths[i]+' м: '+fmt(v)+' '+unit);});});
}
async function mount(doc,base,fetcher=fetch){
 const $=id=>doc.getElementById(id),prefix='./studies/shell-length/';
 let study=null;
 function render(){
  const L=Number($('physicalLength').value),R=Number($('physicalResistance').value);
  if(!$('physicalLength').value||!$('physicalResistance').value||!finite(L)||!finite(R)||L<1||L>1000||R<0||R>1000){$('shellLengthContent').hidden=true;$('shellLengthStatus').textContent='Допустимая область ввода: L от 1 до 1000 м, R от 0 до 1000 мОм.';return;}
  const response=study?.response||null,p=predict(base,L,R,response),m=$('shellLengthMetrics');m.replaceChildren();
  const cards=[['Макс. ток оболочки',fmt(Math.max(...p.shell_current_rms_A.map(mag))/1000)+' кА'],['Потери в связях',fmt(p.end_losses_W/1000)+' кВт'],['Отношение R/L',fmt(R/L,6)+' мОм/м']];
  if(response)cards.push(['Погонные потери металла',fmt(p.section_loss_W_per_m)+' Вт/м'],['Полные потери участка',fmt(p.total_losses_W/1000)+' кВт'],['Bмакс на 3 м',fmt(Math.max(...p.external_samples_mT.slice(0,24))*1000)+' мкТл']);
  for(const [label,value] of cards){const a=doc.createElement('div');a.className='metric';a.textContent=label;const b=doc.createElement('strong');b.textContent=value;a.append(b);m.append(a);}
  table(doc,$('shellLengthPhasors'),['Фаза','Re I, кА','Im I, кА','|I|, кА'],p.shell_current_rms_A.map((q,i)=>['ABC'[i],fmt(q.re/1000),fmt(q.im/1000),fmt(mag(q)/1000)]));
  const lengths=[...new Set([...LENGTHS,L])].sort((a,b)=>a-b),pred=lengths.map(l=>predict(base,l,R,response));
  chart(doc,$('shellLengthCurrentPlot'),lengths,[0,1,2].map(i=>pred.map(q=>mag(q.shell_current_rms_A[i])/1000)),'кА');
  $('shellLengthFieldPanel').hidden=!response;
  if(response)chart(doc,$('shellLengthFieldPlot'),lengths,[0,1,2].map(i=>pred.map(q=>Math.max(...q.external_samples_mT.slice(i*24,(i+1)*24))*1000)),'мкТл');
  const rows=pred.map((q,i)=>[fmt(lengths[i],3),fmt(Math.max(...q.shell_current_rms_A.map(mag))/1000),fmt(q.end_losses_W/1000),...(response?[fmt(Math.max(...q.external_samples_mT.slice(0,24))*1000),fmt(q.total_losses_W/1000)]:[])]);
  table(doc,$('shellLengthTable'),['L, м','Макс. ток, кА','Потери связей, кВт',...(response?['Bмакс 3 м, мкТл','Полные потери, кВт']:[])],rows);
  $('shellLengthMethod').textContent=response?'Токи — решение контурных уравнений. Поле и погонные потери — комплексная суперпозиция проверенных базовых решений FEMM, а не интерполяция модулей и не новый прямой расчёт.':'Токи и потери связей — расчёт по идентифицированной матрице FEMM. Поле и полные потери для произвольной длины будут доступны после независимой проверки комплексного отклика.';
  $('shellLengthStatus').textContent=(response?'Проверенный полевой и цепной отклик.':'Проверенная цепная модель; независимая проверка полевого отклика ещё не опубликована.')+(L<=10?' Внимание: малая длина; торцевые 3D-эффекты не учитываются.':'');
  $('shellLengthContent').hidden=false;
 }
 $('physicalLength').addEventListener('input',render);$('physicalResistance').addEventListener('input',render);render();
 try{
  const x=await fetcher(prefix+'index.json',{cache:'no-store'});if(!x.ok)return {study,render};
  const ix=Archive.select(await x.json(),'shell-length');ok(ix.schema==='ipb-shell-length-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');
  const y=await fetcher(prefix+ix.path,{cache:'no-store'});ok(y.ok,'Полевой отклик отсутствует');const data=await y.json();
  ok(Number.isSafeInteger(data.base_run_id)&&data.base_run_id>0&&/^[0-9a-f]{40}$/.test(data.base_commit_sha),'Неверный численный эталон');
  const baseline=await fetcher('./studies/shell-connections/run-'+data.base_run_id+'.json',{cache:'no-store'});ok(baseline.ok,'Исходный численный эталон отсутствует');
  const baseUI=globalThis.IPBShellStudy||(typeof require==='function'?require('./shell_connection_ui.js'):null);base=baseUI.validate(await baseline.json());study=validateStudy(data,base);
  ok(Archive.matches(ix,study.provenance),'Несовпадение происхождения отклика');
  const error=Math.max(...study.cases.map(a=>compare(predict(base,a.length_m,a.resistance_mohm_per_shell,study.response),a.actual).field_error_over_peak));
  $('shellLengthValidation').textContent='Верификация на 6 новых прямых расчётах и 5 исходных вариантах: максимальная невязка нового поля / максимум эталона '+fmt(error*100,7)+'%. Численный эталон №'+study.base_run_id+'.'+(study.response.initial_source_provenance?' Исходный базис: '+Archive.label(study.response.initial_source_provenance)+'.':'')+' Это проверка внутри двумерной модели, не физическая погрешность установки.';
  $('shellLengthRun').href=Archive.sourceURL(ix);$('shellLengthRun').hidden=false;
  $('shellLengthReport').href=prefix+Archive.report(ix);$('shellLengthReport').hidden=false;render();
 }catch(e){study=null;render();$('shellLengthValidation').textContent='Полевой архив не принят: '+e.message+'. Используется только проверенная цепная часть.';}
 return {study,render};
}
return {solve,predict,compare,validateStudy,mount};
});
