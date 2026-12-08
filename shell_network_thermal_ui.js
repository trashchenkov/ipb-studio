/* View the separately indexed and hashed electrothermal network archive. */
(function(factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else api.mount(document);})(function(){
'use strict';
const BASE='./studies/shell-network-thermal/',KIND='femm_shell_network_thermal',HASH=/^[a-f0-9]{64}$/;
const ok=(v,m)=>{if(!v)throw Error(m);},finite=v=>typeof v==='number'&&Number.isFinite(v),sum=x=>x.reduce((a,b)=>a+b,0),mag=z=>Math.hypot(z.re,z.im),fmt=(v,n=4)=>finite(v)?v.toLocaleString('ru-RU',{maximumFractionDigits:n}):'—',near=(a,b)=>finite(a)&&finite(b)&&Math.abs(a-b)<=1e-7*Math.max(1,Math.abs(a),Math.abs(b)),pad=i=>String(i).padStart(3,'0');
function files(n){return ['request.json','result.json','report.pdf',...Array.from({length:n},(_,i)=>['section.json','thermal-field.npz','temperature.png','metal-detail.png'].map(f=>pad(i+1)+'/'+f)).flat()].sort();}
function validateIndex(ix){
 ok(ix?.schema==='ipb-shell-network-thermal-index-v1'&&Array.isArray(ix.entries),'Неверный индекс архива');
 const seen=new Set();
 for(const e of ix.entries){
  ok(Number.isSafeInteger(e.run_id)&&e.run_id>0&&typeof e.case==='string'&&/^[a-z0-9-]{1,80}$/.test(e.case)&&e.id==='run-'+e.run_id+'/'+e.case&&e.path===e.id+'/result.json'&&!seen.has(e.id),'Неверный идентификатор');
  ok(e.kind===KIND&&e.status==='validated'&&/^[a-f0-9]{40}$/.test(e.source_commit_sha)&&Number.isInteger(e.section_count)&&e.section_count>=1&&e.section_count<=6&&Number.isInteger(e.iterations)&&e.iterations>=2,'Неверная запись');
  ok(finite(e.length_m)&&e.length_m>0&&e.length_m<=10000&&finite(e.total_losses_W)&&finite(e.contact_losses_W)&&e.contact_losses_W>=0&&e.total_losses_W>=e.contact_losses_W&&finite(e.max_conductor_C)&&finite(e.max_shell_C),'Неверные показатели');
  ok(e.files_sha256&&Object.keys(e.files_sha256).sort().join('|')===files(e.section_count).join('|')&&Object.values(e.files_sha256).every(v=>typeof v==='string'&&HASH.test(v)),'Неполный манифест файлов');
  seen.add(e.id);
 }return ix;
}
function validateResult(e,r,request){
 const j=r?.requested_job,L=j?.network?.lengths_m,R=j?.network?.links_microohm,h=r?.history;
 const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;
 ok(r?.schema==='ipb-shell-network-thermal-result-v1'&&r.converged===true&&j?.schema==='ipb-shell-network-thermal-job-v1'&&j.network.schema==='ipb-shell-network-job-v1','Неверный тип результата');
 ok(JSON.stringify(canonical(j))===JSON.stringify(canonical(request)),'Исходное задание не совпадает');
 ok(Array.isArray(L)&&L.length===e.section_count&&L.every(v=>finite(v)&&v>0)&&near(sum(L),e.length_m)&&Array.isArray(R)&&R.length===L.length+1&&R.every(a=>Array.isArray(a)&&a.length===3&&a.every(v=>finite(v)&&v>=0)),'Неверная сеть');
 ok(Array.isArray(r.settings)&&r.settings.length===L.length&&Array.isArray(h)&&h.length===e.iterations&&h.every((v,i)=>v.iteration===i+1&&v.converged===(i===h.length-1)&&v.sections.length===L.length),'Неверная история');
 const last=h.at(-1),c=last.checks;
 for(const [i,s] of last.sections.entries()){
  const a=s.direct,t=s.thermal;
  ok(s.index===i+1&&s.length_m===L[i]&&a.source===pad(i+1)+'/direct/ipb_result.json'&&a.source_sha256===e.files_sha256[pad(i+1)+'/section.json'],'Источник участка не совпадает');
  ok(a.shell_current_rms_A?.length===3&&a.shell_current_rms_A.every(z=>finite(z.re)&&finite(z.im))&&finite(a.losses_W_per_m?.total)&&a.losses_W_per_m.total>=0,'Неверные токи или потери');
  ok(t.regions?.length===6&&new Set(t.regions.map(v=>v.phase+'/'+v.region)).size===6&&t.regions.every(v=>['A','B','C'].includes(v.phase)&&['main','shell'].includes(v.region)&&[v.min_C,v.mean_C,v.max_C,v.mapped_loss_W_per_m].every(finite)&&v.min_C<=v.mean_C&&v.mean_C<=v.max_C&&v.mapped_loss_W_per_m>=0),'Неверные температуры');
  ok(t.phase_heat_balance?.length===3&&t.phase_heat_balance.every(v=>[v.source_W_per_m,v.outer_convection_W_per_m,v.outer_radiation_W_per_m].every(finite)),'Нет теплового баланса');
 }
 ok(c.station_link_losses_W?.length===R.length&&c.station_link_losses_W.every(a=>a.length===3&&a.every(v=>finite(v)&&v>=0)),'Неверные потери контактов');
 ok(near(c.metal_losses_W,sum(last.sections.map(s=>s.length_m*s.direct.losses_W_per_m.total)))&&near(c.link_losses_W,sum(c.station_link_losses_W.flat()))&&near(c.total_losses_W,c.metal_losses_W+c.link_losses_W)&&near(c.total_losses_W,e.total_losses_W)&&near(c.link_losses_W,e.contact_losses_W)&&near(c.main_source_power_W-c.total_losses_W,c.complete_power_residual_W)&&Math.abs(c.complete_power_residual_W)<.005*Math.max(1,c.total_losses_W),'Неверный баланс мощности');
 for(const [region,key] of [['main','max_conductor_C'],['shell','max_shell_C']])ok(near(e[key],Math.max(...last.sections.flatMap(s=>s.thermal.regions.filter(v=>v.region===region).map(v=>v.max_C)))),'Неверный максимум температуры');
 return r;
}
function validateSection(raw,s){
 const f=raw?.field;ok(raw?.schema==='ipb-femm-result-v2'&&f?.schema==='ipb-field-grid-v1'&&f.unit==='T'&&f.nx===121&&f.ny===61&&f.bounds_m?.length===4&&f.bounds_m.every(finite)&&f.bounds_m[0]<f.bounds_m[2]&&f.bounds_m[1]<f.bounds_m[3]&&f.values?.length===121*61&&f.values.every(v=>finite(v)&&v>=0)&&near(Math.max(...f.values),s.direct.field_grid_peak_T),'Неверное магнитное поле');return raw;
}
function mount(doc){
 const $=id=>doc.getElementById(id),status=$('ntStatus'),content=$('ntContent'),select=$('ntSelect'),ss=$('ntSection');
 const make=(tag,text,parent)=>{const el=doc.createElement(tag);if(text!==null)el.textContent=text;if(parent)parent.append(el);return el;};
 function table(id,heads,rows){const host=$(id);host.replaceChildren();const t=make('table',null,host),h=make('tr',null,make('thead',null,t));heads.forEach(v=>make('th',v,h));const b=make('tbody',null,t);for(const row of rows){const a=make('tr',null,b);row.forEach(v=>make('td',String(v),a));}}
 async function bytes(url,hash){const res=await fetch(url,{cache:'no-cache'});ok(res.ok,'HTTP '+res.status);const b=await res.arrayBuffer();ok(globalThis.crypto?.subtle,'SHA-256 требует HTTPS');const got=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b))).map(v=>v.toString(16).padStart(2,'0')).join('');ok(got===hash,'Контрольная сумма файла не совпадает');return b;}
 const parse=b=>JSON.parse(new TextDecoder().decode(b));
 const path=(e,rel)=>BASE+e.id+'/'+rel;
 const get=(e,rel)=>bytes(path(e,rel),e.files_sha256[rel]);
 function download(host,e,rel,label,type){const b=make('button',label,host);b.onclick=async()=>{b.disabled=true;$('ntDownloadStatus').textContent='Проверка файла…';try{const data=await get(e,rel);const url=URL.createObjectURL(new Blob([data],{type}));const a=make('a',null,doc.body);a.href=url;a.download=rel.split('/').at(-1);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),5000);$('ntDownloadStatus').textContent='SHA-256 файла подтверждён.';}catch(err){$('ntDownloadStatus').textContent='Файл не принят: '+err.message;}finally{b.disabled=false;}};return b;}
 function link(host,url,label){const a=make('a',label,host);a.href=url;}
 function scheme(net){const svg=$('ntScheme');svg.replaceChildren();const L=net.lengths_m,x=i=>65+590*i/L.length,y=i=>40+38*i,colors=['#e5b86a','#72c6a4','#82bdf1'];function el(tag,attrs,text){const v=doc.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attrs).forEach(([k,a])=>v.setAttribute(k,String(a)));if(text!==undefined)v.textContent=text;svg.append(v);}
 for(let i=0;i<3;i++){el('line',{x1:x(0),x2:x(L.length),y1:y(i),y2:y(i),stroke:colors[i],'stroke-width':3});el('text',{x:30,y:y(i)+4,fill:colors[i]},'ABC'[i]);}
 for(let k=0;k<=L.length;k++){el('text',{x:x(k),y:22,fill:'#c8dce8','text-anchor':'middle'},'У'+k);el('circle',{cx:x(k),cy:145,r:4,fill:'#dce7ed'});for(let i=0;i<3;i++)el('line',{x1:x(k)+i*3-3,x2:x(k),y1:y(i),y2:145,stroke:colors[i],'stroke-width':1.4});if(k<L.length)el('text',{x:(x(k)+x(k+1))/2,y:177,fill:'#d1e4ee','text-anchor':'middle'},fmt(L[k],2)+' м');}}
 function paint(raw){const c=$('ntMagnetic'),ctx=c.getContext('2d'),f=raw.field,[x0,y0,x1,y1]=f.bounds_m,W=c.width,H=c.height,scale=Math.min((W-120)/(x1-x0),(H-70)/(y1-y0)),w=(x1-x0)*scale,h=(y1-y0)*scale,ox=30+(W-100-w)/2,oy=20+(H-55-h)/2,peak=Math.max(...f.values),dx=w/(f.nx-1),dy=h/(f.ny-1);ctx.fillStyle='#0f2030';ctx.fillRect(0,0,W,H);ctx.save();ctx.beginPath();ctx.rect(ox,oy,w,h);ctx.clip();const color=v=>{const t=peak>0?Math.sqrt(v/peak):0;return 'hsl('+(220-220*t)+',85%,'+(28+25*t)+'%)';};for(let i=0;i<f.values.length;i++){ctx.fillStyle=color(f.values[i]);ctx.fillRect(ox+i%f.nx*dx-dx/2,oy+h-Math.floor(i/f.nx)*dy-dy/2,dx+1,dy+1);}ctx.restore();for(let i=0;i<100;i++){ctx.fillStyle=color(peak*(1-i/99));ctx.fillRect(W-60,oy+i*h/100,15,h/100+1);}ctx.fillStyle='#e8f1f8';ctx.font='12px sans-serif';ctx.fillText(fmt(peak*1000,4),W-58,oy-5);ctx.fillText('0 мТл',W-58,oy+h+17);ctx.fillText('x: '+fmt(x0,2)+' … '+fmt(x1,2)+' м; y: '+fmt(y0,2)+' … '+fmt(y1,2)+' м',ox,oy+h+20);}
 let entries=[],current=null,generation=0,sectionGeneration=0,urls=[];
 function clearFields(){for(const u of urls)URL.revokeObjectURL(u);urls=[];$('ntFields').hidden=true;$('ntTemperature').removeAttribute('src');$('ntDetail').removeAttribute('src');}
 async function renderSection(){
  const token=++sectionGeneration,rec=current;clearFields();if(!rec)return;
  const k=Number(ss.value),s=rec.r.history.at(-1).sections[k-1],e=rec.e,dir=pad(k)+'/';$('ntFieldStatus').textContent='Проверка файлов участка…';
  try{const [raw,temp,detail]=await Promise.all([get(e,dir+'section.json'),get(e,dir+'temperature.png'),get(e,dir+'metal-detail.png')]);if(token!==sectionGeneration||rec!==current)return;
   const data=validateSection(parse(raw),s);paint(data);
   for(const [id,b] of [['ntTemperature',temp],['ntDetail',detail]]){const u=URL.createObjectURL(new Blob([b],{type:'image/png'}));urls.push(u);$(id).src=u;}
   $('ntFieldInfo').textContent='Участок '+k+'; пик B RMS '+fmt(s.direct.field_grid_peak_T*1000,6)+' мТл (по выборке).';
   table('ntRegions',['Область','Мин., °C','Сред., °C','Макс., °C','Потери, Вт/м'],s.thermal.regions.map(r=>[r.phase+' / '+(r.region==='main'?'проводник':'оболочка'),fmt(r.min_C),fmt(r.mean_C),fmt(r.max_C),fmt(r.mapped_loss_W_per_m)]));
   table('ntHeat',['Фаза','Источник, Вт/м','Конвекция','Излучение'],s.thermal.phase_heat_balance.map(v=>[v.phase,fmt(v.source_W_per_m),fmt(v.outer_convection_W_per_m),fmt(v.outer_radiation_W_per_m)]));
   table('ntForces',['Область','Fx ср., Н/м','Fy ср., Н/м','Re Fx 2f','Im Fx 2f','Re Fy 2f','Im Fy 2f'],s.direct.forces.map(v=>[v.phase+' / '+v.region,...['Fx_dc_N_per_m','Fy_dc_N_per_m','Fx_2f_re_N_per_m','Fx_2f_im_N_per_m','Fy_2f_re_N_per_m','Fy_2f_im_N_per_m'].map(key=>fmt(v[key],6))]));
   const links=$('ntSectionLinks');links.replaceChildren();download(links,e,dir+'thermal-field.npz','Численное поле NPZ','application/octet-stream');download(links,e,dir+'section.json','Решение FEMM JSON','application/json');$('ntFields').hidden=false;$('ntFieldStatus').textContent='Участок '+k+' — файлы проверены.';
  }catch(err){if(token===sectionGeneration)$('ntFieldStatus').textContent='Поле не принято: '+err.message;}
 }
 function render(e,r){current={e,r};const h=r.history.at(-1),c=h.checks,net=r.requested_job.network,links=$('ntLinks');links.replaceChildren();download(links,e,'report.pdf','Скачать PDF','application/pdf');download(links,e,'request.json','Исходное задание JSON','application/json');download(links,e,'result.json','Полный результат JSON','application/json');link(links,'./index.html?restore='+encodeURIComponent('network-thermal:'+e.id)+'#calculate','Восстановить задание');link(links,'https://github.com/trashchenkov/ipb-studio/actions/runs/'+e.run_id,'Исходные артефакты');
 table('ntSummary',['Параметр','Значение'],[['Длина, м',fmt(e.length_m)],['Итераций',e.iterations],['Макс. T проводника, °C',fmt(e.max_conductor_C)],['Макс. T оболочки, °C',fmt(e.max_shell_C)],['Потери металла, кВт',fmt(c.metal_losses_W/1000)],['Потери контактов, кВт',fmt(c.link_losses_W/1000)],['Всего, кВт',fmt(c.total_losses_W/1000)]]);
 scheme(net);table('ntStations',['Узел','R A, мкОм','R B','R C','Потери, Вт'],net.links_microohm.map((v,i)=>['У'+i,...v.map(x=>fmt(x)),fmt(sum(c.station_link_losses_W[i]))]));
 table('ntSections',['Участок','м','I A, А RMS','I B','I C','Металл, Вт/м','Макс. T, °C'],h.sections.map(s=>[s.index,fmt(s.length_m),...s.direct.shell_current_rms_A.map(z=>fmt(mag(z))),fmt(s.direct.losses_W_per_m.total),fmt(Math.max(...s.thermal.regions.map(v=>v.max_C)))]));
 table('ntChecks',['Проверка','Невязка'],[['KCL, А',fmt(c.max_kcl_residual_A,9)],['KVL, отн.',fmt(Math.max(...c.section_loop_residual_relative),10)],['Баланс мощности, Вт',fmt(c.complete_power_residual_W,9)]]);
 table('ntHistory',['Итерация','Макс. невязка T, К','Макс. изменение потерь','Контакты, отн.'],r.history.map(v=>[v.iteration,fmt(Math.max(...v.sections.map(s=>s.thermal.temperature_residual_K)),8),v.sections.every(s=>finite(s.thermal.loss_relative_change))?fmt(Math.max(...v.sections.map(s=>s.thermal.loss_relative_change)),8):'—',fmt(v.checks.contact_loss_relative_change,8)]));
 $('ntRequest').textContent=JSON.stringify(r.requested_job,null,2);ss.replaceChildren();for(const s of h.sections){const o=make('option','Участок '+s.index+' — '+fmt(s.length_m)+' м',ss);o.value=String(s.index);}ss.onchange=renderSection;content.hidden=false;renderSection();}
 async function refresh(){const token=++generation;++sectionGeneration;current=null;clearFields();content.hidden=true;status.textContent='Загрузка выбранного расчёта…';try{const e=entries.find(v=>v.id===select.value);ok(e,'Выберите расчёт');const [raw,req]=await Promise.all([get(e,'result.json'),get(e,'request.json')]);if(token!==generation)return;const r=validateResult(e,parse(raw),parse(req));render(e,r);status.textContent='В архиве '+entries.length+' проверенных расчётов; выбран #'+e.run_id+'.';}catch(err){if(token===generation)status.textContent='Результат не принят: '+err.message;}}
 (async()=>{try{const res=await fetch(BASE+'index.json',{cache:'no-cache'});if(res.status===404){status.textContent='Опубликованных электротепловых расчётов пока нет.';return;}ok(res.ok,'HTTP '+res.status);entries=validateIndex(await res.json()).entries;if(!entries.length){status.textContent='Опубликованных электротепловых расчётов пока нет.';return;}for(const e of entries){const o=make('option','#'+e.run_id+' / '+e.case+' · '+fmt(e.length_m)+' м',select);o.value=e.id;}const wanted=new URLSearchParams(globalThis.location?.search||'').get('id');if(entries.some(e=>e.id===wanted))select.value=wanted;select.onchange=refresh;await refresh();}catch(err){status.textContent='Архив недоступен: '+err.message;}})();
}
return {validateIndex,validateResult,validateSection,mount};
});
