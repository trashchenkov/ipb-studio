/* Independent contact resistances; reuses the verified complex FEMM response. */
(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./shell_length_ui.js'):root.IPBShellLength,typeof module==='object'&&module.exports?require('./shell_connection_ui.js'):root.IPBShellStudy);if(typeof module==='object'&&module.exports)module.exports=api;root.IPBUnequalShell=api;})(globalThis,function(length,baseUI){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const CASES={equal10:[10,10,10,10,10,10],b_start50:[10,50,10,10,10,10],b_start100:[10,100,10,10,10,10],b_start200:[10,200,10,10,10,10],b_start1000:[10,1000,10,10,10,10],b_end200:[10,10,10,10,200,10],a_start200:[200,10,10,10,10,10],c_start200:[10,10,200,10,10,10]};
const CONTACTS=['A_start','B_start','C_start','A_end','B_end','C_end'],LABELS=['A · начало','B · начало','C · начало','A · конец','B · конец','C · конец'];
const finite=x=>typeof x==='number'&&Number.isFinite(x),ok=(x,m)=>{if(!x)throw Error(m);},mag=z=>Math.hypot(z.re,z.im),fmt=(x,d=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:d}):'—';
function predict(base,response,L,values){
 ok(finite(L)&&L>0&&Array.isArray(values)&&values.length===6&&values.every(r=>finite(r)&&r>=0),'Требуются положительная длина и шесть неотрицательных сопротивлений');
 const r=[0,1,2].map(i=>(values[i]+values[i+3])*1e-6),extra=[[r[0]+r[2],r[2]],[r[2],r[1]+r[2]]];
 const adjusted={...base,model:{...base.model,loop_impedance_ohm_per_m:base.model.loop_impedance_ohm_per_m.map((row,i)=>row.map((q,j)=>({re:q.re+extra[i][j]/L,im:q.im})))}};
 // Effective impedance changes the shell currents only; the original FEMM
 // response calculates the actual B and terminal voltages. R=0 here avoids
 // counting the projected end resistance twice.
 const p=length.predict(adjusted,L,0,response),losses=values.map((r,i)=>r*1e-6*mag(p.shell_current_rms_A[i%3])**2),end=losses.reduce((a,b)=>a+b,0);
 return {...p,link_losses_W:losses,end_losses_W:end,total_losses_W:L*p.section_loss_W_per_m+end};
}
function validate(s,base,response){
 ok(s?.schema==='ipb-unequal-end-resistance-study-v1'&&s.base_run_id===base.provenance.workflow_run_id&&s.response_run_id===47174125044&&s.response_commit_sha==='1dc2e89df61401c22efd2711d57e3792ed4204a5'&&s.length_m===100&&JSON.stringify(s.contact_order)===JSON.stringify(CONTACTS),'Неверная проверочная серия');
 ok(s.cases?.length===8&&new Set(s.cases.map(x=>x.case)).size===8,'Неполная серия');
 for(const a of s.cases){
  const v=CASES[a.case];ok(v&&a.length_m===100&&JSON.stringify(a.contact_resistances_microohm)===JSON.stringify(v),'Несовпадение параметров');
  const j=a.actual.job.shell_connection;ok(j.type==='floating_unequal_end_resistances'&&j.physical_length_m===100&&JSON.stringify(j.contact_resistances_microohm)===JSON.stringify(v)&&JSON.stringify(j.contact_order)===JSON.stringify(CONTACTS),'Несовпадение задания FEMM');
  length.compare(predict(base,response,100,v),a.actual);
  const losses=v.map((r,i)=>r*1e-6*mag(a.actual.shell_current_rms_A[i%3])**2);
  ok(a.link_losses_W?.length===6&&losses.every((p,i)=>Math.abs(p-a.link_losses_W[i])<.01)&&finite(a.loop_residual_relative)&&a.loop_residual_relative>=0&&a.loop_residual_relative<.001,'Неверные потери или баланс напряжений');
 }return s;
}
const NS='http://www.w3.org/2000/svg';
function el(doc,p,t,a={},v){const n=doc.createElementNS(NS,t);for(const [k,x] of Object.entries(a))n.setAttribute(k,String(x));if(v!==undefined)n.textContent=v;p.append(n);return n;}
function table(doc,host,headers,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of headers){const th=doc.createElement('th');th.textContent=x;tr.append(th);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function diagram(doc,svg,p,values){
 svg.replaceChildren();const xs=[85,260,435],max=Math.max(1,...p.link_losses_W);
 const txt=(x,y,v,size=11)=>el(doc,svg,'text',{x,y,fill:'#d6e7f2','font-size':size,'text-anchor':'middle'},v);
 el(doc,svg,'path',{d:'M85 35 H435 M85 285 H435',stroke:'#9aafc0','stroke-width':2,fill:'none'});txt(260,20,'Общий узел начала',12);txt(260,305,'Общий узел конца',12);
 xs.forEach((x,i)=>{
  el(doc,svg,'path',{d:'M'+x+' 35 V285',stroke:'#9aafc0','stroke-width':2});
  el(doc,svg,'rect',{x:x-25,y:127,width:50,height:60,rx:4,fill:'#243e52',stroke:'#a2b8ca'});txt(x,149,'ABC'[i],15);txt(x,170,fmt(mag(p.shell_current_rms_A[i])/1000,2)+' кА');
  for(const [idx,y] of [[i,54],[i+3,208]]){const ratio=p.link_losses_W[idx]/max;
   el(doc,svg,'rect',{x:x-21,y,width:42,height:43,rx:3,fill:'rgba(228,140,70,'+(.15+.8*ratio)+')',stroke:'#d1a773','data-contact':idx,'data-loss-W':p.link_losses_W[idx]});
   txt(x,y+16,fmt(values[idx],1)+' мкОм',10);txt(x,y+32,fmt(p.link_losses_W[idx]/1000,2)+' кВт',10);
  }
 });
}
function field(doc,svg,series){
 svg.replaceChildren();const W=800,H=300,L=72,R=24,T=20,B=45,pW=W-L-R,pH=H-T-B,top=Math.max(1e-9,...series.flat())*1.08;
 const X=i=>L+pW*i/23,Y=v=>T+pH*(1-v/top),txt=(x,y,v,a='middle')=>el(doc,svg,'text',{x,y,fill:'#bcd1df','font-size':11,'text-anchor':a},v);
 for(let k=0;k<=4;k++){const v=top*k/4;el(doc,svg,'line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:'#345069'});txt(L-7,Y(v)+4,fmt(v,2),'end');}
 for(let i=0;i<24;i++)if(i%4===0||i===23)txt(X(i),H-B+20,i*15+'°');txt(6,15,'мкТл','start');txt((L+W-R)/2,H-7,'Угол сечения');
 series.forEach((s,k)=>{const color=['#82bdf1','#e5b86a'][k];el(doc,svg,'polyline',{points:s.map((v,i)=>X(i)+','+Y(v)).join(' '),fill:'none',stroke:color,'stroke-width':2});s.forEach((v,i)=>{const c=el(doc,svg,'circle',{cx:X(i),cy:Y(v),r:3,fill:color,'data-series':k,'data-point':i,'data-value':v});el(doc,c,'title',{},i*15+'°: '+fmt(v)+' мкТл');});});
}
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'Нет '+url);return r.json();};
 const base=baseUI.validate(await get('./studies/shell-connections/run-47163476667.json'));
 const study=length.validateStudy(await get('./studies/shell-length/run-47174125044.json'),base);
 ok(study.provenance?.workflow_run_id===47174125044&&study.provenance?.source_commit_sha==='1dc2e89df61401c22efd2711d57e3792ed4204a5','Не совпадает архив отклика');
 const response=study.response,read=()=>Array.from({length:6},(_,i)=>Number($('link'+i).value));
 function render(){
  const L=Number($('unequalLength').value),v=read();
  if(!$('unequalLength').value||!finite(L)||L<1||L>1000||v.some((r,i)=>!$('link'+i).value||!finite(r)||r<0||r>10000)){$('unequalError').textContent='Введите L от 1 до 1000 м, каждое сопротивление от 0 до 10000 мкОм.';$('unequalResults').hidden=true;$('unequalDiagram').replaceChildren();return;}
  $('unequalError').textContent=L<=10?'Малая длина: торцевые 3D-эффекты не учитываются.':'';
  const p=predict(base,response,L,v),b=predict(base,response,L,CASES.equal10);
  diagram(doc,$('unequalDiagram'),p,v);const metrics=$('unequalMetrics');metrics.replaceChildren();
  for(const [label,value] of [['Макс. ток оболочки',fmt(Math.max(...p.shell_current_rms_A.map(mag))/1000)+' кА'],['Потери всех связей',fmt(p.end_losses_W/1000)+' кВт'],['Макс. потери связи',fmt(Math.max(...p.link_losses_W)/1000)+' кВт'],['Погонные потери металла',fmt(p.section_loss_W_per_m)+' Вт/м'],['Суммарные потери участка',fmt(p.total_losses_W/1000)+' кВт'],['Bмакс на 3 м',fmt(Math.max(...p.external_samples_mT.slice(0,24))*1000)+' мкТл']]){
   const d=doc.createElement('div');d.className='metric';d.textContent=label;const t=doc.createElement('strong');t.textContent=value;d.append(t);metrics.append(d);
  }
  table(doc,$('unequalCurrents'),['Фаза','Re I, кА','Im I, кА','|I|, кА','Сумма R, мкОм'],p.shell_current_rms_A.map((z,i)=>['ABC'[i],fmt(z.re/1000),fmt(z.im/1000),fmt(mag(z)/1000),fmt(v[i]+v[i+3])]));
  table(doc,$('unequalLosses'),['Связь','R, мкОм','Потери, кВт'],v.map((r,i)=>[LABELS[i],fmt(r),fmt(p.link_losses_W[i]/1000)]));
  const offset=(Number($('unequalRadius').value)-3)*24;field(doc,$('unequalField'),[p,b].map(q=>q.external_samples_mT.slice(offset,offset+24).map(x=>1000*x)));
  $('unequalResults').hidden=false;
 }
 function set(v){v.forEach((r,i)=>$('link'+i).value=r);render();}
 $('unequalPreset').value='equal10';$('unequalPreset').onchange=()=>{const v=CASES[$('unequalPreset').value];if(v)set(v);};
 $('unequalReset').onclick=()=>{$('unequalPreset').value='equal10';set(CASES.equal10);};
 $('unequalSwap').onclick=()=>{const v=read();$('unequalPreset').value='custom';set(v.slice(3).concat(v.slice(0,3)));};
 for(let i=0;i<6;i++)$('link'+i).oninput=()=>{$('unequalPreset').value='custom';render();};
 $('unequalLength').oninput=render;$('unequalRadius').onchange=render;
 $('unequalStatus').textContent='Комплексный отклик исходной серии проверен; несимметричная постановка рассчитывается по обобщённым контурным уравнениям.';
 $('unequalVerification').textContent='Новые прямые расчёты с неодинаковыми сопротивлениями ещё не опубликованы. Ниже будут показаны невязки их сравнения с моделью.';
 $('unequalContent').hidden=false;render();
 try{
  const prefix='./studies/shell-unequal/',r=await fetcher(prefix+'index.json',{cache:'no-store'});if(!r.ok)return;
  const ix=Archive.select(await r.json(),'shell-unequal');ok(ix.schema==='ipb-unequal-end-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');
  const verified=validate(await get(prefix+ix.path),base,response);
  ok(Archive.matches(ix,verified.provenance),'Несовпадение происхождения');
  const check=verified.cases.map(a=>{const e=length.compare(predict(base,response,a.length_m,a.contact_resistances_microohm),a.actual);return [a.case,fmt(100*e.field_error_over_peak,9),fmt(100*e.section_loss_relative_error,9),fmt(100*a.loop_residual_relative,9)];});
  table(doc,$('unequalChecks'),['Постановка','Поле / максимум, %','Погонные потери, %','Невязка контуров, %'],check);
  $('unequalVerification').textContent='Восемь прямых полевых расчётов FEMM подтвердили обобщённую модель. Невязки отражают согласованность в рамках двумерной постановки, а не абсолютную физическую погрешность.';
  $('unequalRun').href=Archive.sourceURL(ix);$('unequalRun').hidden=false;
  $('unequalReport').href=prefix+Archive.report(ix);$('unequalReport').hidden=false;
 }catch(e){$('unequalVerification').textContent='Новый архив не принят: '+e.message+'. Используется только исходный проверенный отклик и контурная модель.';}
}
return {CASES,CONTACTS,predict,validate,mount};
});
