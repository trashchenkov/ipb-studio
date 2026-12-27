/* Finite alternatives under independent specification limits.
 * Keep FEMM geometry and manufacturer ratings separate; only the order
 * relations and the threshold grid are shared. */
(function(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.IPBJoint = api;
})(globalThis, function() {
  'use strict';
  const strategies = {
    pareto: 'Исходное Парето',
    separate: 'Парето и запас по каждой оси',
    feasible: 'Минимум для выполнимости',
    optimal: 'Минимум для сохранения фронта'
  };
  const labels = {
    full: 'Весь фронт сохранён', partial: 'Часть фронта сохранена',
    feasible: 'Остались только допустимые', empty: 'Решение потеряно', none: 'Нет решения в полном списке',
    absent: 'При исходных требованиях не было допустимых конструкций'
  };
  const rounded = value => {
    const n = Number(value.toPrecision(12));
    return Number.isFinite(n) ? n : value;
  };
  const le = (a,b,scale=0) => a <= b || a-b <= 16*Number.EPSILON*Math.max(Math.abs(a),Math.abs(b),scale);
  const same = (a,b) => a.length === b.length && a.every((v,i) => v === b[i]);
  const dominates = (a,b) => a.every((v,i) => v <= b[i]) && a.some((v,i) => v < b[i]);
  const front = (rows, key) => rows.filter(b => !rows.some(a => dominates(a[key],b[key])));
  const unique = (rows, key) => rows.filter((b,i) => rows.findIndex(a => same(a[key],b[key])) === i);
  const names = rows => rows.map(d => d.name);

  // The axis is displayed in ascending physical units. q is the first
  // feasible bin in tight-to-loose order, so smaller is always better.
  function partition(axis, designs, k) {
    const lower = axis.direction === 'max';
    const sorted = designs.slice().sort((a,b) => (a.limits[k]-b.limits[k])*(lower ? -1 : 1));
    const bounds = [];
    for (const d of sorted) {
      const v = d.limits[k], last = bounds.at(-1);
      const tied = bounds.length && (lower ? le(last,v,d.scale?.[k]) : le(v,last));
      if (!tied) bounds.push(v);
      d.q[k] = bounds.length - 1;
    }
    const bins = bounds.map((v,i) => {
      const next = bounds[i+1];
      return {from:lower ? next ?? 0 : v, to:lower ? v : next ?? null,
        includeFrom:!lower || next === undefined, includeTo:lower, level:i};
    });
    if (lower || bounds[0] > 0) bins.unshift({
      from:lower ? bounds[0] : 0, to:lower ? null : bounds[0],
      includeFrom:!lower && !axis.positive, includeTo:false, level:-1
    });
    if (lower) bins.reverse();
    return {...axis, bins};
  }

  function build(axes, objectives, inputs, initialNames) {
    if (![2,3].includes(axes.length) || !objectives.length || !inputs.length ||
        new Set(names(inputs)).size !== inputs.length ||
        [...axes,...objectives].some(a => !['min','max'].includes(a.direction)))
      throw Error('Для совместной проверки нужны две или три оси, критерии и различимые конструкции.');
    const designs = inputs.map(d => {
      if (!d.name || d.values.length !== objectives.length || d.limits.length !== axes.length ||
          !d.values.every(Number.isFinite) || d.limits.some((v,k) =>
            !Number.isFinite(v) || v < 0 || (v === 0 && axes[k].positive)))
        throw Error('Для совместной проверки требуются полные данные.');
      return {...d, q:[], f:d.values.map((n,k) => rounded(n)*(objectives[k].direction === 'max' ? -1 : 1))};
    });
    const dimensions = axes.map((a,i) => partition(a, designs, i));
    for (const d of designs) d.qf = d.q.concat(d.f);

    // Every minimal joint vector has a witness: the limits equal to its q.
    // Among equal q prefer an efficient representative, without discarding
    // other efficient objective vectors from the optimal cover.
    const optimal = unique(front(designs,'qf'),'qf');
    const feasible = unique(front(optimal,'q'),'q');
    const active = initialNames ? designs.filter(d => initialNames.includes(d.name)) : designs;
    const pareto = front(active,'f');
    const separate = new Set(pareto);
    for (let k=0; k<axes.length && active.length; k++) {
      const level = Math.min(...active.map(d => d.q[k]));
      if (![...separate].some(d => d.q[k] === level))
        separate.add(front(active.filter(d => d.q[k] === level),'qf')[0]);
    }
    const sets = {pareto:names(pareto), separate:names([...separate]),
      feasible:names(feasible), optimal:names(optimal)};
    const count = dimensions.reduce((p,d) => p*d.bins.length,1);
    const study = {axes:dimensions, objectives, designs, initial:names(active), sets, count};
    // The covers above are exact even when the full cross product is large.
    if (count * designs.length * designs.length <= 16000000) study.summary = summarize(study);
    return study;
  }

  function locate(study, limits) {
    return study.axes.map((axis,i) => {
      const x = limits[i];
      if (x == null) return axis.direction === 'max' ? 0 : axis.bins.length-1;
      if (!Number.isFinite(x) || x < 0 || (axis.positive && x === 0))
        throw Error('Проверьте пределы требований.');
      const lower = axis.direction === 'max';
      const allowed = study.designs.filter(d => lower ? le(x,d.limits[i],d.scale?.[i]) : le(d.limits[i],x));
      const level = Math.max(-1, ...allowed.map(d => d.q[i]));
      return axis.bins.findIndex(b => b.level === level);
    });
  }

  function cell(study, coords) {
    if (coords.length !== study.axes.length || coords.some((j,k) => !Number.isInteger(j) || !study.axes[k].bins[j]))
      throw Error('Недопустимый индекс интервала.');
    const levels = coords.map((v,k) => study.axes[k].bins[v].level);
    const valid = study.designs.filter(d => d.q.every((v,k) => v <= levels[k]));
    const frontier = front(valid,'f');
    const best = unique(frontier,'f');
    const outcomes = {};
    for (const [key,set] of Object.entries(study.sets)) {
      const kept = valid.filter(d => set.includes(d.name));
      const matched = best.filter(b => kept.some(d => same(b.f,d.f))).length;
      const status = !valid.length ? 'none' : !set.length ? 'absent' : !kept.length ? 'empty' :
        matched === best.length ? 'full' : matched ? 'partial' : 'feasible';
      outcomes[key] = {status, kept:names(kept)};
    }
    return {feasible:names(valid), frontier:names(frontier), outcomes};
  }

  function* coordinates(study, depth) {
    const [a,b,c] = study.axes;
    const layers = !c ? [null] : depth === undefined ? c.bins.keys() : [depth];
    for (const z of layers) for (const i of a.bins.keys()) for (const j of b.bins.keys())
      yield c ? [i,j,z] : [i,j];
  }

  function summarize(study) {
    const total = {possible:0};
    for (const key of Object.keys(strategies)) total[key] = {full:0,partial:0,feasible:0,empty:0,absent:0};
    for (const coords of coordinates(study)) {
      const result = cell(study,coords);
      if (!result.feasible.length) continue;
      total.possible++;
      for (const [key,answer] of Object.entries(result.outcomes)) total[key][answer.status]++;
    }
    return total;
  }

  // Manufacturer data are independent of FEMM. Only compare within one
  // voltage/current group. Values are per phase at that group's rated current.
  const source = 'https://www.zeim.ru/production/cat/catalogue/abs-zeim-tokoprovodi.pdf';
  // [electrodynamic withstand kA, support length L mm, kg/m per phase (max), W/m per phase]
  const groups = [
    {series:'ТЭНЕ-10-4000', page:8, example:[150,1600], goal:'mass',
      rows:[[128,1520,26,330],[180,1520,30,330],[250,1640,30,330],[300,1640,26,330]]},
    {series:'ТЭНЕ-20-2000', page:9, example:[350,2600], goal:'loss',
      rows:[[300,2400,65,50],[375,2500,65,60],[560,2800,95,50]]},
    {series:'ТЭНЕ-20-5000', page:9, example:[320,2500], goal:'loss',
      rows:[[250,2500,65,280],[300,2500,65,280],[375,2500,65,280]]}
  ];
  const catalogAxes = [
    {key:'dynamic', label:'Требуемая электродинамическая стойкость, кА', direction:'max'},
    {key:'support', label:'Максимальная длина балки L, мм', direction:'min',positive:true}
  ];
  const mass = {key:'mass',direction:'min',label:'Верхняя граница массы, кг/(м·фазу)'};
  const loss = {key:'loss',direction:'min',label:'Номинальные потери, Вт/(м·фазу)'};
  function catalogStudy(group, objective = group.goal) {
    const targets = [mass,loss].filter(o => o.key === objective || objective === 'both');
    const data = group.rows.map(([ka,L,m,p]) => ({
      name:group.series + '-' + ka, limits:[ka,L], values:targets.map(o => o.key === 'mass' ? m : p),
      massBoundKgPerMeterPhase:m, nominalLossWPerMeterPhase:p
    }));
    return {...build(catalogAxes,targets,data), source, pages:[6,group.page],climate:'УХЛ1'};
  }

  const format = n => n.toLocaleString('ru-RU',{maximumSignificantDigits:13});
  function range(b) {
    if (b.to === null) return (b.includeFrom ? '≥ ' : '> ') + format(b.from);
    return (b.includeFrom ? '[' : '(') + format(b.from) + ' … ' + format(b.to) + (b.includeTo ? ']' : ')');
  }

  function matrixCSV(study, depth) {
    const keys = Object.keys(strategies);
    const lines = [[...study.axes.map(a => a.label), 'Критерии','Допустимы','Фронт',
      ...keys.flatMap(k => [strategies[k], 'Остались', 'Результат'])]];
    for (const coords of coordinates(study,depth)) {
      const res = cell(study,coords);
      lines.push([...coords.map((v,k) => range(study.axes[k].bins[v])),
        study.objectives.map(a => a.label).join(' | '),res.feasible.join(' | '),res.frontier.join(' | '),
        ...keys.flatMap(k => [study.sets[k].join(' | '),res.outcomes[k].kept.join(' | '),
          labels[res.outcomes[k].status]])]);
    }
    const quote = value => '"' + value.replaceAll('"','""') + '"';
    return '\uFEFF' + lines.map(line => line.map(quote).join(';')).join('\r\n') + '\r\n';
  }

  function element(doc, tag, text='', cls='') {
    const el = doc.createElement(tag);
    el.textContent = text;
    el.className = cls;
    return el;
  }

  function selectField(doc, label, options, value) {
    const field = element(doc,'label',label,'field');
    const select = element(doc,'select');
    options.forEach(([key,caption]) => {
      const opt = element(doc,'option',caption);
      opt.value = key;
      select.append(opt);
    });
    select.value = String(value);
    field.append(select);
    return {field,select};
  }

  function render(container, study, limits, download) {
    const doc = container.ownerDocument;
    const make = (...args) => element(doc,...args);
    const box = make('div','','joint');
    box.dataset.joint = '';
    container.append(box);
    const [y,x,z] = study.axes;
    const coords = locate(study,limits);
    const keys = Object.keys(strategies);
    const summary = study.summary;
    const sets = make('div','','joint-sets');
    for (const k of ['feasible','optimal']) {
      const card = make('div');
      card.append(make('strong',strategies[k] + ' · ' + study.sets[k].length + ' из ' + study.designs.length),
        make('div',study.sets[k].join(', '),'note'));
      sets.append(card);
    }
    box.append(sets,make('div','Критерии — ' + study.objectives.map(o => o.label +
      (o.direction === 'max' ? ' ↑' : ' ↓')).join(', ') + '.', 'note'));
    const controls = make('div','','row');
    const selector = selectField(doc,'Какой набор проверить',keys.map(k =>
      [k,strategies[k] + ' (' + study.sets[k].length + ')']),'pareto');
    selector.select.dataset.strategySelect = '';
    controls.append(selector.field);
    if (z) {
      const layer = selectField(doc,z.label,z.bins.map((b,i) => [i,range(b)]),coords[2]);
      layer.select.onchange = () => { coords[2]=Number(layer.select.value); redraw(); };
      layer.select.dataset.layer = '';
      controls.append(layer.field);
    }
    const csv = make('button',z ? 'CSV выбранного слоя' : 'Скачать CSV');
    csv.type = 'button';
    csv.onclick = () => download('ipb-joint.csv',matrixCSV(study,coords[2]),'text/csv;charset=utf-8');
    controls.append(csv);
    const status = make('div','','note');
    const gridBox = make('div','','joint-grid');
    const info = make('div','','joint-info');
    info.dataset.cellInfo = '';
    info.setAttribute('aria-live','polite');
    box.append(controls,status,make('p','Строки — ' + y.label + '. Столбцы — ' + x.label + '.', 'note'),
      gridBox,info);
    const explanation = make('details');
    explanation.append(make('summary','Как читать таблицу и сравнивать наборы'),
      make('p','Число в ячейке — сколько вариантов подходит из всего списка. Выберите ячейку, чтобы увидеть марки или конструкции. Квадратная скобка включает границу, круглая исключает. Серая ячейка означает, что исходный перечень не содержит решения.', 'note'),
      make('p','К исходному Парето можно добавить по одному варианту с наибольшим запасом по каждому требованию отдельно. Для совместного изменения требований этого может оказаться недостаточно.', 'note'),
      make('p','Первый минимальный набор сохраняет хотя бы одно решение во всех выполнимых сочетаниях пределов. Второй сохраняет все лучшие сочетания значений критериев. Расчёт охватывает все независимые пороги, в том числе ослабление исходных ограничений. Число ячеек не оценивает вероятность изменения ТЗ.', 'note'));
    for (const k of keys) explanation.append(make('p',strategies[k] + ' — ' + (study.sets[k].join(', ') || 'пустой набор') + '.', 'note'));
    box.append(explanation);

    function describe() {
      const k = selector.select.value;
      const res = cell(study, coords);
      const answer = res.outcomes[k];
      const selected = coords.join(',');
      for (const b of gridBox.querySelectorAll('[data-cell]'))
        b.setAttribute('aria-pressed',String(b.dataset.cell === selected));
      info.replaceChildren(make('strong',labels[answer.status]),
        make('div',study.axes.map((a,i) => a.label + ' ' + range(a.bins[coords[i]])).join(' · '),'note'),
        make('div','Подходят из полного списка — ' + (res.feasible.join(', ') || 'нет')),
        make('div','Из выбранного набора — ' + (answer.kept.join(', ') || 'нет')),
        make('div','Парето для этой ячейки — ' + (res.frontier.join(', ') || 'нет')));
    }
    function redraw() {
      const k = selector.select.value;
      const s = summary?.[k];
      status.textContent = 'Состав — ' + (study.sets[k].join(', ') || 'пустой набор') + '. ' +
        (s ? 'Из ' + study.count + ' сочетаний выполнимы ' + summary.possible +
          (s.absent ? '. Исходная выборка пуста.' : '. Без решений после отбора — ' + s.empty + '. Весь фронт сохранён — ' + s.full + '.') :
          'Показан выбранный слой. Минимальные наборы рассчитаны по всем сочетаниям.');
      const table = make('table','','table');
      const head = make('tr');
      head.append(make('th','↓  /  →'));
      for (const b of x.bins) head.append(make('th',range(b)));
      table.createTHead().append(head);
      const body = table.createTBody();
      for (const [i,row] of y.bins.entries()) {
        const tr = make('tr');
        tr.append(make('th',range(row)));
        for (const [j,col] of x.bins.entries()) {
          const index = z ? [i,j,coords[2]] : [i,j];
          const res = cell(study,index);
          const outcome = res.outcomes[k].status;
          const td = make('td');
          const btn = make('button');
          btn.type = 'button';
          btn.append(make('strong',String(res.feasible.length)),
            make('span',({empty:'Потеря',none:'Нет решения',absent:'Нет отбора',full:'Весь фронт',partial:'Часть фронта',feasible:'Допустимо'})[outcome]));
          btn.dataset.cell = index.join(',');
          btn.dataset.feasible = res.feasible.length;
          btn.dataset.status = outcome;
          btn.setAttribute('aria-label',[y.label,range(row),x.label,range(col),labels[outcome]].join(' · '));
          btn.onclick = () => {coords[0]=i; coords[1]=j; describe();};
          td.append(btn);
          tr.append(td);
        }
        body.append(tr);
      }
      gridBox.replaceChildren(table);
      describe();
    }
    selector.select.onchange = redraw;
    redraw();
    return {focusLimits(values) {
      const current = locate(study,values);
      coords.splice(0,coords.length,...current);
      redraw();
    }};
  }

  function mountCatalog(container, download) {
    const doc = container.ownerDocument;
    const make = (...args) => element(doc,...args);
    const series = selectField(doc,'Группа УХЛ1',groups.map((g,i) => {
      const [,kv,amp] = g.series.split('-');
      return [i,g.series + ' · ' + kv + ' кВ, ' + amp + ' А'];
    }),0);
    series.select.dataset.catalogSeries = '';
    const target = selectField(doc,'Что минимизировать',[
      ['mass','Верхнюю границу массы'],['loss','Потери при номинальном токе'],['both','Массу по каталогу и потери']
    ],'mass');
    target.select.dataset.catalogGoal = '';
    const menus = make('div','','row');
    menus.append(series.field,target.field);
    const ratings = make('div','','joint-grid');
    const probes = make('div','','row');
    const inputs = catalogAxes.map(a => {
      const field = make('label',a.label,'field');
      const el = make('input');
      el.type='number'; el.min = a.positive ? '1' : '0'; el.step='any';
      el.dataset.catalogLimit = a.key;
      field.append(el);
      probes.append(field);
      return el;
    });
    const check = make('button','Найти в таблице','primary');
    check.type='button';
    const error = make('div','','failed');
    error.setAttribute('role','alert');
    probes.append(check,error);
    const chart = make('div');
    const save = make('button','Скачать данные JSON');
    save.type='button';
    probes.append(save);
    const reference = make('p','','note');
    container.append(menus,ratings,reference,probes,chart);
    let matrix;
    function populate() {
      const group = groups[Number(series.select.value)];
      const study = catalogStudy(group,target.select.value);
      const table = make('table','','table');
      const head = make('tr');
      for (const h of ['Исполнение','Стойкость, кА','L, мм','Масса ≤, кг/(м·фазу)','Потери, Вт/(м·фазу)'])
        head.append(make('th',h));
      table.createTHead().append(head);
      const body = table.createTBody();
      for (const d of study.designs) {
        const tr = make('tr');
        for (const v of [d.name,...d.limits,d.massBoundKgPerMeterPhase,d.nominalLossWPerMeterPhase])
          tr.append(make('td',String(v)));
        body.append(tr);
      }
      ratings.replaceChildren(table);
      reference.replaceChildren('Каталог АБС ЗЭиМ «Комплектные токопроводы и шинопроводы» · ');
      for (const page of study.pages) {
        const link=make('a','стр. ' + page);
        link.href=source+'#page='+page;
        link.target='_blank'; link.rel='noopener noreferrer';
        reference.append(link,' ');
      }
      reference.append('· Стойкость электродинамическая. L — размер балки по рисунку. Масса ограничена сверху. Потери даны на метр одной фазы при номинальном токе группы. Доступность изделий и выполнение прочих требований нужно проверять отдельно.');
      chart.replaceChildren();
      error.textContent='';
      matrix = render(chart,study,group.example,download);
      save.onclick = () => download('ipb-catalog-' + group.series + '.json',JSON.stringify({
        schema:'ipb-catalog-study-v1',series:group.series,study
      },null,2));
      updateProbe();
    }
    function updateProbe() {
      try {
        matrix.focusLimits(inputs.map(i => i.valueAsNumber));
        error.textContent='';
        chart.hidden=false;
      } catch (e) {
        chart.hidden=true;
        error.textContent=e.message;
      }
    }
    check.onclick = () => {
      updateProbe();
      if (!chart.hidden) chart.scrollIntoView({block:'start'});
    };
    for (const el of inputs) el.oninput = updateProbe;
    series.select.onchange = () => {
      const group = groups[Number(series.select.value)];
      target.select.value=group.goal;
      inputs.forEach((el,i) => el.value=group.example[i]);
      populate();
    };
    target.select.onchange = populate;
    series.select.onchange();
  }
  return {build, locate, cell, coordinates, summarize, matrixCSV, catalogStudy, groups, render, mountCatalog};
});
