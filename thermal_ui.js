/* IPB Studio: saved coupled FEMM results and explicit fixed-loss estimates. */
(function(){
'use strict';
const byId=id=>document.getElementById(id);
const root=byId('thermalPanel');if(!root)return;
root.innerHTML=[
'<h3>Номинальный нагрев токопровода</h3>',
'<p class="note">Для каждой фазы отдельно рассчитываются температуры проводника и оболочки с конвекцией и излучением. <strong>Самосогласованный расчёт</strong> многократно запускает FEMM и обновляет сопротивление шести металлических областей по их температуре. <strong>Быстрая оценка</strong> в браузере использует постоянные потери выбранного результата.</p>',
'<div id="thermalSaved"></div>',
'<div class="grid2"><div>',
'<h3>Условия охлаждения для нового расчёта</h3>',
'<button id="thermalAgrawalPreset" type="button">Условия наружного примера Агравала</button>',
'<p class="note">Кнопка задаёт охлаждение и солнце из примера 31.1. Геометрия и потери быстрой оценки остаются от выбранного результата.</p>',
'<label class="field">Температура окружающего воздуха, °C<input id="thermalAmbient" type="number" min="-40" max="100" step="1" value="25"></label>',
'<label class="field">Расчёт конвекции<select id="thermalConvection"><option value="constant_h">Постоянные коэффициенты теплоотдачи</option><option value="agrawal_natural">Естественная конвекция по Агравалу</option></select></label>',
'<div id="thermalConstantH">',
'<label class="field">Эффективный коэффициент теплоотдачи в зазоре, Вт/(м²·К)<input id="thermalGapH" type="number" min="0.1" max="100" step="0.1" value="5"></label>',
'<label class="field">Коэффициент теплоотдачи снаружи оболочки, Вт/(м²·К)<input id="thermalOutH" type="number" min="0.1" max="100" step="0.1" value="10"></label>',
'</div>',
'<div id="thermalNatural" hidden><label class="field">Относительное атмосферное давление, p<input id="thermalPressure" type="number" min="0.01" step="0.01" value="1"></label><p class="note">p = 1 соответствует нормальному давлению. Модуль конвективного потока меняется как √p · |ΔT|¹·²⁵. Применение этой корреляции к зазору — приближение из примера; течение воздуха в зазоре не рассчитывается.</p></div>',
'<div class="twoCol"><label class="field">Излучательная способность проводника, ε<input id="thermalEc" type="number" min="0.01" max="1" step="0.01" value="0.3"></label><label class="field">Внутренней поверхности оболочки, ε<input id="thermalEsi" type="number" min="0.01" max="1" step="0.01" value="0.3"></label></div>',
'<label class="field">Наружной поверхности оболочки, ε<input id="thermalEs" type="number" min="0.01" max="1" step="0.01" value="0.65"></label>',
'<h3>Солнечный нагрев оболочки</h3>',
'<div class="twoCol"><label class="field">Солнечная облучённость, Вт/м²<input id="thermalSolar" type="number" min="0" step="50" value="0"></label><label class="field">Поглощательная способность, α<input id="thermalAbsorptivity" type="number" min="0" max="1" step="0.01" value="0.65"></label></div>',
'<label class="field">Площадь облучения на метр длины<select id="thermalSolarArea"><option value="projected">Проекция: D × 1 м</option><option value="agrawal_half_circumference">По Агравалу: πD/2 × 1 м</option></select></label>',
'<p class="note">D — наружный диаметр оболочки. Половина боковой поверхности — допущение книжного примера; при той же облучённости приток в π/2 раза больше, чем по проекционной площади. α для солнца задаётся независимо от ε для теплового излучения.</p>',
'<button id="thermalCompute" type="button">Быстрая оценка при фиксированных потерях</button>',
'<button id="thermalRestoreSettings" type="button" hidden style="margin-top:8px">Вернуть условия сохранённого расчёта</button>',
'</div><div>',
'<h3>Самосогласованный нагрев через FEMM</h3>',
'<p class="note">Геометрия, ток, схема оболочек и начальные температуры берутся из исходного задания выбранного результата. Условия охлаждения — из полей слева. Только номинальный режим; для КЗ стационарный расчёт отключён.</p>',
'<p id="thermalIterationNote" class="note">Остановка: изменение температуры ≤ 0,1 °C и относительное изменение потерь ≤ 0,1%; до 20 итераций. Если сходимость не достигнута или температура вышла за область модели, подтверждённый результат не публикуется.</p>',
'<div class="controls"><button id="thermalPrepareCoupled" class="primary" type="button">1. Подготовить задание</button><button id="thermalCopyCoupled" type="button" disabled>2. Скопировать JSON</button></div>',
'<p><a href="https://github.com/trashchenkov/ipb-studio/actions/workflows/unified-calculation.yml" target="_blank" rel="noopener noreferrer" style="color:#b5e7ff">3. Открыть запуск в GitHub ↗</a></p>',
'<p class="note">В GitHub нажмите <strong>Run workflow</strong>, выберите <code>main</code>, вставьте JSON в <code>job_json</code> и запустите. PDF и данные доступны в артефактах после проверки. Для архива сайта отметьте publish_result.</p>',
'<div id="thermalCoupledStatus" class="statusline" role="status" aria-live="polite">Выберите номинальный результат и подготовьте задание.</div>',
'<label id="thermalJobBox" class="field" hidden>Задание самосогласованного нагрева<textarea id="thermalJobJson" readonly spellcheck="false" style="display:block;background:#1c3248;color:#edf8ff;border:1px solid #48647a;border-radius:7px;padding:10px;margin-top:6px;width:100%;min-height:180px;resize:vertical;font:12px/1.45 monospace"></textarea></label>',
'<button id="thermalRefresh" type="button" style="margin-top:10px">Проверить опубликованные результаты</button>',
'<h3>Готовый наружный расчёт Агравала</h3>',
'<p class="note">Отдельный запуск использует точную дюймовую геометрию примера 31.1, ток 20 кА, 50 Гц, соединённые оболочки и сетку 2 мм. Воздух 48 °C, естественная конвекция, солнце 1100 Вт/м² по половине боковой поверхности; ε проводника / внутри / снаружи = 0,85 / 1 / 0,65. Внутренняя ε = 1 — явное предположение, она не задана в книге. Начальные 105/95 °C будут уточняться расчётом.</p>',
'<p><a href="https://github.com/trashchenkov/ipb-studio/actions/workflows/agrawal-outdoor.yml" target="_blank" rel="noopener noreferrer" style="color:#b5e7ff">Запустить наружный пример без вставки JSON ↗</a></p>',
'<p class="note">В GitHub выберите Run workflow → main → Run workflow. Этот готовый запуск не использует поля слева. Для собственных условий подготовьте JSON выше.</p>',
'</div></div>',
'<h3 style="margin-top:20px">Быстрая оценка при фиксированных потерях</h3>',
'<div class="statusline" id="thermalStatus" role="status" aria-live="polite"></div>',
'<div id="thermalTable" style="overflow-x:auto"></div>',
'<p class="note">Для наружного примера Агравала ε проводника = 0,85 и ε светло-серой наружной поверхности = 0,65. Эти литературные значения требуют проверки для изделия. Внутренняя ε = 1 в готовом режиме воспроизводит форму книжного приближения радиационного обмена; книга не задаёт это свойство оболочки. Внешнее покрытие не определяет ε внутренней поверхности.</p>',
'<p class="note">Окружающие излучающие поверхности приняты при температуре воздуха. Модель не учитывает теплопроводность вдоль линии, взаимный теплообмен соседних оболочек, течение воздуха в зазоре, вентиляцию полого проводника и теплоотвод через опоры. Самосогласованность по температуре и потерям не заменяет проверку условий охлаждения и экспериментальную валидацию.</p>'
].join('');
const fieldKeys={thermalAmbient:'ambient_C',thermalGapH:'h_gap_W_m2K',thermalOutH:'h_out_W_m2K',thermalEc:'eps_conductor',thermalEsi:'eps_shell_inner',thermalEs:'eps_shell',thermalPressure:'pressure_factor',thermalSolar:'solar_irradiance_W_m2',thermalAbsorptivity:'solar_absorptivity'};
const choiceKeys={thermalConvection:'convection_model',thermalSolarArea:'solar_area_model'};
let selectedId=null,preparedJob=null;
for(const id of Object.keys(fieldKeys))byId(id).addEventListener('input',()=>{invalidatePrepared('Условия охлаждения изменены. Подготовьте новое задание для пересчёта FEMM.');recompute();});
for(const id of Object.keys(choiceKeys))byId(id).addEventListener('change',()=>{syncCoolingFields();invalidatePrepared('Модель теплообмена изменена. Подготовьте новое задание для пересчёта FEMM.');recompute();});
byId('thermalAgrawalPreset').onclick=()=>{loadSettings({...window.IPBElectrothermal.DEFAULT_SETTINGS,ambient_C:48,convection_model:'agrawal_natural',pressure_factor:1,eps_conductor:.85,eps_shell_inner:1,eps_shell:.65,solar_irradiance_W_m2:1100,solar_absorptivity:.65,solar_area_model:'agrawal_half_circumference'});invalidatePrepared('Заданы условия наружного примера: воздух 48 °C, естественная конвекция и солнце. Геометрия и электрические параметры остаются от выбранного результата.');recompute();};
byId('thermalCompute').onclick=recompute;
byId('thermalPrepareCoupled').onclick=prepareCoupled;
byId('thermalCopyCoupled').onclick=copyCoupled;
byId('thermalRestoreSettings').onclick=()=>{const rec=window.IPBActiveResult;if(rec?.thermal){loadSettings(rec.thermal.settings);invalidatePrepared('Восстановлены условия сохранённого расчёта. Можно подготовить повторный запуск.');recompute();}};
byId('thermalRefresh').onclick=async()=>{const button=byId('thermalRefresh');button.disabled=true;try{byId('thermalCoupledStatus').textContent='Проверка GitHub Actions и опубликованных результатов…';await byId('refreshGitHubResults').onclick();byId('thermalCoupledStatus').textContent=byId('githubQuickStatus').textContent;}finally{button.disabled=false;}};
document.addEventListener('ipb-result-selected',selectResult);
function number(id){const el=byId(id),v=Number(el.value);if(el.value.trim()===''||!Number.isFinite(v))throw Error('Введите число: '+(el.closest?.('label')?.textContent?.trim()||id));return v;}
function fmt(x,n=2){return Number.isFinite(x)?x.toLocaleString('ru-RU',{minimumFractionDigits:n,maximumFractionDigits:n}):'—';}
function copy(value){return JSON.parse(JSON.stringify(value));}
function unsupportedGeometry(rec){const g=rec?.job?.geometry;return !!g&&((g.conductor_shape??'circular')!=='circular'||Object.hasOwn(g,'phase_centers_mm'));}
function isFault(rec){return !!(rec?.job?.fault_case||rec?.job?.electrical?.fault_phasors_rms_A);}
function cooling(){
 const natural=byId('thermalConvection').value==='agrawal_natural';
 const out=Object.fromEntries(Object.entries(choiceKeys).map(([id,key])=>[key,byId(id).value]));
 for(const [id,key] of Object.entries(fieldKeys)){
  if(natural&&['thermalGapH','thermalOutH'].includes(id))continue;
  out[key]=id==='thermalPressure'&&!natural?1:number(id);
 }
 return out;
}
function syncCoolingFields(){const natural=byId('thermalConvection').value==='agrawal_natural';byId('thermalConstantH').hidden=natural;byId('thermalNatural').hidden=!natural;}
function loadSettings(settings){const s={...window.IPBElectrothermal.DEFAULT_SETTINGS,...window.IPBElectrothermal.ENVIRONMENT_DEFAULTS,...settings};for(const [id,key] of Object.entries({...fieldKeys,...choiceKeys}))byId(id).value=s[key];syncCoolingFields();}
function paragraph(text,className='note'){const p=document.createElement('p');p.className=className;p.textContent=text;return p;}
function table(headers,rows){const t=document.createElement('table');t.className='table';const h=document.createElement('thead'),hr=document.createElement('tr');for(const value of headers){const th=document.createElement('th');th.textContent=value;hr.append(th);}h.append(hr);t.append(h);const b=document.createElement('tbody');for(const row of rows){const tr=document.createElement('tr');for(const value of row){const td=document.createElement('td');td.textContent=value;tr.append(td);}b.append(tr);}t.append(b);return t;}
function coolingDescription(s){
 const natural=s.convection_model==='agrawal_natural',sun=s.solar_irradiance_W_m2||0;
 return 'воздух '+fmt(s.ambient_C,1)+' °C; '+(natural?'естественная конвекция по Агравалу, p = '+fmt(s.pressure_factor):'постоянная теплоотдача в зазоре / снаружи '+fmt(s.h_gap_W_m2K,1)+' / '+fmt(s.h_out_W_m2K,1)+' Вт/(м²·К)')+'; ε проводника / внутри / снаружи '+fmt(s.eps_conductor)+' / '+fmt(s.eps_shell_inner)+' / '+fmt(s.eps_shell)+'; '+(sun>0?'солнце '+fmt(sun,0)+' Вт/м², α = '+fmt(s.solar_absorptivity)+', площадь '+(s.solar_area_model==='agrawal_half_circumference'?'πD/2 на метр':'D на метр'):'без солнечного притока')+'.';
}
function heatBalanceTable(rows){return table(['Фаза','Солнце → оболочка, Вт/м','Зазор: конвекция, Вт/м','Зазор: излучение, Вт/м','Наружу: конвекция, Вт/м','Наружу: излучение, Вт/м','h зазор / снаружи, Вт/(м²·К)'],rows.map(p=>[p.ph,fmt(p.solar_gain_W_per_m),fmt(p.gap_convection_W_per_m),fmt(p.gap_radiation_W_per_m),fmt(p.outer_convection_W_per_m),fmt(p.outer_radiation_W_per_m),fmt(p.h_gap_effective_W_m2K)+' / '+fmt(p.h_out_effective_W_m2K)]));}
function invalidatePrepared(message){preparedJob=null;byId('thermalJobJson').value='';byId('thermalJobBox').hidden=true;byId('thermalCopyCoupled').disabled=true;if(message)byId('thermalCoupledStatus').textContent=message;}
function selectResult(){const rec=window.IPBActiveResult;const criteria=(rec?.requested_job||rec?.job)?.thermal||{temperature_tolerance_C:.1,loss_relative_tolerance:.001,max_iterations:20};byId('thermalIterationNote').textContent='Остановка: изменение температуры ≤ '+fmt(criteria.temperature_tolerance_C,3)+' °C и относительное изменение потерь ≤ '+fmt(criteria.loss_relative_tolerance*100,3)+'%; до '+criteria.max_iterations+' итераций. При отсутствии сходимости или выходе температуры за область модели подтверждённый результат не публикуется.';if(rec?.id!==selectedId){selectedId=rec?.id||null;invalidatePrepared();if(rec?.thermal)loadSettings(rec.thermal.settings);byId('thermalCoupledStatus').textContent=rec?.thermal?'Загружен сохранённый самосогласованный расчёт. Условия охлаждения восстановлены; можно подготовить повторный запуск.':'Для нового самосогласованного расчёта задайте охлаждение и подготовьте задание.';}renderSaved(rec);recompute();}
function prepareCoupled(){
 try{
  const rec=window.IPBActiveResult;if(!rec)throw Error('Сначала выберите результат FEMM');if(isFault(rec))throw Error('Стационарный нагрев доступен только для номинального режима');if(unsupportedGeometry(rec))throw Error('Тепловая модель для новой геометрии пока не реализована');
  if(!window.IPBElectrothermal)throw Error('Не загрузился electrothermal.js; обновите страницу');
  const j=copy(rec.requested_job||rec.job);
  j.thermal={...window.IPBElectrothermal.DEFAULT_SETTINGS,...(j.thermal||{}),mode:'steady_coupled',...cooling()};
  preparedJob=window.IPBElectrothermal.validateJob(j);
  byId('thermalJobJson').value=JSON.stringify(preparedJob,null,2);byId('thermalJobBox').hidden=false;byId('thermalCopyCoupled').disabled=false;
  byId('thermalCoupledStatus').textContent='Задание подготовлено для выбранного результата «'+rec.label+'». Скопируйте JSON и запустите его в GitHub Actions. FEMM ещё не выполнялся.';
 }catch(error){invalidatePrepared('Задание не подготовлено: '+error.message);}
}
async function copyCoupled(){if(!preparedJob)return;const box=byId('thermalJobJson');try{if(!navigator.clipboard?.writeText)throw Error('Clipboard unavailable');await navigator.clipboard.writeText(box.value);byId('thermalCoupledStatus').textContent='JSON скопирован. В GitHub Actions вставьте его в job_json и нажмите Run workflow.';}catch(error){box.focus();box.select();const ok=document.execCommand?.('copy');byId('thermalCoupledStatus').textContent=ok?'JSON скопирован. Вставьте его в job_json в GitHub Actions.':'Задание выделено. Скопируйте Ctrl+C (на macOS — ⌘C) и вставьте в job_json в GitHub Actions.';}}
function renderSaved(rec){
 const out=byId('thermalSaved');out.replaceChildren();byId('thermalRestoreSettings').hidden=!rec?.thermal;
 if(!rec?.thermal)return;
 const t=rec.thermal,s=t.settings,last=t.history[t.history.length-1];
 const box=document.createElement('div');box.className='record';box.style.overflowX='auto';
 const title=document.createElement('h3');title.textContent='Сохранённый самосогласованный результат';box.append(title);
 box.append(paragraph('Сходимость подтверждена за '+t.iterations+' итераций. Потери последнего FEMM: '+fmt(last.total_loss_W_per_m)+' Вт/м; максимальная температурная невязка '+fmt(last.max_temperature_residual_C,4)+' °C; изменение потерь '+fmt(last.max_loss_relative_change*100,4)+'%.','success'));
 box.append(paragraph('Условия сохранённого расчёта: '+coolingDescription(s)+' Изменения полей ниже не изменяют этот результат.'));
 const rows=[...'ABC'].map(ph=>{const temp=t.final_temperatures_C[ph];return [ph,fmt(temp.conductor_C),fmt(temp.shell_C),fmt(rec.regions.find(r=>r.phase===ph&&r.region==='main').P_W_per_m),fmt(rec.regions.find(r=>r.phase===ph&&r.region==='shell').P_W_per_m)];});
 box.append(table(['Фаза','Т проводника, °C','Т оболочки, °C','Проводник, Вт/м','Оболочка, Вт/м'],rows));
 box.append(paragraph('Температуры в таблице получены из теплового баланса последней итерации. Сопротивления в последнем FEMM заданы при температурах входа этой итерации; расхождение ограничено указанной невязкой.'));
 if(last.heat_balance_by_phase){box.append(heatBalanceTable([...'ABC'].map(ph=>({ph,...last.heat_balance_by_phase[ph]}))));box.append(paragraph('Солнечный приток показан отдельно от электрических потерь FEMM. Для каждой фазы: тепло через зазор = потери проводника; отвод наружу = потери проводника + потери оболочки + солнце.'));}
 const history=document.createElement('details'),summary=document.createElement('summary');summary.textContent='История сходимости и температуры последнего FEMM';summary.style.cursor='pointer';history.append(summary);
 history.append(table(['Итерация','Потери, Вт/м','Невязка Т, °C','Изменение потерь, %','Невязка баланса, Вт/м'],t.history.map(h=>[h.iteration,fmt(h.total_loss_W_per_m),fmt(h.max_temperature_residual_C,4),h.max_loss_relative_change===null?'Первый расчёт':fmt(h.max_loss_relative_change*100,4),fmt(h.max_energy_residual_W_per_m,6)])));
 history.append(table(['Фаза','Вход FEMM: проводник, °C','Вход FEMM: оболочка, °C'],[...'ABC'].map(ph=>[ph,fmt(last.input_temperatures_C[ph].conductor_C,4),fmt(last.input_temperatures_C[ph].shell_C,4)])));
 box.append(history);out.append(box);
}
function recompute(){
 const stat=byId('thermalStatus'),out=byId('thermalTable'),rec=window.IPBActiveResult;
 byId('thermalPrepareCoupled').disabled=!rec||isFault(rec)||unsupportedGeometry(rec);byId('thermalCompute').disabled=!rec||isFault(rec)||unsupportedGeometry(rec);
 try{
   if(!rec){stat.textContent='Сначала выберите расчёт на вкладке «Результаты».';out.replaceChildren();return;}
   if(isFault(rec)){
     const message='Выбран аварийный гармонический расчёт. Стационарный нагрев отключён: он не определяет температуру за время КЗ. Выберите результат номинального режима.';
     stat.textContent=message;invalidatePrepared(message);out.replaceChildren();return;
   }
   if(!window.IPBThermal)throw Error('Не загрузился thermal.js; обновите страницу');
   const g=rec.job.geometry,common={conductor_d_mm:g.conductor_outer_diameter_mm,shell_d_mm:g.shell_outer_diameter_mm,shell_wall_mm:g.shell_wall_mm,...cooling()};
   const phases=[];
   for(const ph of 'ABC'){
     const Pmain=rec.regions.find(r=>r.phase===ph&&r.region==='main'),Pshell=rec.regions.find(r=>r.phase===ph&&r.region==='shell');
     if(!Pmain||!Pshell)throw Error('В результате отсутствуют потери фазы '+ph);
     const row=window.IPBThermal.solve({...common,P_conductor_W_per_m:Pmain.P_W_per_m,P_shell_W_per_m:Pshell.P_W_per_m});phases.push({ph,pc:Pmain.P_W_per_m,ps:Pshell.P_W_per_m,...row});
   }
   const anyHigh=phases.some(r=>r.validity!=='ILLUSTRATIVE');
   stat.textContent='Потери взяты из выбранного расчёта «'+rec.label+'» и зафиксированы. Это быстрый пересчёт теплового баланса; FEMM при введённых условиях охлаждения не запускался. '+(anyHigh?'Температуры вышли за рекомендованную область этой упрощённой модели.':'');
   out.replaceChildren(table(['Фаза','Проводник, Вт/м','Оболочка, Вт/м','Т проводника, °C','Т оболочки, °C','Перегрев проводника, K'],phases.map(p=>[p.ph,fmt(p.pc),fmt(p.ps),fmt(p.T_conductor_C),fmt(p.T_shell_C),fmt(p.conductor_rise_K)])));
   out.append(heatBalanceTable(phases));
   out.append(paragraph('Солнечный приток не входит в электрические потери. Баланс оболочки: отвод наружу = потери проводника + потери оболочки + солнце.'));
   const temperatures=rec.job.materials.phase_temperatures_C;
   const description=temperatures?[...'ABC'].map(ph=>ph+': '+fmt(temperatures[ph].conductor_C,1)+' / '+fmt(temperatures[ph].shell_C,1)+' °C').join('; '):fmt(rec.job.materials.conductor_C,1)+' / '+fmt(rec.job.materials.shell_C,1)+' °C для всех фаз';
   out.append(paragraph('Температуры проводника / оболочки, при которых FEMM вычислил эти потери: '+description+'. Новая быстрая оценка не меняет сохранённые данные и не подтверждает самосогласованность.'));
 }catch(error){stat.textContent='Быстрая тепловая оценка недоступна: '+error.message;out.replaceChildren();}
}
syncCoolingFields();selectResult();
})();
