/* Independent multi-section model; verified metallic-return basis. */
(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./metallic_return_ui.js'):root.IPBMetallicReturn);if(typeof module==='object'&&module.exports)module.exports=api;root.IPBSegmentedReturn=api;})(globalThis,function(mr){
'use strict';
const Archive=globalThis.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null);
const RUN=47341099866,SHA='e7a9c803af8c0a93e25c9a93cc239ef492527205';
const CASES={
 ends_only:{lengths_m:[50,50],shell_links_microohm:[[10,1000,10],[10,10,10],[10,10,10]],return_links_microohm:[10,null,10]},
 all_stations:{lengths_m:[50,50],shell_links_microohm:[[10,1000,10],[10,10,10],[10,10,10]],return_links_microohm:[10,10,10]},
 one_attachment:{lengths_m:[50,50],shell_links_microohm:[[10,1000,10],[10,10,10],[10,10,10]],return_links_microohm:[null,10,null]},
 off_center:{lengths_m:[20,80],shell_links_microohm:[[200,10,10],[10,10,10],[10,10,10]],return_links_microohm:[0,1000,10]}
};
const COLORS=['#e5b86a','#72c6a4','#82bdf1'];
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

const trans=A=>A[0].map((_,i)=>A.map(r=>r[i])),proj=(T,v)=>trans(T).map(row=>sum(row.map((a,k)=>scale(v[k],a)))),diff=(a,b)=>a.map((v,i)=>sub(v,b[i])),loop=v=>v.slice(0,3).map(x=>sub(x,v[3]));
function transform(n,G){
 const c=G.flatMap((g,k)=>g===null?[]:[k]),m=2*n+Math.max(0,c.length-1),T=Array.from({length:3*n},()=>Array(m).fill(0));
 for(let s=0;s<n;s++){T[3*s][2*s]=1;T[3*s+1][2*s+1]=1;T[3*s+2][2*s]=-1;T[3*s+2][2*s+1]=-1;for(let k=0;k<c.length-1;k++)if(c[k]<=s&&s<c[k+1])T[3*s+2][2*n+k]=-1;}return T;
}
function solve(model,L,R,G){
 ok(Array.isArray(L)&&L.length>=1&&L.length<=20&&L.every(x=>finite(x)&&x>0)&&Array.isArray(R)&&R.length===L.length+1&&R.every(r=>r?.length===3&&r.every(x=>finite(x)&&x>=0))&&G?.length===R.length&&G.every(x=>x===null||finite(x)&&x>=0),'Неверные параметры сети');
 const n=L.length,N=3*n,T=transform(n,G),TT=trans(T),Z=model.loop_impedance_ohm_per_m,d=model.source_loop_voltage_V_per_m;
 const W=R.map((r,k)=>r.map((v,i)=>r.map((_,j)=>1e-6*((i===j?v:0)+(G[k]??0))))),A=Array.from({length:N},()=>Array.from({length:N},()=>z())),b=[];
 for(let s=0;s<n;s++)for(let i=0;i<3;i++){b.push(scale(d[i],-L[s]));for(let j=0;j<3;j++){A[3*s+i][3*s+j]=add(scale(Z[i][j],L[s]),z(W[s][i][j]+W[s+1][i][j]));if(s)A[3*s+i][3*(s-1)+j]=z(-W[s][i][j]);if(s<n-1)A[3*s+i][3*(s+1)+j]=z(-W[s+1][i][j]);}}
 const left=trans(trans(A).map(col=>proj(T,col))),reduced=left.map(row=>TT.map(col=>sum(row.map((a,k)=>scale(a,col[k]))))),rhs=proj(T,b),x=solveLinear(reduced,rhs),q=T.map(row=>sum(row.map((a,k)=>scale(x[k],a))));
 ok(norm(proj(T,diff(A.map(row=>dot(row,q)),b)))<1e-9*Math.max(1,norm(rhs)),'Не замкнуты контуры');
 return Array.from({length:n},(_,s)=>{const v=q.slice(3*s,3*s+3);return [...v,neg(sum(v))];});
}
function section(model,I){
 const records=model.basis_records,coeff=I.slice(0,3).map(v=>scale(v,1/model.basis_A_rms)),blend=v=>add(v[0],sum(coeff.map((q,i)=>mul(q,sub(v[i+1],v[0])))));
 const B=Array.from({length:72},(_,k)=>1000*Math.hypot(...[0,1].map(j=>mag(blend(NAMES.map(n=>records[n].probe_B_rms_T[k][j]))))));
 const V=Array.from({length:7},(_,k)=>blend(NAMES.map(n=>records[n].terminal_voltage_rms_V_per_m[k])));
 const main=[0,-120,120].map(a=>z(20000*Math.cos(a*Math.PI/180),20000*Math.sin(a*Math.PI/180))),P=dot(V,[...main,...I].map(conj)).re;
 ok(P>=0&&B.every(finite),'Некорректный полевой отклик');return {currents_rms_A:I,external_samples_mT:B,terminal_voltage_rms_V_per_m:V,section_loss_W_per_m:P};
}
function closure(model,L,R,G,I,V,metal){
 const n=L.length,J=R.map((_,k)=>Array.from({length:4},(_,i)=>sub(k?I[k-1][i]:z(),k<n?I[k][i]:z()))),rs=R.map((r,k)=>[...r,G[k]]),U=J.map((v,k)=>v.map((a,i)=>scale(a,(rs[k][i]??0)*1e-6))),P=J.map((v,k)=>v.map((a,i)=>(rs[k][i]??0)*1e-6*mag(a)**2));
 const kcl=Math.max(...[...I,...J].map(v=>mag(sum(v)))),open=Math.max(0,...G.flatMap((g,k)=>g===null?[mag(J[k][3])]:[])),T=transform(n,G);
 const residual=L.flatMap((l,k)=>diff(loop(V[k]).map(v=>scale(v,l)),diff(loop(U[k]),loop(U[k+1])))),ref=L.flatMap(l=>model.source_loop_voltage_V_per_m.map(v=>scale(v,l))),err=norm(proj(T,residual))/Math.max(1,norm(proj(T,ref))),links=sn(P.flat()),power=sn(V.map((v,k)=>L[k]*dot(v,I[k].map(conj)).re))+links;
 ok(kcl<.4&&open<.4&&err<.001&&Math.abs(power)<.005*Math.max(1,metal,links),'Не пройден баланс сети');
 return {station_currents_rms_A:J,station_losses_W:P,max_kcl_residual_A:kcl,max_open_return_link_current_A:open,projected_kvl_relative:err,power_balance_residual_W:power,metal_losses_W:metal,link_losses_W:links,total_losses_W:metal+links};
}
function predict(model,L,R,G){
 const I=solve(model,L,R,G),sections=I.map(v=>section(model,v)),V=sections.map(a=>a.terminal_voltage_rms_V_per_m.slice(3)),metal=sn(sections.map((s,k)=>L[k]*s.section_loss_W_per_m));
 return {lengths_m:L,shell_links_microohm:R,return_links_microohm:G,sections,...closure(model,L,R,G,I,V,metal)};
}
function validate(s,source){
 ok(s?.schema==='ipb-segmented-return-study-v1','Неверное происхождение серии');
 if(s.source_provenance){Archive.upstream(s,'IPB explicit metallic return study');source=mr.validate(s.source_study);Archive.matches(s.source_provenance,source.provenance);}
 else ok(s.source_run_id===RUN&&s.source_commit_sha===SHA,'Неверное происхождение исторической серии');
 ok(JSON.stringify(s.return_path)===JSON.stringify(source.return_path),'Изменилась возвратная сеть');
 ok(s.cases?.length===4&&new Set(s.cases.map(a=>a.case)).size===4,'Неполная серия');
 for(const a of s.cases){const c=CASES[a.case];ok(c&&Object.keys(c).every(k=>JSON.stringify(c[k])===JSON.stringify(a[k]))&&a.direct_sections?.length===2,'Не совпадает постановка');
 const L=c.lengths_m,R=c.shell_links_microohm,G=c.return_links_microohm,p=predict(source.model,L,R,G);
 for(let k=0;k<2;k++){const b=a.direct_sections[k],j=b.job.shell_connection,ref=b.external_samples_mT,u=p.sections[k];
 ok(j?.type==='segmented_metallic_return'&&j.case===a.case&&j.section_index===k&&j.section_length_m===L[k]&&j.source_run_id===s.source_run_id&&(!s.source_provenance||j.source_run_attempt===s.source_run_attempt)&&Object.keys(c).every(k=>JSON.stringify(c[k])===JSON.stringify(j[k])),'Не совпадает задание FEMM');
 ok(ref?.length===72&&ref.every(v=>finite(v)&&v>=0)&&Math.max(...ref)>0,'Нет прямых полей');
 ok(rel(u.currents_rms_A,b.currents_rms_A)<.005&&Math.max(...ref.map((v,i)=>Math.abs(v-u.external_samples_mT[i])))/Math.max(...ref)<.005&&Math.abs(u.section_loss_W_per_m/b.losses_W_per_m.total-1)<.005,'Прямое решение не подтвердило отклик');}
 const direct=closure(source.model,L,R,G,a.direct_sections.map(v=>v.currents_rms_A),a.direct_sections.map(v=>v.loop_conductor_voltage_rms_V_per_m),sn(a.direct_sections.map((v,k)=>L[k]*v.losses_W_per_m.total)));
 ok(Math.abs(direct.link_losses_W-a.network.link_losses_W)<1&&Math.abs(direct.link_losses_W-p.link_losses_W)<Math.max(1,.005*p.link_losses_W),'Не совпадает мощность связей');
 }return s;
}
const NS='http://www.w3.org/2000/svg';function el(doc,p,t,a={},v){const n=doc.createElementNS(NS,t);for(const [k,x] of Object.entries(a))n.setAttribute(k,String(x));if(v!==undefined)n.textContent=v;p.append(n);return n;}
function table(doc,host,headers,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const x of headers){const th=doc.createElement('th');th.textContent=x;tr.append(th);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const tr=doc.createElement('tr');for(const x of row){const td=doc.createElement('td');td.textContent=x;tr.append(td);}b.append(tr);}t.append(b);host.append(t);}
function positions(L){let x=0;return [0,...L.map(l=>(x+=l))];}
function chart(doc,svg,L,series,unit){
 svg.replaceChildren();const W=640,H=300,left=68,right=20,top=22,bottom=43,pos=positions(L),total=pos.at(-1),max=Math.max(1e-9,...series.flat())*1.08;
 const X=x=>left+(W-left-right)*x/total,Y=v=>top+(H-top-bottom)*(1-v/max),txt=(x,y,v,a='middle')=>el(doc,svg,'text',{x,y,fill:'#bcd1df','font-size':11,'text-anchor':a},v);
 for(let k=0;k<=4;k++){const v=max*k/4;el(doc,svg,'line',{x1:left,x2:W-right,y1:Y(v),y2:Y(v),stroke:'#345069'});txt(left-6,Y(v)+4,fmt(v,2),'end');}
 pos.forEach(x=>{el(doc,svg,'line',{x1:X(x),x2:X(x),y1:top,y2:H-bottom,stroke:'#566d80','stroke-dasharray':'4 4'});});for(let k=0;k<=4;k++)txt(X(total*k/4),H-bottom+16,fmt(total*k/4,1));txt(6,15,unit,'start');txt((left+W-right)/2,H-7,'Координата вдоль участка, м');
 series.forEach((v,k)=>v.forEach((a,i)=>{const x=(pos[i]+pos[i+1])/2;el(doc,svg,'line',{x1:X(pos[i]),x2:X(pos[i+1]),y1:Y(a),y2:Y(a),stroke:COLORS[k],'stroke-width':2.5});const c=el(doc,svg,'circle',{cx:X(x),cy:Y(a),r:3,fill:COLORS[k],'data-series':k,'data-section':i,'data-value':a});el(doc,c,'title',{},'Участок '+(i+1)+': '+fmt(a)+' '+unit);}));
}

function input(doc,id,v,type='number'){const e=doc.createElement('input');e.id=id;e.type=type;if(type==='number'){e.step='any';e.min=0;e.value=v;}else e.checked=Boolean(v);e.setAttribute('aria-label',id);return e;}
function formTable(doc,host,head,rows){host.replaceChildren();const t=doc.createElement('table'),h=doc.createElement('thead'),tr=doc.createElement('tr');for(const v of head){const e=doc.createElement('th');e.textContent=v;tr.append(e);}h.append(tr);t.append(h);const b=doc.createElement('tbody');for(const row of rows){const r=doc.createElement('tr');for(const v of row){const td=doc.createElement('td');if(typeof v==='object')td.append(v);else td.textContent=v;r.append(td);}b.append(r);}t.append(b);host.append(t);}
const Bmax=(a,k)=>1000*Math.max(...a.external_samples_mT.slice(24*k,24*(k+1)));
async function mount(doc,fetcher=fetch){
 const $=id=>doc.getElementById(id),get=async url=>{const r=await fetcher(url,{cache:'no-store'});ok(r.ok,'Нет опубликованного архива');return r.json();};
 const prefix='./studies/segmented-return/',ix=Archive.select(await get(prefix+'index.json'),'segmented-return');ok(ix.schema==='ipb-segmented-return-index-v1'&&Number.isSafeInteger(ix.run_id)&&Archive.summary(ix)&&/^[0-9a-f]{40}$/.test(ix.source_commit_sha),'Неверный каталог');
 const data=await get(prefix+ix.path),source=mr.validate(data.source_study||await get('./studies/metallic-return/run-'+RUN+'.json'));
 if(!data.source_provenance)ok(source.provenance?.workflow_run_id===RUN&&source.provenance?.source_commit_sha===SHA,'Неверный архив FEMM');
 const study=validate(data,source);ok(Archive.matches(ix,study.provenance),'Неверное происхождение архива');
 let n=2;const model=source.model,readNum=id=>Number($(id).value||NaN);
 function read(){return {L:Array.from({length:n},(_,i)=>readNum('segL'+i)),R:Array.from({length:n+1},(_,k)=>Array.from({length:3},(_,i)=>readNum('segR'+k+'_'+i))),G:Array.from({length:n+1},(_,k)=>$('segG'+k).checked?readNum('segR'+k+'_3'):null)};}
 function fields(L,R,G){
 n=L.length;$('segCount').value=String(n);formTable(doc,$('segLengths'),['Участок','L, м'],L.map((v,i)=>[String(i+1),input(doc,'segL'+i,v)]));
 formTable(doc,$('segLinks'),['Узел','A','B','C','G подключена','G, мкОм'],R.map((r,k)=>[String(k),...r.map((v,i)=>input(doc,'segR'+k+'_'+i,v)),input(doc,'segG'+k,G[k]!==null,'checkbox'),input(doc,'segR'+k+'_3',G[k]??0)]));
 for(const a of [...$('segLengths').querySelectorAll('input'),...$('segLinks').querySelectorAll('input')])a.oninput=()=>{$('segPreset').value='custom';render();};
 }
 function render(){
 const {L,R,G}=read();G.forEach((v,k)=>$('segR'+k+'_3').disabled=v===null);
 try{ok(L.every(v=>finite(v)&&v>=1&&v<=1000)&&[...R.flat(),...G.filter(v=>v!==null)].every(v=>finite(v)&&v>=0&&v<=10000),'Допустимы L 1–1000 м на участок, R 0–10000 мкОм.');
 const p=predict(model,L,R,G),pos=positions(L);
 $('segError').textContent=L.some(v=>v<=10)?'Короткий участок: торцевые 3D-эффекты могут быть существенны.':'';
 chart(doc,$('segShellPlot'),L,[0,1,2].map(i=>p.sections.map(s=>mag(s.currents_rms_A[i])/1000)),'кА');
 chart(doc,$('segReturnPlot'),L,[p.sections.map(s=>mag(s.currents_rms_A[3]))],'А');
 chart(doc,$('segFieldPlot'),L,[0,1,2].map(i=>p.sections.map(s=>Bmax(s,i))),'мкТл');
 table(doc,$('segSummary'),['Величина','Значение'],[['Полная длина, м',fmt(pos.at(-1))],['Макс. ток шины, А',fmt(Math.max(...p.sections.map(s=>mag(s.currents_rms_A[3]))))],['Макс. B на 3 м, мкТл',fmt(Math.max(...p.sections.map(s=>Bmax(s,0))))],['Потери металла, кВт',fmt(p.metal_losses_W/1000)],['Потери связей, кВт',fmt(p.link_losses_W/1000)],['Полные потери, кВт',fmt(p.total_losses_W/1000)]]);
 table(doc,$('segSections'),['Участок, м','IA, кА','IB, кА','IC, кА','IG, А','B 3 м, мкТл','Потери металла, кВт'],p.sections.map((s,k)=>[fmt(pos[k])+'–'+fmt(pos[k+1]),...s.currents_rms_A.slice(0,3).map(v=>fmt(mag(v)/1000)),fmt(mag(s.currents_rms_A[3])),fmt(Bmax(s,0)),fmt(L[k]*s.section_loss_W_per_m/1000)]));
 table(doc,$('segStations'),['Узел / ветвь','Координата, м','R, мкОм','Re j, А','Im j, А','|j|, А','Потери, Вт'],p.station_currents_rms_A.flatMap((v,k)=>v.map((j,i)=>[k+' / '+'ABCG'[i],fmt(pos[k]),i===3&&G[k]===null?'Разомкнуто':fmt(i===3?G[k]:R[k][i]),fmt(j.re),fmt(j.im),fmt(mag(j)),fmt(p.station_losses_W[k][i])])));
 table(doc,$('segBalance'),['Проверка','Невязка'],[['Сумма токов, А',fmt(p.max_kcl_residual_A,9)],['Ток разомкнутой связи G, А',fmt(p.max_open_return_link_current_A,9)],['Контурные напряжения, %',fmt(100*p.projected_kvl_relative,9)],['Баланс активной мощности, Вт',fmt(p.power_balance_residual_W,6)]]);
 $('segResults').hidden=false;
 }catch(e){$('segError').textContent=e.message;$('segResults').hidden=true;}
 }
 function set(name){const c=CASES[name];fields(c.lengths_m,c.shell_links_microohm,c.return_links_microohm);$('segPreset').value=name;render();}
 $('segPreset').onchange=()=>{if(CASES[$('segPreset').value])set($('segPreset').value);};
 $('segCount').onchange=()=>{const {L,R,G}=read(),k=Number($('segCount').value),total=L.every(v=>finite(v)&&v>=1&&v<=1000)?sn(L):100;
 if(total/k<1||total/k>1000){$('segCount').value=n;$('segError').textContent='Нельзя сохранить суммарную длину в допустимых пределах.';return;}
 const edge=r=>r.every(v=>finite(v)&&v>=0&&v<=10000)?r:[10,10,10],g=v=>v===null||finite(v)&&v>=0&&v<=10000?v:null;
 fields(Array(k).fill(total/k),[edge(R[0]),...Array.from({length:k-1},()=>[10,10,10]),edge(R.at(-1))],[g(G[0]),...Array(k-1).fill(null),g(G.at(-1))]);$('segPreset').value='custom';render();};
 table(doc,$('segDirect'),['Схема / участок','IG, А','B 3 м, мкТл','Невязка поля, %','Невязка потерь, %'],study.cases.flatMap(a=>a.direct_sections.map((v,k)=>[a.case+' / '+(k+1),fmt(mag(v.currents_rms_A[3])),fmt(Bmax(v,0)),fmt(100*a.comparison[k].field_error_over_peak,9),fmt(100*a.comparison[k].section_loss_relative_error,9)])));
 $('segRun').href=Archive.sourceURL(ix);$('segReport').href=prefix+Archive.report(ix);
 $('segStatus').textContent='Восемь прямых FEMM решений подтвердили четыре двухучастковые схемы. Расчёт произвольной схемы — обобщённая кусочно-двумерная модель.';$('segContent').hidden=false;set('ends_only');return study;
}
return {CASES,solve,predict,validate,mount};
});
