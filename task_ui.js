/* Guided engineering tasks. Existing editors remain the source of job data. */
(function(root,factory){
 const api=factory(root);if(typeof module==='object'&&module.exports)module.exports=api;
})(globalThis,function(root){
'use strict';
const tasks=[
 {id:'harmonic',title:'Магнитное поле, потери и силы',summary:'Номинальный ток, наведённые токи оболочек, B и погонные нагрузки.',kind:'femm',target:'jobBaseParameters',result:'Магнитная карта, токи, потери, интегральные силы.',limit:'Температуры заданы. Силы — не механическая прочность.'},
 {id:'distributed',title:'Температурное поле',summary:'Нагрев металлов и распределение температуры по сечению.',kind:'distributed',target:'distributedPanel',result:'Поля, средние и максимальные температуры, история итераций.',limit:'Эффективный k и лучистый обмен; без CFD.'},
 {id:'lumped',title:'Средние температуры и солнце',summary:'Двухузловой тепловой баланс круглого проводника и оболочки.',route:'lumped',result:'Средние температуры, оценка при фиксированных потерях или связанный FEMM.',limit:'Круг в ряду; используется выбранный номинальный результат.'},
 {id:'fault',title:'Короткое замыкание',summary:'Схема повреждения, оценочные токи, силы и кратковременный нагрев.',route:'fault',result:'Приближённая оценка и отдельный гармонический FEMM.',limit:'Круг в ряду; не проверка стойкости по нормам.'},
 {id:'network',title:'Продольные связи оболочек',summary:'Токи и потери участков ABC с конечными сопротивлениями связей.',kind:'network',network:'shell',target:'networkPanel',result:'Токи оболочек, потери и поля участков.',limit:'Заданные температуры; без трёхмерных торцевых полей.'},
 {id:'return',title:'Связи с металлической шиной G',summary:'Продольная цепь ABC + G, токи и потери шины.',kind:'network',network:'return',target:'networkPanel',result:'Токи и потери оболочек и шины, поля участков.',limit:'G — металлический путь, без грунтовых токов.'},
 {id:'network-thermal',title:'Нагрев продольной сети ABC',summary:'Электротепловое согласование при разных условиях участков.',kind:'network-thermal',network:'shell',target:'coupledNetworkPanel',result:'Поля, температуры и потери каждого участка.',limit:'Без тепла контактов, осевого переноса и CFD.'},
 {id:'return-thermal',title:'Нагрев сети ABC + G',summary:'Совместный расчёт оболочек, проводников и металлической шины.',kind:'return-thermal',network:'return',target:'coupledNetworkPanel',result:'Температуры фаз и G, токи и потери по участкам.',limit:'Без грунта, контактного нагрева, осевого переноса и CFD.'}
];
function taskFromContext(c){
 if(!c)return null;
 if(c.kind==='femm')return c.special==='fault'?'fault':c.special==='thermal'?'lumped':'harmonic';
 if(c.kind==='network')return c.network==='return'?'return':'network';
 return tasks.some(t=>t.id===c.kind)?c.kind:null;
}
function isRoundRow(g){return !!g&&(g.conductor_shape||'circular')==='circular'&&!Object.hasOwn(g,'phase_centers_mm');}
function requiresReset(t,c){return !!(t.kind&&c?.special);}
function panelsFor(id){
 const network=['network','return','network-thermal','return-thermal'].includes(id);
 return {distributedPanel:id==='distributed',networkPanel:network,
  coupledNetworkPanel:['network-thermal','return-thermal'].includes(id),faultModule:id==='fault'};
}
const api={tasks,taskFromContext,isRoundRow,requiresReset,panelsFor};
if(!root.document)return api;
const d=root.document,$=id=>d.getElementById(id);
function node(tag,txt,attrs={}){
 const e=d.createElement(tag);if(txt!==null)e.textContent=txt;
 for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);return e;
}
function jump(id){
 const e=$(id);if(!e)return;
 if(e.tagName==='DETAILS')e.open=true;
 for(let p=e.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;
 e.scrollIntoView({block:'start',behavior:'auto'});
 const focus=e.querySelector('h2,h3,summary')||e;
 if(!focus.hasAttribute('tabindex'))focus.setAttribute('tabindex','-1');
 focus.focus({preventScroll:true});
}
function chooseSelect(id,val){
 const e=$(id);if(e.value===val)return;
 e.value=val;e.dispatchEvent(new Event('change',{bubbles:true}));
}
function context(){return root.IPBTaskContext?.();}
function boot(){
 const host=$('engineeringTaskChooser');if(!host)return;
 const grid=$('engineeringTaskGrid'),current=$('engineeringCurrentTask'),status=$('engineeringTaskStatus'),actions=$('engineeringTaskActions');
 const buttons=new Map();
 let pending=null,routeOverride=null;
 const allPanels=$('showAllCalculationPanels'),panelStatus=$('engineeringPanelScope');
 function applyPanels(){
  const id=routeOverride||taskFromContext(context());
  const filtered=!allPanels.checked&&!!id,visible=panelsFor(id);
  for(const [key,on]of Object.entries(visible))$(key).hidden=filtered&&!on;
  panelStatus.textContent=filtered?'Показаны модули выбранной задачи. Остальные настройки сохранены; их можно открыть переключателем выше.':'Показаны все расчётные модули.';
 }
 allPanels.addEventListener('change',applyPanels);
 $('quickFaultLink')?.addEventListener('click',e=>{e.preventDefault();routeOverride='fault';allPanels.checked=false;applyPanels();jump('faultModule');});
 function focusTask(id){routeOverride=id;allPanels.checked=false;applyPanels();}
 function action(label,fn){const b=node('button',label,{type:'button'});b.addEventListener('click',fn);actions.append(b);return b;}
 function clearActions(){actions.replaceChildren();}
 function sync(){
  const c=context(),id=taskFromContext(c);
  const item=tasks.find(t=>t.id===id);
  current.textContent=item?'Текущий тип задания: '+item.title+'.':'Текущий тип задания уточняется.';
  for(const [key,b]of buttons)b.classList.toggle('task-current',key===id);
  applyPanels();
 }
 function explain(t,message){
  status.textContent=message||('Что получим: '+t.result+' Ограничение: '+t.limit);
 }
 function route(t,reset=false){
  pending=null;clearActions();
  const c=context();
  if(!c){explain(t,'Не удалось прочитать состояние редактора. Используйте прежний выбор модели.');return;}
  if(requiresReset(t,c)&&!reset){
   pending=t;
   explain(t,'Сейчас восстановлено '+(c.special==='fault'?'аварийное':'сосредоточенное тепловое')+' задание. Для этой задачи нужна обычная номинальная постановка. Параметры геометрии и материалов сохранятся, специальные фазоры или тепловое задание будут удалены только по вашему подтверждению.');
   action('Вернуться к номинальному заданию',()=>{const chosen=pending;if(!chosen)return;$('singlePassJob').click();route(chosen,true);});
   action('Оставить прежнее задание',()=>{pending=null;clearActions();explain(t,'Исходное задание сохранено без изменений.');sync();});
   return;
  }
  if(t.route==='fault'){
   focusTask('fault');
   if(!isRoundRow(c.geometry)){
    explain(t,'Оценка КЗ и аварийный FEMM поддерживают только круглый проводник в ряду. Текущая геометрия не изменена.');
    action('Открыть конструкцию',()=>d.querySelector('[data-page="design"]').click());
    action('Посмотреть модель КЗ',()=>jump('faultModule'));
   }else{
    explain(t,'Выберите схему повреждения в блоке КЗ. Его кнопки подготавливают отдельное аварийное задание; текущий номинальный JSON не заменяется автоматически.');
    action('Открыть схему КЗ',()=>jump('faultModule'));
   }
   return;
  }
  if(t.route==='lumped'){
   focusTask('lumped');
   explain(t,'Сосредоточенный нагрев строится по выбранному сохранённому номинальному FEMM-результату, а не по несохранённой геометрии. Выберите круг в ряду, затем задайте охлаждение.');
   action('Выбрать исходный результат',()=>{d.querySelector('[data-page="results"]').click();jump('resultSelectionCard');});
   action('Открыть тепловую панель',()=>{d.querySelector('[data-page="results"]').click();jump('thermalPanel');});
   return;
  }
  // Select the intended existing editor. No automatic copying or submission.
  routeOverride=null;allPanels.checked=false;
  if(t.network)chooseSelect('networkMode',t.network);
  chooseSelect('unifiedKind',t.kind);
  if(t.target==='distributedPanel')$('distributedPanel').open=true;
  if(t.network)$('networkPanel').open=true;
  if(t.target==='coupledNetworkPanel')$('coupledNetworkPanel').open=true;
  // Do not auto-fill cooling, reset geometry or rewrite section arrays.
  explain(t);
  action('Общие электрические параметры',()=>jump('jobBaseParameters'));
  if(t.target!=='jobBaseParameters')action('Настройки выбранной задачи',()=>jump(t.target));
  action('Подготовка и запуск',()=>jump('jobLaunchCard'));
  sync();
 }
 for(const t of tasks){
  const b=node('button',null,{type:'button','data-engineering-task':t.id,class:'engineering-task'});
  b.append(node('strong',t.title),node('span',t.summary),node('small',t.limit));
  b.addEventListener('click',()=>route(t));grid.append(b);buttons.set(t.id,b);
 }
 sync();
 const scope=$('unifiedScope');
 new MutationObserver(sync).observe(scope,{childList:true,subtree:true,characterData:true});
 $('unifiedKind').addEventListener('change',()=>{routeOverride=null;sync();});$('networkMode').addEventListener('change',()=>{routeOverride=null;sync();});
}
if(d.readyState==='loading')d.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
return api;
});
