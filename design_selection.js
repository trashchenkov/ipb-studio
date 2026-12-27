/* Discrete comparisons for the nominal, fixed-temperature FEMM model.
 * All designs share one electrical/material/solver specification. */
(function(root, factory) {
  const node = typeof module === 'object' && module.exports;
  const api = factory(node ? require('./geometry_ui.js') : root.IPBGeometry);
  if (node) module.exports = api;
  else root.IPBSelection = api;
})(globalThis, function(geometry) {
  'use strict';
  const fields = ['pitches', 'currents', 'width', 'gap', 'loss'];
  const labels = {
    pass: 'Проходит заданные проверки', fail: 'Исключён',
    conditional: 'Зависит от тока', unknown: 'Недостаточно данных',
    invalid: 'Ошибка задания', unrated: 'Без требований'
  };
  const clone = obj => JSON.parse(JSON.stringify(obj));
  const nominal = j => j?.schema === 'ipb-femm-job-v1' && !!j.electrical &&
    !Object.hasOwn(j, 'thermal') && !Object.hasOwn(j, 'fault_case') &&
    !Object.hasOwn(j.electrical, 'fault_phasors_rms_A');

  // Raw form text is saved even during editing. Only evaluate() can issue a verdict.
  function readState(raw, validate) {
    if (raw == null) return null;
    if (!nominal(raw.base)) throw Error('Выберите штатный режим FEMM с заданными температурами без КЗ.');
    if (![raw.base.electrical.frequency_hz, raw.base.electrical.phase_current_rms_A].every(n => Number.isFinite(n) && n > 0))
      throw Error('Ток и частота должны быть положительными числами.');
    const errors = validate(raw.base);
    if (errors.length) throw Error(errors.join('. '));
    const state = {base: clone(raw.base), drafts: raw.drafts === true};
    for (const key of fields) {
      const value = raw[key] ?? '';
      if (typeof value !== 'string' || value.length > 512) throw Error('Некорректное поле выбора конструкции.');
      state[key] = value;
    }
    return state;
  }

  function number(text, title, zero = false) {
    const s = text.trim().replace(',', '.');
    const n = Number(s);
    if (!/^(?:\d+(?:\.\d+)?|\.\d+)$/.test(s) || !Number.isFinite(n) || (zero ? n < 0 : n <= 0))
      throw Error(title + ' — требуется ' + (zero ? 'неотрицательное' : 'положительное') + ' число.');
    return n;
  }

  function list(text, title) {
    if (!text.trim()) return [];
    const items = [...new Set(text.split(';').map(s => number(s, title)))];
    if (items.length > 20) throw Error(title + ' — укажите до 20 значений через точку с запятой.');
    return items;
  }

  // Reject missing, duplicate and coerced values even for previously saved records.
  function totalLoss(regions) {
    if (!Array.isArray(regions) || regions.length !== 6) return null;
    const keys = new Set();
    let sum = 0;
    for (const r of regions) {
      if (!r || !['main','shell'].includes(r.region) || !['A','B','C'].includes(r.phase) ||
          !Number.isFinite(r.P_W_per_m) || r.P_W_per_m < 0) return null;
      keys.add(r.region + '/' + r.phase);
      sum += r.P_W_per_m;
    }
    return keys.size === 6 && Number.isFinite(sum) ? sum : null;
  }

  // Normalize only machine roundoff at inclusive limits, never engineering tolerances.
  function le(a, b, scale = 0) {
    return a <= b || a - b <= 16 * Number.EPSILON * Math.max(Math.abs(a), Math.abs(b), scale);
  }

  function verdict(scenarios) {
    const statuses = new Set(scenarios.map(s => s.status));
    if (statuses.has('pass') && statuses.has('fail')) return 'conditional';
    if (statuses.size === 1 && (statuses.has('pass') || statuses.has('fail'))) return scenarios[0].status;
    return 'unknown';
  }

  function evaluate(state, {drafts, records, validate, cfgKey}) {
    const {base} = state;
    const pitches = list(state.pitches, 'Шаг фаз');
    const currents = list(state.currents, 'Ток');
    if (!currents.length) currents.push(base.electrical.phase_current_rms_A);
    if (pitches.length && Object.hasOwn(base.geometry, 'phase_centers_mm'))
      throw Error('Дополнительные шаги применимы только к фазам в ряд. Для других компоновок добавьте сохранённые варианты.');
    const limits = {
      width: state.width.trim() ? number(state.width, 'Ширина') : null,
      gap: state.gap.trim() ? number(state.gap, 'Зазор', true) : null,
      loss: state.loss.trim() ? number(state.loss, 'Потери', true) : null
    };
    const designs = new Map();
    function add(name, g) {
      const key = JSON.stringify(geometry.physical(g));
      if (!designs.has(key)) designs.set(key, {name, geometry: clone(g)});
    }
    add('Исходная', base.geometry);
    pitches.forEach(p => add('Шаг ' + p + ' мм', {...base.geometry, phase_pitch_mm: p}));
    if (state.drafts) drafts.forEach((j, i) => add('Вариант ' + (i + 1), j.geometry));

    // Rebuild on every edit or result import. Never carry a verdict across requests.
    const index = new Map();
    if (limits.loss !== null) for (const r of records) {
      if (!nominal(r.job) || r.thermal || r.requested_job) continue;
      const loss = totalLoss(r.regions);
      if (loss === null) continue;
      const key = cfgKey(r.job);
      if (!index.has(key)) index.set(key, []);
      index.get(key).push({id: r.id, source: r.source, label: r.label, loss});
    }

    const rows = [];
    for (const row of designs.values()) {
      rows.push(row);
      const g = row.geometry;
      const request = {...base, geometry: g};
      row.errors = validate(request);
      row.scenarios = [];
      if (row.errors.length) {
        row.verdict = 'invalid';
        continue;
      }
      const [x0,,x1] = geometry.bounds(g);
      row.width = x1 - x0;
      row.gap = geometry.clearances(g).sep;
      row.failed = [];
      if (limits.width !== null && !le(row.width, limits.width)) row.failed.push('width');
      if (limits.gap !== null && !le(limits.gap, row.gap, g.shell_outer_diameter_mm)) row.failed.push('gap');
      if (row.failed.length) row.verdict = 'fail';
      else if (limits.loss === null)
        row.verdict = limits.width === null && limits.gap === null ? 'unrated' : 'pass';
      else {
        for (const current of currents) {
          const job = {...request, electrical: {...request.electrical, phase_current_rms_A: current}};
          const errors = validate(job);
          const evidence = errors.length ? [] : index.get(cfgKey(job)) || [];
          const answers = new Set(evidence.map(e => le(e.loss, limits.loss) ? 'pass' : 'fail'));
          const status = errors.length ? 'invalid' : !answers.size ? 'missing' :
            answers.size > 1 ? 'conflict' : answers.has('fail') ? 'fail' : 'pass';
          row.scenarios.push({current, job, evidence, status, errors});
        }
        row.verdict = verdict(row.scenarios);
      }
    }
    return {limits, currents, rows};
  }

  function mount(doc, app) {
    const get = name => doc.getElementById('selection' + name[0].toUpperCase() + name.slice(1));
    const format = n => n.toLocaleString('ru-RU', {maximumSignificantDigits: 12});
    function make(tag, text, cls = '') {
      const node = doc.createElement(tag);
      node.className = cls;
      node.textContent = text;
      return node;
    }
    function button(label, action, fn) {
      const el = make('button', label);
      el.type = 'button';
      el.dataset.action = action;
      el.onclick = fn;
      return el;
    }
    function details(parent, caption, value) {
      const el = make('details', '');
      el.append(make('summary', caption), make('pre', JSON.stringify(value, null, 2), 'note'));
      parent.append(el);
    }

    let state = null, reference = null;
    const metadata = () => state ? {selection: clone(state)} : {};
    function load(saved) {
      state = saved ? clone(saved) : null;
      reference = null;
      for (const key of fields) get(key).value = state?.[key] || '';
      get('drafts').checked = state?.drafts || false;
      get('storage').textContent = '';
      get('message').textContent = '';
    }
    function save() {
      if (!state) return;
      try {
        app.save();
        get('storage').textContent = 'Условия сохранены в проекте этого браузера.';
      } catch (e) {
        get('storage').textContent = 'Не удалось сохранить в браузере. Экспортируйте проект. ' + e.message;
      }
    }
    get('capture').onclick = () => {
      try {
        const next = readState({...state, base: app.job()}, app.validate);
        if (state && !doc.defaultView.confirm('Обновить исходную конструкцию и общие условия из редактора? Введённые требования и списки сохранятся.')) return;
        load(next);
        save();
        render();
      } catch (e) {
        get('message').textContent = 'Исходная конструкция не изменена. ' + e.message;
      }
    };
    for (const key of [...fields, 'drafts']) {
      const el = get(key);
      el.oninput = () => {
        if (!state) return;
        state[key] = key === 'drafts' ? el.checked : el.value;
        get('storage').textContent = '';
        render();
      };
      el.onchange = save;
    }

    function scenarioLine(s) {
      const status = {pass: 'в пределах', fail: 'превышение', missing: 'нет подходящего результата среди загруженных',
        conflict: 'расчёты дают разные выводы', invalid: 'ошибка задания'};
      const line = make('div', '', 'scenario');
      const heading = make('div', '', 'row');
      line.append(heading);
      heading.append(make('strong', format(s.current) + ' А · ' + status[s.status],
        s.status === 'fail' ? 'failed' : ''));
      if (s.errors.length) line.append(make('p', s.errors.join('. ')));
      if (s.status === 'missing') {
        heading.append(button('Открыть в расчёте', 'calculate', () => {
          try {
            app.restoreCalculationRequest(clone(s.job));
          } catch (e) {
            line.append(make('p', e.message, 'failed'));
          }
        }));
        heading.append(button('Скачать задание', 'job', () =>
          app.download('ipb-femm-job.json', JSON.stringify(s.job, null, 2))));
      }
      for (const e of s.evidence) {
        const row = make('div', '', 'row');
        row.append(make('strong', format(e.loss) + ' Вт/м'),
          make('span', e.label + ' · ' + e.source + ' · ' + e.id, 'note'),
          button('Результат', 'result', () => app.openResult(e.id)));
        line.append(row);
      }
      return line;
    }

    function card(row, limits) {
      const block = make('section', '', 'card');
      block.dataset.verdict = row.verdict;
      const title = make('div', '', 'row space');
      const style = row.verdict === 'pass' ? 'good' : row.verdict === 'unrated' ? '' : 'warn';
      title.append(make('h3', row.name), make('span', labels[row.verdict], 'badge ' + style));
      block.append(title);
      if (reference) {
        const old = reference.statuses.get(JSON.stringify(geometry.physical(row.geometry)));
        block.append(make('div', !old ? 'Новый вариант' : old === row.verdict ?
          'Вывод сохранился' : 'Ранее — ' + labels[old], 'note'));
      }
      block.append(make('p', geometry.describe(row.geometry, format), 'note'));
      if (row.errors.length) {
        block.append(make('p', row.errors.join('. '), 'failed'));
        return block;
      }
      const measures = make('div', '', 'row');
      for (const [k, label, sign] of [['width','Ширина','≤'], ['gap','Зазор','≥']]) {
        const bound = limits[k] === null ? '' : ' (требуется ' + sign + ' ' + format(limits[k]) + ')';
        const failed = row.failed.includes(k);
        measures.append(make('strong', label + ' ' + format(row[k]) + ' мм' + bound +
          (failed ? ' · нарушение' : ''), failed ? 'failed' : ''));
      }
      block.append(measures);
      if (limits.loss !== null) {
        if (row.failed.length) block.append(make('p', 'Потери не проверялись из-за ограничений по геометрии.', 'note'));
        else {
          block.append(make('p', 'Потери по данным FEMM · три проводника и три оболочки · предел ' +
            format(limits.loss) + ' Вт/м', 'note'));
          for (const s of row.scenarios) block.append(scenarioLine(s));
        }
      }
      return block;
    }

    function render() {
      const inputs = app.inputs();
      const base = get('base'), rows = get('rows');
      get('project').textContent = inputs.name;
      get('capture').textContent = state ? 'Обновить из редактора' : 'Зафиксировать из редактора';
      get('setup').hidden = !state;
      get('actions').hidden = true;
      get('reference').textContent = '';
      get('message').textContent = '';
      rows.replaceChildren();
      if (!state) {
        base.textContent = 'Настройте конструкцию и штатный режим FEMM. Зафиксируйте их здесь, чтобы сравнить варианты в одинаковых условиях.';
        return;
      }
      const j = state.base;
      base.textContent = format(j.electrical.phase_current_rms_A) + ' А · ' + format(j.electrical.frequency_hz) +
        ' Гц · ' + (j.electrical.mode === 'bonded' ? 'оболочки соединены' : 'оболочки изолированы') +
        ' · ' + geometry.describe(j.geometry, format);
      details(base, 'Исходное задание FEMM', j);
      get('draftCount').textContent = '(' + inputs.drafts.length + ')';
      let report;
      try {
        report = evaluate(state, {...inputs, cfgKey: app.cfgKey, validate: app.validate});
      } catch (e) {
        get('message').textContent = e.message;
        return;
      }

      get('actions').hidden = false;
      const missing = report.rows.reduce((n, r) => n + r.scenarios.filter(s => s.status === 'missing').length, 0);
      const passed = report.rows.filter(r => r.verdict === 'pass').length;
      const unrated = Object.values(report.limits).every(v => v === null);
      get('summary').textContent = 'Вариантов — ' + report.rows.length + (unrated ? ' · задайте хотя бы одно требование' :
        ' · проходят заданные проверки — ' + passed + ' · недостающих расчётов — ' + missing);
      if (report.limits.loss !== null)
        rows.append(make('p', 'Для положительного вывода нужны данные по каждому току. «Открыть в расчёте» заменит задание редактора. Запуск выполняется отдельно.', 'note'));
      if (reference) get('reference').textContent = 'Сравнение с запомненными условиями в этой вкладке. ' + reference.caption;
      for (const row of report.rows) rows.append(card(row, report.limits));
      get('remember').onclick = () => {
        const {width, gap, loss} = report.limits;
        reference = {
          caption: 'Ширина ≤ ' + (width ?? '—') + ' мм, зазор ≥ ' + (gap ?? '—') +
            ' мм, потери ≤ ' + (loss ?? '—') + ' Вт/м. Токи, А — ' + report.currents.join(', '),
          statuses: new Map(report.rows.map(r => [JSON.stringify(geometry.physical(r.geometry)), r.verdict]))
        };
        render();
      };
      get('export').onclick = () => app.download('ipb-design-selection.json', JSON.stringify({
        schema: 'ipb-design-selection-v1', project: inputs.name, base: j,
        units: {width:'mm', gap:'mm', current:'A RMS', loss:'W/m (3 phases incl. shells)'},
        labels, ...report
      }, null, 2));
    }
    return {load, metadata, render};
  }
  return {readState, evaluate, mount};
});
