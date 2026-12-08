/* Tables are the default editor; exact JSON remains available for advanced use.
 * A null G link is created only by an explicit open-contact checkbox. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.IPBNetworkEditor=api;})(globalThis,function(){
'use strict';
const clone=x=>JSON.parse(JSON.stringify(x)),finite=x=>typeof x==='number'&&Number.isFinite(x);
const retDefault={center_mm:[0,-2200],radius_mm:25,rho20_ohm_m:1.724e-8,alpha_per_K:.00393,temperature_C:75};
const fields=['networkGX','networkGY','networkGR','networkGRho','networkGAlpha','networkGT'];
const ensure=(x,s)=>{if(!x)throw Error(s);};
const resistance=x=>finite(x)&&x>=0&&x<=1e8;
function validate(s){
 const {L,R,G,ret}=s;
 ensure(Array.isArray(L)&&L.length>=1&&L.length<=6&&L.every(v=>finite(v)&&v>0)&&L.reduce((a,b)=>a+b,0)<=10000,'Длины: 1–6 положительных участков, суммарно до 10 000 м.');
 ensure(Array.isArray(R)&&R.length===L.length+1&&R.every(row=>Array.isArray(row)&&row.length===3&&row.every(resistance)),'Для каждого узла нужны три сопротивления ABC от 0 до 10⁸ мкОм.');
 ensure(Array.isArray(G)&&G.length===R.length&&G.every(v=>v===null||resistance(v)),'Для каждого узла нужна связь G или null.');
 ensure(ret&&Object.keys(ret).sort().join(',')==='alpha_per_K,center_mm,radius_mm,rho20_ohm_m,temperature_C'&&Array.isArray(ret.center_mm)&&ret.center_mm.length===2&&ret.center_mm.every(finite)&&['radius_mm','rho20_ohm_m','alpha_per_K','temperature_C'].every(k=>finite(ret[k]))&&ret.radius_mm>0&&ret.rho20_ohm_m>0&&ret.alpha_per_K>=0&&ret.temperature_C>-273.15&&1+ret.alpha_per_K*(ret.temperature_C-20)>0,'Проверьте координаты и свойства возвратной шины.');
 return s;
}
function resize(s,n){
 validate(s);ensure(Number.isInteger(n)&&n>=1&&n<=6,'Число участков: 1–6');
 const L=Array.from({length:n},(_,i)=>s.L[i]??50),R=[clone(s.R[0])],G=[s.G[0]];
 for(let i=1;i<n;i++){R.push(i<s.L.length?clone(s.R[i]):[0,0,0]);G.push(i<s.L.length?s.G[i]:null);}
 R.push(clone(s.R.at(-1)));G.push(s.G.at(-1));
 return validate({L,R,G,ret:clone(s.ret)});
}
let active=null;
function mount(doc,onChange){
 const $=id=>doc.getElementById(id);
 const raw=['networkLengths','networkLinks','networkReturnLinks','networkReturnPath'],mode=$('networkMode'),count=$('networkSectionCount');
 const status=$('networkStatus'),lengths=$('networkLengthTable'),contacts=$('networkContactTable');
 let state=null,refs=null;
 const tag=(name,text,host)=>{const a=doc.createElement(name);if(text!==null)a.textContent=text;if(host)host.append(a);return a;};
 const number=(host,value,id,label)=>{const a=tag('input',null,host);a.type='number';a.step='any';a.id=id;a.value=value;a.setAttribute('aria-label',label);a.style.minWidth='70px';a.style.width='100%';a.addEventListener('input',commit);return a;};
 const readNum=a=>a.value.trim()===''?NaN:Number(a.value);
 function parseRaw(){return validate({L:JSON.parse($(raw[0]).value),R:JSON.parse($(raw[1]).value),G:JSON.parse($(raw[2]).value),ret:JSON.parse($(raw[3]).value)});}
 function buttons(disabled){$('exportNetworkJob').disabled=disabled;$('exportReturnNetworkJob').disabled=disabled;}
 function write(s){raw.forEach((id,i)=>$(id).value=JSON.stringify([s.L,s.R,s.G,s.ret][i]));}
 function invalidate(){onChange();buttons(true);}
 function table(host,heads){host.replaceChildren();const t=tag('table',null,host),h=tag('tr',null,tag('thead',null,t));heads.forEach(v=>tag('th',v,h));return tag('tbody',null,t);}
 function setMode(){const ret=mode.value==='return';$('networkReturnFields').hidden=!ret;$('networkReturnActions').hidden=!ret;$('networkShellActions').hidden=ret;}
 function render(s){
  state=clone(s);count.value=String(s.L.length);setMode();
  const ret=mode.value==='return';refs={L:[],R:[],G:[],open:[]};
  const b=table(lengths,['Участок','Длина, м']);
  s.L.forEach((v,i)=>{const row=tag('tr',null,b);tag('td',String(i+1),row);refs.L.push(number(tag('td',null,row),v,'networkL'+i,'Длина участка '+(i+1)));});
  const c=table(contacts,['Узел','A','B','C',...(ret?['G','Разомкн. G']:[])]);
  s.R.forEach((v,i)=>{
   const row=tag('tr',null,c);tag('td',i===0?'Начало':i===s.L.length?'Конец':'У'+i,row);
   refs.R.push(v.map((a,k)=>number(tag('td',null,row),a,'networkR'+i+'-'+k,'Узел '+i+', оболочка '+['A','B','C'][k])));
   if(ret){
    const g=number(tag('td',null,row),s.G[i]??0,'networkG'+i,'Сопротивление G, узел '+i);
    const open=tag('input',null,tag('td',null,row));open.type='checkbox';open.id='networkOpenG'+i;open.checked=s.G[i]===null;open.setAttribute('aria-label','Разомкнут G, узел '+i);g.disabled=open.checked;
    open.addEventListener('change',()=>{g.disabled=open.checked;commit();});
    refs.G.push(g);refs.open.push(open);
   }
  });
  [s.ret.center_mm[0],s.ret.center_mm[1],s.ret.radius_mm,s.ret.rho20_ohm_m,s.ret.alpha_per_K,s.ret.temperature_C].forEach((v,i)=>$(fields[i]).value=v);
  $('networkTotalLength').textContent='Физическая длина: '+s.L.reduce((a,b)=>a+b,0).toLocaleString('ru-RU',{maximumFractionDigits:6})+' м';
  write(s);buttons(false);
 }
 function commit(){
  if(!refs)return null;
  try{
   const ret=mode.value==='return',v=fields.map(id=>readNum($(id)));
   const s=validate({L:refs.L.map(readNum),R:refs.R.map(row=>row.map(readNum)),G:ret?refs.G.map((a,i)=>refs.open[i].checked?null:readNum(a)):clone(state.G),ret:ret?{center_mm:v.slice(0,2),radius_mm:v[2],rho20_ohm_m:v[3],alpha_per_K:v[4],temperature_C:v[5]}:clone(state.ret)});
   state=clone(s);write(s);onChange();buttons(false);
   $('networkTotalLength').textContent='Физическая длина: '+s.L.reduce((a,b)=>a+b,0).toLocaleString('ru-RU',{maximumFractionDigits:6})+' м';
   return s;
  }catch(e){invalidate();status.textContent=e.message;return null;}
 }
 function sync(){try{render(parseRaw());return true;}catch(e){invalidate();status.textContent='JSON не принят: '+e.message;return false;}}
 // Raw edits do not silently get replaced by stale table data.
 raw.forEach(id=>$(id).addEventListener('input',()=>{invalidate();status.textContent='JSON изменён. Нажмите «Применить JSON к таблицам».';}));
 $('networkApplyRaw').onclick=()=>{if(sync())onChange();};
 fields.forEach(id=>$(id).addEventListener('input',commit));
 count.onchange=()=>{const n=Number(count.value),s=commit();if(!s){count.value=String(state.L.length);return;}try{render(resize(s,n));onChange();}catch(e){count.value=String(state.L.length);status.textContent=e.message;}};
 mode.onchange=()=>{if(sync())onChange();};
 active={sync};sync();return active;
}
return {mount,sync:()=>active?.sync(),resize,validate,retDefault};
});
