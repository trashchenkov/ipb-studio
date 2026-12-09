/* Published network archive. All dynamic content is text or canvas/SVG. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else api.mount(document);})(globalThis,function(){
'use strict';
const ok=(x,m)=>{if(!x)throw Error(m);},finite=x=>typeof x==='number'&&Number.isFinite(x),near=(a,b)=>finite(a)&&finite(b)&&Math.abs(a-b)<=1e-7*Math.max(1,Math.abs(a),Math.abs(b)),mag=z=>Math.hypot(z.re,z.im),sum=x=>x.reduce((a,b)=>a+b,0),fmt=(x,n=4)=>finite(x)?x.toLocaleString('ru-RU',{maximumFractionDigits:n}):'—';
const BASE='./studies/networks/',PHASES=['A','B','C','G'];
function sourceAttempt(e){
 const values=['run_attempt','workflow_run_attempt'].filter(k=>Object.hasOwn(e,k)).map(k=>e[k]);
 ok(values.every(v=>Number.isSafeInteger(v)&&v>0)&&values.every(v=>v===values[0]),'Неверная попытка запуска');return values[0];
}
const attemptLabel=e=>sourceAttempt(e)===undefined?'':' · попытка '+sourceAttempt(e);
const sourceUrl=e=>'https://github.com/trashchenkov/ipb-studio/actions/runs/'+e.run_id+(sourceAttempt(e)===undefined?'':'/attempts/'+sourceAttempt(e));
function validateIndex(ix){
 ok(ix?.schema==='ipb-network-index-v1'&&Array.isArray(ix.entries),'Некорректный индекс');
 const seen=new Set();for(const e of ix.entries){
  const attempt=sourceAttempt(e),legacy='run-'+e.run_id+'/'+e.case,qualified='run-'+e.run_id+'/attempt-'+attempt+'/'+e.case;
  ok(Number.isSafeInteger(e.run_id)&&e.run_id>0&&/^[a-z0-9-]{1,80}$/.test(e.case)&&(e.id===legacy||attempt!==undefined&&e.id===qualified)&&e.path===e.id+'/result.json'&&!seen.has(e.id),'Неверный путь');
  ok(e.status==='validated'&&['shell','return'].includes(e.kind)&&/^[a-f0-9]{64}$/.test(e.result_sha256)&&/^[a-f0-9]{40}$/.test(e.source_commit_sha)&&Number.isInteger(e.section_count)&&e.section_count>=1&&e.section_count<=6&&finite(e.length_m)&&e.length_m>0&&finite(e.total_losses_W)&&e.total_losses_W>=0,'Неверная запись');
  seen.add(e.id);
 }
 const byId=new Map(ix.entries.map(e=>[e.id,e]));
 for(const e of ix.entries)if(e.duplicate_of!==undefined){
  const original=byId.get(e.duplicate_of);
  ok(original&&original.id!==e.id&&original.duplicate_of===undefined&&original.kind===e.kind&&original.result_sha256===e.result_sha256,'Неверная ссылка на повторный результат');
 }
 return ix;
}
function groupIndex(ix){
 validateIndex(ix);
 const groups=new Map(),canonicalIds=new Map(),sources=new Map();
 for(const e of [...ix.entries].sort((a,b)=>a.run_id-b.run_id||(sourceAttempt(a)||0)-(sourceAttempt(b)||0)||(a.case<b.case?-1:a.case>b.case?1:0)||(a.id<b.id?-1:a.id>b.id?1:0))){
  const key=e.kind+':'+e.result_sha256;let original=groups.get(key);
  if(!original){original=e;groups.set(key,e);sources.set(e.id,[]);}
  ok(e.section_count===original.section_count&&e.length_m===original.length_m&&e.total_losses_W===original.total_losses_W,'Противоречивые сведения об одинаковом результате');
  canonicalIds.set(e.id,original.id);sources.get(original.id).push(e);
 }
 return {entries:[...groups.values()].sort((a,b)=>b.run_id-a.run_id||(sourceAttempt(b)||0)-(sourceAttempt(a)||0)||(a.case<b.case?-1:a.case>b.case?1:0)),canonicalIds,sources};
}
function validateResult(e,r){
 const ret=e.kind==='return',j=r?.requested_job,L=j?.lengths_m,c=r?.checks;
 ok(r?.schema===(ret?'ipb-return-network-result-v1':'ipb-shell-network-result-v1')&&j?.schema===(ret?'ipb-return-network-job-v1':'ipb-shell-network-job-v1'),'Неизвестный результат');
 ok(Array.isArray(L)&&L.length===e.section_count&&L.every(v=>finite(v)&&v>0)&&near(sum(L),e.length_m)&&Array.isArray(j.links_microohm)&&j.links_microohm.length===L.length+1&&j.links_microohm.every(a=>Array.isArray(a)&&a.length===3&&a.every(v=>finite(v)&&v>=0)),'Неверные параметры цепи');
 if(ret)ok(Array.isArray(j.return_links_microohm)&&j.return_links_microohm.length===L.length+1&&j.return_links_microohm.every(v=>v===null||finite(v)&&v>=0),'Неверные связи G');
 ok(Array.isArray(r.sections)&&r.sections.length===L.length,'Нет участков');
 for(const [i,s] of r.sections.entries()){
  ok(s.index===i+1&&s.length_m===L[i]&&s.source==='sections/'+String(i+1).padStart(3,'0')+'/ipb_result.json'&&/^[a-f0-9]{64}$/.test(s.source_sha256),'Неверный источник участка');
  const I=ret?s.currents_rms_A:s.shell_current_rms_A,P=s.losses_W_per_m;
  ok(Array.isArray(I)&&I.length===(ret?4:3)&&I.every(z=>finite(z.re)&&finite(z.im))&&[P.main,P.shell,P.total,...(ret?[P.return]:[])].every(v=>finite(v)&&v>=0)&&near(P.total,P.main+P.shell+(ret?P.return:0))&&near(s.section_metal_loss_W,s.length_m*P.total),'Неверный ток/потери');
 }
 const links=ret?c.station_losses_W:c.station_link_losses_W;
 ok(Array.isArray(links)&&links.length===L.length+1&&links.every(row=>Array.isArray(row)&&row.length===(ret?4:3)&&row.every(v=>finite(v)&&v>=0)),'Нет потерь связей');
 ok(near(c.metal_losses_W,sum(r.sections.map(s=>s.section_metal_loss_W)))&&near(c.link_losses_W,sum(links.flat()))&&near(c.total_losses_W,c.metal_losses_W+c.link_losses_W)&&near(c.total_losses_W,e.total_losses_W)&&finite(c.complete_power_residual_W)&&near(c.main_source_power_W-c.total_losses_W,c.complete_power_residual_W)&&Math.abs(c.complete_power_residual_W)<.005*Math.max(1,c.total_losses_W),'Неверный баланс');
 if(ret)ok(finite(c.max_open_return_link_current_A)&&c.max_open_return_link_current_A<.4,'Непрерывность G не подтверждена');
 return r;
}
function validateSection(raw,s,ret){
 ok(raw?.schema===(ret?'ipb-return-section-result-v1':'ipb-femm-result-v2'),'Неверный тип поля');
 const f=raw.field;
 ok(f?.schema==='ipb-field-grid-v1'&&f.unit==='T'&&f.nx===121&&f.ny===61&&f.metadata?.quantity==='RMS vector magnitude of magnetic induction'&&Array.isArray(f.bounds_m)&&f.bounds_m.length===4&&f.bounds_m.every(finite)&&f.bounds_m[0]<f.bounds_m[2]&&f.bounds_m[1]<f.bounds_m[3]&&f.values?.length===121*61&&f.values.every(v=>finite(v)&&v>=0)&&near(Math.max(...f.values),s.field_grid_peak_T),'Неверное поле');
 return raw;
}
function mount(doc){
 const $=id=>doc.getElementById(id),status=$('netStatus'),content=$('netContent'),select=$('netSelect'),ss=$('netSection');
 const make=(tag,t,parent)=>{const a=doc.createElement(tag);if(t!==null&&t!==undefined)a.textContent=t;if(parent)parent.append(a);return a;};
 const table=(host,heads,rows)=>{host.replaceChildren();const t=make('table',null,host),h=make('tr',null,make('thead',null,t));heads.forEach(v=>make('th',v,h));const b=make('tbody',null,t);for(const row of rows){const a=make('tr',null,b);row.forEach(v=>make('td',v,a));}};
 const link=(host,url,label,download)=>{const a=make('a',label,host);a.href=url;if(download)a.download=download;return a;};
 async function json(url,hash){
  const res=await fetch(url,{cache:'no-cache'});if(!res.ok)throw Error('HTTP '+res.status);
  const bytes=await res.arrayBuffer();
  if(hash){ok(globalThis.crypto?.subtle,'Проверка SHA256 требует HTTPS');const got=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(v=>v.toString(16).padStart(2,'0')).join('');ok(got===hash,'Контрольная сумма результата не совпадает');}
  return JSON.parse(new TextDecoder().decode(bytes));
 }
 function scheme(r,ret){
  const svg=$('netScheme');svg.replaceChildren();const el=(tag,attrs,text)=>{const n=doc.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,String(v)));if(text!==undefined)n.textContent=text;svg.append(n);};
  const L=r.requested_job.lengths_m,R=r.requested_job.links_microohm,G=r.requested_job.return_links_microohm,cols=ret?4:3,x=i=>65+590*i/L.length,y=i=>50+38*i,colors=['#e5b86a','#72c6a4','#82bdf1','#c4a9ee'];
  for(let p=0;p<cols;p++){el('line',{x1:x(0),x2:x(L.length),y1:y(p),y2:y(p),stroke:colors[p],'stroke-width':3});el('text',{x:30,y:y(p)+4,fill:colors[p]},PHASES[p]);}
  for(let k=0;k<=L.length;k++){el('text',{x:x(k),y:25,fill:'#c8dce8','text-anchor':'middle'},'У'+k);const node=y(cols-1)+27;el('circle',{cx:x(k),cy:node,r:5,fill:'#dce7ed'});
   for(let p=0;p<cols;p++){const open=p===3&&G[k]===null;el('line',{x1:x(k)+p*3-5,x2:x(k),y1:y(p),y2:node,stroke:colors[p],'stroke-width':1.4,'stroke-dasharray':open?'4 5':'none'});if(open)el('text',{x:x(k)+10,y:y(p)+17,fill:'#c4a9ee','font-size':11},'разомкн.');}
   if(k<L.length)el('text',{x:(x(k)+x(k+1))/2,y:222,fill:'#d1e4ee','text-anchor':'middle'},fmt(L[k],2)+' м');
  }
 }
 function paint(raw){
  const canvas=$('netField'),ctx=canvas.getContext('2d'),f=raw.field,g=raw.job.geometry,[x0,y0,x1,y1]=f.bounds_m,W=canvas.width,H=canvas.height;
  const scale=Math.min((W-120)/(x1-x0),(H-85)/(y1-y0)),w=scale*(x1-x0),h=scale*(y1-y0),ox=45+(W-120-w)/2,oy=28+(H-85-h)/2;
  const px=x=>ox+(x-x0)*scale,py=y=>oy+(y1-y)*scale;
  ctx.fillStyle='#0f2030';ctx.fillRect(0,0,W,H);
  const max=Math.max(...f.values),min=Math.max(max*1e-4,Math.min(...f.values.filter(v=>v>0))),log=max>min*10;
  const c=v=>{const t=max===0?0:Math.min(1,Math.max(0,log?Math.log(Math.max(v,min)/min)/Math.log(max/min):v/max));return 'hsl('+(220-220*t)+',85%,'+(28+25*t)+'%)';};
  const dx=w/(f.nx-1),dy=h/(f.ny-1);
  ctx.save();ctx.beginPath();ctx.rect(ox,oy,w,h);ctx.clip();
  for(let i=0;i<f.values.length;i++){ctx.fillStyle=c(f.values[i]);ctx.fillRect(ox+(i%f.nx)*dx-dx/2,oy+h-Math.floor(i/f.nx)*dy-dy/2,dx+1,dy+1);}
  ctx.strokeStyle='#e6edf2';ctx.lineWidth=1.5;
  const centers=g.phase_centers_mm||[[-g.phase_pitch_mm,0],[0,0],[g.phase_pitch_mm,0]];
  for(const [x,y] of centers){ctx.beginPath();ctx.arc(px(x/1000),py(y/1000),g.shell_outer_diameter_mm/2000*scale,0,Math.PI*2);ctx.stroke();}
  if(raw.job.return_path){const r=raw.job.return_path;ctx.beginPath();ctx.arc(px(r.center_mm[0]/1000),py(r.center_mm[1]/1000),r.radius_mm/1000*scale,0,Math.PI*2);ctx.stroke();}
  ctx.restore();ctx.strokeStyle='#b4c7d3';ctx.strokeRect(ox,oy,w,h);
  ctx.fillStyle='#d9e7ee';ctx.font='14px sans-serif';ctx.fillText('x, м: '+fmt(x0,2)+' … '+fmt(x1,2),ox,oy+h+25);ctx.fillText('y, м: '+fmt(y0,2)+' … '+fmt(y1,2),ox,oy-8);
  const bx=W-55;for(let i=0;i<100;i++){const t=1-i/99,v=log?min*Math.pow(max/min,t):max*t;ctx.fillStyle=c(v);ctx.fillRect(bx,oy+i*h/100,17,h/100+1);}
  ctx.fillStyle='#e8f1f8';ctx.font='11px sans-serif';ctx.fillText(fmt(max*1000,3),bx-3,oy-7);ctx.fillText(fmt((log?min:0)*1000,5),bx-3,oy+h+14);ctx.fillText('мТл',bx-3,oy+h+28);
 }
 let generation=0,sectionGeneration=0,entries=[],current=null,canonicalIds=new Map(),sources=new Map();
 async function renderSection(){
  const local=++sectionGeneration;const rec=current;if(!rec)return;
  const k=Number(ss.value);const s=rec.r.sections[k-1];if(!s)return;
  $('netFieldInfo').textContent='Загрузка поля…';$('netForces').replaceChildren();const c=$('netField');c.getContext('2d').clearRect(0,0,c.width,c.height);
  try{
   const url=BASE+rec.e.id+'/section-'+String(k).padStart(3,'0')+'.json';
   const raw=validateSection(await json(url,s.source_sha256),s,rec.e.kind==='return');
   if(local!==sectionGeneration||rec!==current)return;
   paint(raw);$('netFieldInfo').textContent='Участок '+k+'; пик B RMS '+fmt(s.field_grid_peak_T*1000,6)+' мТл.';
   table($('netForces'),['Область','Fx сред., Н/м','Fy сред., Н/м','Re Fx 2f','Im Fx 2f','Re Fy 2f','Im Fy 2f'],s.forces.map(v=>[v.phase+' / '+({main:'проводник',shell:'оболочка',return:'шина G'}[v.region]),...['Fx_dc_N_per_m','Fy_dc_N_per_m','Fx_2f_re_N_per_m','Fx_2f_im_N_per_m','Fy_2f_re_N_per_m','Fy_2f_im_N_per_m'].map(k=>fmt(v[k],5))]));
  }catch(err){if(local===sectionGeneration)$('netFieldInfo').textContent='Поле не принято: '+err.message;}
 }
 function render(e,r){
  const ret=e.kind==='return',c=r.checks,j=r.requested_job;
  current={e,r};$('netLinks').replaceChildren();
  link($('netLinks'),BASE+e.path,'Исходный результат JSON','ipb-network-'+e.id.replaceAll('/','-')+'-result.json');
  link($('netLinks'),'./index.html?restore='+encodeURIComponent('network:'+e.id)+'#calculate','Восстановить исходное задание');
  link($('netLinks'),'./reports/network/'+e.id+'.pdf','Скачать расчётный отчёт (PDF)','ipb-network-'+e.run_id+'-'+e.case+'.pdf');
  link($('netLinks'),sourceUrl(e),'Исходные артефакты'+attemptLabel(e));
  for(const repeated of sources.get(e.id)||[])if(repeated.id!==e.id)
   link($('netLinks'),sourceUrl(repeated),'Повторный запуск #'+repeated.run_id+attemptLabel(repeated));
  table($('netSummary'),['Параметр','Значение'],[['Тип цепи',ret?'ABC + G':'ABC'],['Длина, м',fmt(e.length_m)],['Потери в металле, кВт',fmt(c.metal_losses_W/1000)],['Потери в связях, кВт',fmt(c.link_losses_W/1000)],['Суммарные потери, кВт',fmt(c.total_losses_W/1000)],['Невязка мощности, Вт',fmt(c.complete_power_residual_W,8)]]);
  const losses=ret?c.station_losses_W:c.station_link_losses_W;
  table($('netStations'),['Узел','R A, мкОм','R B','R C',...(ret?['R G']:[]),'Потери связей, Вт'],j.links_microohm.map((v,i)=>['У'+i,...v.map(x=>fmt(x)),...(ret?[j.return_links_microohm[i]===null?'разомкнут':fmt(j.return_links_microohm[i])]:[]),fmt(sum(losses[i]))]));
  table($('netSections'),['Участок','м','I A, А RMS','I B','I C',...(ret?['I G']:[]),'Потери, Вт/м'],r.sections.map(s=>[s.index,fmt(s.length_m),...(ret?s.currents_rms_A:s.shell_current_rms_A).map(z=>fmt(mag(z))),fmt(s.losses_W_per_m.total)]));
  const kvl=ret?c.projected_kvl_relative:Math.max(...c.section_loop_residual_relative);
  table($('netChecks'),['Проверка','Невязка'],[['KCL, А',fmt(c.max_kcl_residual_A,9)],['KVL, отн.',fmt(kvl,10)],...(ret?[['Разомкнутые связи G, А',fmt(c.max_open_return_link_current_A,9)]]:[]),['Баланс мощности, Вт',fmt(c.complete_power_residual_W,9)]]);
  scheme(r,ret);$('netRequest').textContent=JSON.stringify(j,null,2);ss.replaceChildren();
  for(const s of r.sections){const o=make('option','Участок '+s.index+' — '+fmt(s.length_m)+' м',ss);o.value=String(s.index);}
  ss.onchange=renderSection;content.hidden=false;renderSection();
 }
 async function refresh(){
  const token=++generation;++sectionGeneration;current=null;status.textContent='Загрузка выбранной сети…';
  try{const e=entries.find(x=>x.id===select.value);const r=validateResult(e,await json(BASE+e.path,e.result_sha256));if(token!==generation)return;
   render(e,r);status.textContent='В архиве '+entries.length+' проверенных сетей; выбран запуск #'+e.run_id+attemptLabel(e)+'.';
  }catch(err){if(token===generation){status.textContent='Результат не принят: '+err.message;['netSummary','netLinks','netStations','netSections','netChecks','netForces','netRequest','netScheme'].forEach(id=>$(id).replaceChildren());$('netField').getContext('2d').clearRect(0,0,1000,510);}}
 }
 (async()=>{try{const ix=await fetch(BASE+'index.json',{cache:'no-cache'});if(ix.status===404){status.textContent='Проверенных продольных расчётов пока нет.';return;}if(!ix.ok)throw Error('HTTP '+ix.status);const grouped=groupIndex(await ix.json());entries=grouped.entries;canonicalIds=grouped.canonicalIds;sources=grouped.sources;
  if(!entries.length){status.textContent='Проверенных продольных расчётов пока нет.';return;}
  for(const e of entries){const o=make('option','#'+e.run_id+attemptLabel(e)+' / '+e.case+' · '+fmt(e.length_m)+' м · '+(e.kind==='return'?'ABC + G':'ABC'),select);o.value=e.id;}
  const wanted=new URLSearchParams(globalThis.location?.search||'').get('id'),canonical=canonicalIds.get(wanted);if(canonical)select.value=canonical;
  select.onchange=refresh;await refresh();
 }catch(e){status.textContent='Архив недоступен: '+e.message;}})();
}
return {validateIndex,groupIndex,validateResult,validateSection,mount};
});
