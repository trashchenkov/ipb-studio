/* Discrete comparisons for the nominal, fixed-temperature FEMM model.
 * All designs share one electrical/material/solver specification. */
(function(root, factory) {
  const node = typeof module === 'object' && module.exports;
  const api = factory(node ? require('./geometry_ui.js') : root.IPBGeometry,
    node ? require('./joint_selection.js') : root.IPBJoint);
  if (node) module.exports = api;
  else root.IPBSelection = api;
})(globalThis, function(geometry, joint) {
  'use strict';
  const fields = ['pitches', 'currents', 'width', 'gap', 'loss', 'phaseLoss'];
  const lossKeys = ['loss', 'phaseLoss'];
  const isLoss = k => lossKeys.includes(k);
  const score = (s, k) => k === 'phaseLoss' ? s?.phaseValue : s?.value;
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
    const state = {base: clone(raw.base), drafts: raw.drafts === true, goals: readGoals(raw.goals), sweepAxis: readAxis(raw.sweepAxis)};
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
  function losses(regions) {
    if (!Array.isArray(regions) || regions.length !== 6) return null;
    const keys = new Set();
    const phases = {A:0, B:0, C:0};
    let sum = 0;
    for (const r of regions) {
      if (!r || !['main','shell'].includes(r.region) || !['A','B','C'].includes(r.phase) ||
          !Number.isFinite(r.P_W_per_m) || r.P_W_per_m < 0) return null;
      keys.add(r.region + '/' + r.phase);
      phases[r.phase] += r.P_W_per_m;
      sum += r.P_W_per_m;
    }
    if (keys.size !== 6 || !Number.isFinite(sum)) return null;
    const phaseLoss = Math.max(...Object.values(phases));
    const worstPhases = Object.keys(phases).filter(k => phases[k] === phaseLoss);
    return {loss: sum, phases, phaseLoss, worstPhases};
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

  const criteria = {
    width: {label: 'Ширина', unit: 'мм', direction: 'min'},
    gap:   {label: 'Зазор', unit: 'мм', direction: 'max'},
    metal: {label: 'Сечение металла', unit: 'мм²', direction: 'min'},
    loss:  {label: 'Потери трёх фаз', unit: 'Вт/м', direction: 'min'},
    phaseLoss: {label: 'Максимум потерь по фазам', unit: 'Вт/м', direction: 'min'}
  };
  const ranks = {
    pareto: 'Парето и Слейтер', slater: 'Только Слейтер', dominated: 'Уступает по всем критериям',
    pending: 'Нужны данные', excluded: 'Вне сравнения'
  };

  function readGoals(goals = []) {
    if (!Array.isArray(goals) || goals.some(k => typeof k !== 'string' || !Object.hasOwn(criteria, k)))
      throw Error('Неизвестный критерий сравнения конструкций.');
    return Object.keys(criteria).filter(k => goals.includes(k));
  }

  // A fixed comparison precision keeps equality transitive across all pairs.
  // Raw numbers stay in the report. This does not model FEMM's uncertainty.
  function comparable(n) {
    const rounded = Number(n.toPrecision(12));
    return Number.isFinite(rounded) ? rounded : n;
  }

  function improvements(av, bv) {
    const better = [];
    for (let i = 0; i < av.length; i++) {
      if (av[i] > bv[i]) return [];
      if (av[i] < bv[i]) better.push(i);
    }
    return better;
  }

  function compareDesigns(rows, goals, currents) {
    if (!goals.length) return null;
    const axes = goals.flatMap(k => isLoss(k)
      ? currents.map((current, i) => ({...criteria[k], key: k, current, scenario: i}))
      : [{...criteria[k], key: k}]);

    const entries = rows.map(row => {
      const values = axes.map(a => isLoss(a.key)
        ? score(row.scenarios[a.scenario], a.key) ?? null : row[a.key] ?? null);
      const entry = {name: row.name, values};
      // A single proven violation precludes a solution for ALL currents.
      // Keep the separate engineering verdict for alternative operating conditions.
      if (row.verdict === 'invalid' || violates(row)) {
        entry.rank = 'excluded';
      } else if (row.verdict === 'unknown' || values.includes(null)) {
        entry.rank = 'pending';
      }
      return entry;
    });

    const known = entries.filter(e => !e.rank);
    const pending = entries.filter(e => e.rank === 'pending');
    // Reduce all axes to minimization. A missing loss can be no lower than zero.
    const vectors = new Map([...known, ...pending].map(e => [e, e.values.map((v, i) =>
      comparable(v ?? 0) * (axes[i].direction === 'min' ? 1 : -1))]));
    const gains = (a, b) => improvements(vectors.get(a), vectors.get(b));
    for (const target of known) {
      target.rank = 'pareto';
      for (const other of known) {
        const better = gains(other, target);
        if (!better.length) continue;
        const strict = better.length === axes.length;
        target.rank = strict ? 'dominated' : 'slater';
        target.witness = {name: other.name, better};
        if (strict) break;
      }
    }
    const frontier = known.filter(e => e.rank === 'pareto');
    const weak = known.filter(e => e.rank !== 'dominated');
    for (const p of pending) {
      // Only a sensitivity bound. Never assign a frontier rank to an incomplete design.
      p.mayDisplace = frontier.filter(f => gains(p, f).length).map(f => f.name);
      p.mayDisplaceWeak = weak.filter(f => gains(p, f).length === axes.length).map(f => f.name);
    }
    return {
      goals, axes, entries, compared: known.length, pending: pending.length,
      pareto: frontier.map(e => e.name), slater: weak.map(e => e.name),
      constantAxes: axes.map((_, i) => i).filter(i => known.length > 1 &&
        known.every(e => vectors.get(e)[i] === vectors.get(known[0])[i]))
    };
  }

  function evaluateBase(state, {drafts, records, validate, cfgKey}, forceLoss = false) {
    const {base} = state;
    const goals = readGoals(state.goals);
    const pitches = list(state.pitches, 'Шаг фаз');
    const currents = list(state.currents, 'Ток');
    if (!currents.length) currents.push(base.electrical.phase_current_rms_A);
    if (pitches.length && Object.hasOwn(base.geometry, 'phase_centers_mm'))
      throw Error('Дополнительные шаги применимы только к фазам в ряд. Для других компоновок добавьте сохранённые варианты.');
    const limits = {
      width: state.width.trim() ? number(state.width, 'Ширина') : null,
      gap: state.gap.trim() ? number(state.gap, 'Зазор', true) : null,
      loss: state.loss.trim() ? number(state.loss, 'Суммарные потери', true) : null,
      phaseLoss: state.phaseLoss?.trim() ? number(state.phaseLoss, 'Потери каждой фазы', true) : null
    };
    const designs = new Map();
    function add(name, g) {
      const key = JSON.stringify(geometry.physical(g));
      if (!designs.has(key)) designs.set(key, {name, geometry: clone(g)});
    }
    add('Исходная', base.geometry);
    pitches.forEach(p => add('Шаг ' + String(p).replace('.', ',') + ' мм', {...base.geometry, phase_pitch_mm: p}));
    if (state.drafts) drafts.forEach((j, i) => add('Вариант ' + (i + 1), j.geometry));

    // Rebuild on every edit or result import. Never carry a verdict across requests.
    const index = new Map();
    const required = lossKeys.filter(k => limits[k] !== null);
    const needLoss = forceLoss || required.length > 0 || goals.some(isLoss);
    if (needLoss) for (const r of records) {
      if (!nominal(r.job) || r.thermal || r.requested_job) continue;
      const measures = losses(r.regions);
      if (measures === null) continue;
      const key = cfgKey(r.job);
      if (!index.has(key)) index.set(key, []);
      index.get(key).push({id: r.id, source: r.source, label: r.label, ...measures});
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
      const shell = Math.PI * g.shell_wall_mm * (g.shell_outer_diameter_mm - g.shell_wall_mm);
      row.metal = 3 * (geometry.area(g) + shell);
      if (![row.metal, row.width, row.gap].every(v => Number.isFinite(v) && v > 0)) {
        row.errors.push('Некорректное сечение или расположение фаз.');
        row.verdict = 'invalid';
        continue;
      }
      row.failed = [];
      if (limits.width !== null && !le(row.width, limits.width)) row.failed.push('width');
      if (limits.gap !== null && !le(limits.gap, row.gap, g.shell_outer_diameter_mm)) row.failed.push('gap');
      if (row.failed.length) {
        row.verdict = 'fail';
        continue;
      }
      row.verdict = limits.width === null && limits.gap === null ? 'unrated' : 'pass';
      if (needLoss) {
        for (const current of currents) {
          const job = {...request, electrical: {...request.electrical, phase_current_rms_A: current}};
          const errors = validate(job);
          const evidence = errors.length ? [] : index.get(cfgKey(job)) || [];
          // Check both limits on one result. Never assemble a pass from separate runs.
          const answers = new Set(evidence.map(e => !required.length ? 'available' :
            required.every(k => le(e[k], limits[k])) ? 'pass' : 'fail'));
          const status = errors.length ? 'invalid' : !answers.size ? 'missing' :
            answers.size > 1 ? 'conflict' : answers.has('available') ? 'available' :
            answers.has('fail') ? 'fail' : 'pass';
          // Consensus on a limit does not imply a unique numerical objective.
          const consensus = key => {
            const values = new Set(evidence.map(e => comparable(e[key])));
            return values.size === 1 && status !== 'conflict' ? values.values().next().value : null;
          };
          row.scenarios.push({current, job, evidence, status, value: consensus('loss'),
            phaseValue: consensus('phaseLoss'), errors});
        }
        if (required.length) row.verdict = verdict(row.scenarios);
      }
    }
    return {limits, currents, rows, comparison: compareDesigns(rows, goals, currents)};
  }

  const sweepLabels = {
    gap: 'Минимальный зазор, мм', width: 'Предельная ширина, мм', loss: 'Предел суммы потерь трёх фаз, Вт/м',
    phaseLoss: 'Предел потерь каждой фазы, Вт/м'
  };
  const strategyLabels = {
    pareto: 'Парето', slater: 'Слейтер', reserve: 'Парето + резерв', extended: 'Парето с учётом предела'
  };
  const outcomeLabels = {
    full: 'Весь фронт', partial: 'Часть фронта', feasible: 'Только допустимые',
    empty: 'Потеря решения', none: 'Нет решения', absent: 'Исходный набор пуст'
  };
  const jointAxes = {
    'width+gap':['gap','width'], 'width+loss':['width','loss'],
    'gap+loss':['gap','loss'], 'width+gap+loss':['gap','width','loss'],
    'loss+phaseLoss':['loss','phaseLoss'], 'width+phaseLoss':['width','phaseLoss'],
    'gap+phaseLoss':['gap','phaseLoss'], 'width+gap+phaseLoss':['gap','width','phaseLoss'],
    'width+loss+phaseLoss':['width','loss','phaseLoss'], 'gap+loss+phaseLoss':['gap','loss','phaseLoss']
  };
  function readAxis(axis = '') {
    if (typeof axis !== 'string' || (axis && !Object.hasOwn(sweepLabels, axis) && !Object.hasOwn(jointAxes, axis)))
      throw Error('Неизвестный параметр проверки устойчивости.');
    return axis;
  }

  function evaluate(state, inputs) {
    const report = evaluateBase(state, inputs);
    const axis = readAxis(state.sweepAxis);
    if (!axis || !report.comparison) return report;
    // Re-enable every design excluded only by a varying requirement.
    const varying = jointAxes[axis] || [axis];
    const relaxed = {...state};
    for (const k of varying) relaxed[k] = '';
    const pool = evaluateBase(relaxed, inputs, varying.some(isLoss));
    report.sweep = sweepLimits(axis, report, pool);
    return report;
  }

  function sweepLimits(axis, initial, pool) {
    const gap = axis === 'gap';
    const varying = jointAxes[axis] || [axis];
    const metrics = lossKeys.filter(k => varying.includes(k) || pool.comparison.goals.includes(k));
    const result = {
      axis, baseline: jointAxes[axis] ? varying.map(k => initial.limits[k]) : initial.limits[axis], candidates: [], incomplete: [], excluded: [], bands: []
    };
    const poolEntries = pool.comparison.entries;
    for (const [i, row] of pool.rows.entries()) {
      const entry = poolEntries[i];
      if (entry.rank === 'excluded') {
        result.excluded.push(row.name);
        continue;
      }
      // A varying loss threshold needs a single unambiguous loss per current.
      // Two runs on the same side of today's limit may diverge tomorrow.
      const unresolved = row.scenarios.filter(s => s.status === 'conflict' ||
        s.status === 'missing' || s.status === 'invalid' ||
        metrics.some(k => score(s, k) === null ||
          (varying.includes(k) && new Set(s.evidence.map(e => e[k])).size > 1)));
      if (entry.rank === 'pending' || unresolved.length) {
        result.incomplete.push({name: row.name, scenarios: unresolved});
        continue;
      }
      const limits = varying.map(k => isLoss(k) ? Math.max(...row.scenarios.map(s => s.evidence[0][k])) : row[k]);
      const bounds = jointAxes[axis] ? {limits, scale:varying.map(k => k === 'gap' ? row.geometry.shell_outer_diameter_mm : 0)}
        : {limit:limits[0]};
      result.candidates.push({
        name: row.name, ...bounds, values: entry.values, evidence: row.scenarios.map(s => ({
          current: s.current, evidence: s.evidence
        }))
      });
    }
    if (result.incomplete.length || !result.candidates.length) return result;

    const active = new Set(initial.comparison.entries.filter(e =>
      e.rank !== 'excluded' && e.rank !== 'pending').map(e => e.name));
    if (jointAxes[axis]) {
      const parameters = varying.map(k => ({key:k,label:sweepLabels[k],
        direction:criteria[k].direction,positive:k === 'width'}));
      const objectives = pool.comparison.axes.map(a => ({...a,
        label:a.label + (a.current ? ' при ' + a.current + ' А' : '') + ', ' + a.unit}));
      result.joint = joint.build(parameters, objectives,
        result.candidates.map(({name,limits,scale,values}) => ({name,limits,scale,values})), [...active]);
      return result;
    }

    // Traverse nested feasible sets from tight to loose, once per breakpoint.
    // Once dominated, a design cannot return to the front as the set expands.
    const ordered = result.candidates.slice().sort((a,b) => gap ? b.limit-a.limit : a.limit-b.limit);
    const vectors = new Map(ordered.map(c => [c.name, c.values.map((v,i) =>
      comparable(v) * (pool.comparison.axes[i].direction === 'min' ? 1 : -1))]));
    const key = name => JSON.stringify(vectors.get(name));
    const dominates = (a,b) => improvements(vectors.get(a), vectors.get(b)).length > 0;
    const groups = [];
    const shells = new Map(pool.rows.map(r => [r.name, r.geometry.shell_outer_diameter_mm]));
    for (const design of ordered) {
      const last = groups[groups.length - 1];
      if (!last || !(gap ? le(last.limit, design.limit, shells.get(design.name)) :
        le(design.limit, last.limit))) groups.push({limit: design.limit, names: []});
      groups[groups.length - 1].names.push(design.name);
    }

    // One representative of every attainable optimal vector suffices: for
    // each vector we meet its most permissive representative first.
    const cover = new Map();
    const extended = [];
    const feasible = [];
    let front = [];
    for (let i=0; i<groups.length; i++) {
      const {limit, names} = groups[i];
      for (const name of names) {
        feasible.push(name);
        if (front.some(f => dominates(f,name))) continue;
        front = front.filter(f => !dominates(name,f));
        front.push(name);
      }
      for (const name of names) {
        if (!front.includes(name)) continue;
        const id = key(name);
        if (active.has(name) && !cover.has(id)) extended.push(name);
      }
      for (const name of front) if (!cover.has(key(name))) cover.set(key(name), name);
      const next = groups[i+1]?.limit;
      result.bands.push({
        from: gap ? next ?? 0 : limit, to: gap ? limit : next ?? null,
        includeFrom: !gap || next === undefined, includeTo: gap,
        feasible: [...feasible], frontier: [...front]
      });
    }
    if (gap) result.bands.reverse();
    const strictest = groups[0].limit;
    if (gap || strictest > 0) {
      const empty = {from: gap ? strictest : 0, to: gap ? null : strictest,
        includeFrom: isLoss(axis), includeTo:false, feasible:[], frontier:[]};
      if (gap) result.bands.push(empty);
      else result.bands.unshift(empty);
    }

    if (axis === 'phaseLoss' && result.candidates.length >= 2)
      result.widthPairs = widthPairs(result.bands, pool.rows);

    const pareto = initial.comparison.pareto;
    const reserve = [...pareto];
    const extreme = ordered.find(c => active.has(c.name));
    if (extreme) {
      const bestGroup = groups.find(g => g.names.includes(extreme.name));
      const best = extended.find(n => bestGroup.names.includes(n));
      if (!bestGroup.names.some(n => reserve.includes(n))) reserve.push(best || extreme.name);
    }
    result.strategies = {pareto, slater: initial.comparison.slater, reserve, extended};
    result.cover = [...cover.values()];
    for (const band of result.bands) {
      const allowed = new Set(band.feasible);
      const best = new Set(band.frontier.map(key));
      band.initial = active.size === allowed.size && [...active].every(n => allowed.has(n));
      band.outcomes = {};
      for (const [strategy,names] of Object.entries(result.strategies)) {
        const kept = names.filter(n => allowed.has(n));
        const matched = new Set(kept.map(key).filter(k => best.has(k)));
        const status = !allowed.size ? 'none' : !names.length ? 'absent' : !kept.length ? 'empty' :
          matched.size === best.size ? 'full' : matched.size ? 'partial' : 'feasible';
        band.outcomes[strategy] = {status, kept};
      }
    }
    return result;
  }


  // Phase-loss caps form nested feasible sets. Precompute the best width at
  // each breakpoint, independently of the currently displayed Pareto goals.
  function widthPairs(bands, rows) {
    const first = new Map(), widths = new Map(rows.map(r => [r.name, r.width]));
    const reference = bands.map((band, index) => {
      if (!band.feasible.length) return null;
      let widthMm = Infinity;
      for (const name of band.feasible) {
        if (!first.has(name)) first.set(name, index);
        widthMm = Math.min(widthMm, widths.get(name));
      }
      return {widthMm, best:band.feasible.filter(n => le(widths.get(n), widthMm))};
    });
    const designs = rows.filter(r => first.has(r.name)).map(r => ({
      name:r.name, widthMm:r.width, firstBand:first.get(r.name)
    })).sort((a,b) => a.widthMm - b.widthMm);
    const start = reference.findIndex(r => r !== null);
    const pairs = [];
    let minWorstExtraMm = Infinity;
    const study = {designs, reference, pairs};
    for (let i=0; i<designs.length; i++) for (let j=i+1; j<designs.length; j++) {
      const a = designs[i].firstBand, b = designs[j].firstBand;
      const one = Math.min(a,b), both = Math.max(a,b);
      const lost = one > start ? {from:bands[start].from, to:bands[one].from} : null;
      const pair = {members:[i,j], lost, worstExtraMm:null, optimal:false};
      pairs.push(pair);
      if (lost) continue;
      // The pair's minimum width is constant until the second member
      // enters, then constant again. The full-list minimum never increases.
      // Thus only the last band of each nonempty segment can be worst.
      const last = pairCell(study, pair, bands.length - 1).extraMm;
      const before = both > one ? pairCell(study, pair, both - 1).extraMm : 0;
      pair.worstExtraMm = Math.max(before, last);
      minWorstExtraMm = Math.min(minWorstExtraMm, pair.worstExtraMm);
    }
    for (const p of pairs)
      p.optimal = !p.lost && le(p.worstExtraMm, minWorstExtraMm);
    return {...study, minWorstExtraMm};
  }

  // Reconstruct a cell on demand. The JSON report stays quadratic, without
  // duplicating the whole interval table for every pair of designs.
  function pairCell(study, pair, index) {
    const ref = study.reference[index];
    const kept = pair.members.map(i => study.designs[i]).filter(d => d.firstBand <= index);
    if (!ref || !kept.length)
      return {status:ref ? 'lost' : 'none', best:[], widthMm:null, extraMm:null};
    const widthMm = Math.min(...kept.map(d => d.widthMm));
    const extraMm = le(widthMm, ref.widthMm) ? 0 : comparable(widthMm - ref.widthMm);
    return {status:'ok', widthMm, extraMm,
      best:kept.filter(d => le(d.widthMm, widthMm)).map(d => d.name)};
  }


  const identity = row => JSON.stringify(geometry.physical(row.geometry));
  const violates = row => !!row.failed?.length || row.scenarios.some(s => s.status === 'fail');

  // The original names address a frozen pool. Match the revised designs by
  // physical geometry even if a draft was renamed or a new design was added.
  function summarize(previous, now, names = null) {
    const out = {total:0, pass:[], fail:[], unknown:[], removed:[]};
    for (const old of previous.rows) {
      if (names && !names.has(old.name)) continue;
      out.total++;
      const row = now.get(identity(old));
      if (!row) out.removed.push(old.name);
      else if (row.verdict === 'pass') out.pass.push(row.name);
      else if (violates(row)) out.fail.push(row.name);
      else out.unknown.push(row.name);
    }
    return out;
  }

  function compareRevision(previous, current) {
    if (!previous?.comparison?.pareto.length || Object.values(current.limits).every(v => v === null))
      return null;
    const now = new Map(current.rows.map(row => [identity(row), row]));
    return {
      pareto: summarize(previous, now, new Set(previous.comparison.pareto)),
      slater: summarize(previous, now, new Set(previous.comparison.slater)),
      all: summarize(previous, now)
    };
  }

  const selectable = r => r.verdict === 'pass' || r.verdict === 'unrated';

  // These are two explicit engineering choices, not inferred order histories.
  // Count jobs represented by the two reports. Neither local record IDs nor
  // matching configurations tell us how often the solver was actually run.
  function compareSets(previous, current, sets, cfgKey) {
    const eligible = new Set(previous.rows.filter(selectable).map(r => r.name));
    const {regular, reserve} = sets;
    if (![regular, reserve].every(list => Array.isArray(list) && list.length &&
        new Set(list).size === list.length && list.every(name => eligible.has(name))) ||
        regular.length !== reserve.length)
      throw Error('Выберите одинаковое ненулевое число разных допустимых вариантов в каждом наборе.');
    if (Object.values(current.limits).every(v => v === null)) return null;
    const now = new Map(current.rows.map(row => [identity(row), row]));
    const all = summarize(previous, now, eligible);
    function outcomes(list) {
      const kept = new Set(list);
      const result = summarize(previous, now, kept);
      const jobs = {same:0, available:0, missing:0, conflict:0, invalid:0};
      for (const old of previous.rows) {
        if (!kept.has(old.name)) continue;
        const row = now.get(identity(old));
        if (!row) continue;
        const previouslyChecked = new Set(old.scenarios.filter(s =>
          s.evidence.length && s.status !== 'conflict').map(s => cfgKey(s.job)));
        for (const s of row.scenarios) {
          if (['missing', 'conflict', 'invalid'].includes(s.status)) jobs[s.status]++;
          else if (previouslyChecked.has(cfgKey(s.job))) jobs.same++;
          else jobs.available++;
        }
      }
      const outcome = result.pass.length ? 'retained' : result.fail.length < result.total ?
        'unknown' : all.pass.length ? 'lost' : all.fail.length === all.total ? 'none' : 'unknown';
      return {...result, outcome, jobs};
    }
    return {regular:outcomes(regular), reserve:outcomes(reserve), all,
      shared:regular.filter(n => reserve.includes(n))};
  }

  function mount(doc, app) {
    const get = name => doc.getElementById('selection' + name[0].toUpperCase() + name.slice(1));
    const format = n => n.toLocaleString('ru-RU', {maximumSignificantDigits: 12});
    joint.mountCatalog(get('catalogBody'), app.download);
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
    const pendingSets = {regular:new Set(), reserve:new Set()};
    const clearSets = () => Object.values(pendingSets).forEach(set => set.clear());
    const metadata = () => state ? {selection: clone(state)} : {};
    function load(saved) {
      state = saved ? clone(saved) : null;
      reference = null;
      clearSets();
      for (const key of fields) get(key).value = state?.[key] || '';
      get('drafts').checked = state?.drafts || false;
      get('sweepAxis').value = state?.sweepAxis || '';
      for (const key of goalKeys) goalField(key).checked = state?.goals.includes(key) || false;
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

    const axisName = a => a.label + (a.current ? ' при ' + format(a.current) + ' А' : '');
    const axisTitle = a => axisName(a) + ', ' + a.unit + (a.direction === 'min' ? ' ↓' : ' ↑');
    const goalKeys = Object.keys(criteria);
    const goalField = key => get('goal' + key[0].toUpperCase() + key.slice(1));
    for (const key of goalKeys) {
      goalField(key).onchange = () => {
        if (!state) return;
        state.goals = goalKeys.filter(k => goalField(k).checked);
        save();
        render();
      };
    }

    // Only plot a two-dimensional comparison, never a projection of a larger frontier.
    function scatter(comparison) {
      const {axes, entries, compared, constantAxes} = comparison;
      if (axes.length !== 2 || compared < 2 || constantAxes.length) return null;
      const points = entries.map((entry, i) => ({...entry, number: i + 1}))
        .filter(p => !['excluded','pending'].includes(p.rank));
      function svg(tag, attrs, text) {
        const el = doc.createElementNS('http://www.w3.org/2000/svg', tag);
        for (const [k,v] of Object.entries(attrs)) el.setAttribute(k, v);
        if (text) el.textContent = text;
        return el;
      }
      const plot = svg('svg', {viewBox:'0 0 530 262', role:'img',
        'aria-label':'Номера точек соответствуют строкам таблицы. ' + axes.map(axisTitle).join(' и ')});
      const ranges = axes.map((_, i) => {
        const values = points.map(p => p.values[i]);
        return [Math.min(...values), Math.max(...values)];
      });
      const position = (i, v) => (v - ranges[i][0]) / (ranges[i][1] - ranges[i][0]);
      const label = (x,y,text,anchor = 'middle') => plot.append(svg('text',
        {x,y,'text-anchor':anchor,fill:'#c6deea','font-size':13}, text));
      const tick = v => v.toLocaleString('ru-RU', {maximumSignificantDigits: 9});
      const left = 123, top = 45, width = 339, height = 152;
      // Do not hide coincident or nearly coincident options behind a marker.
      const occupied = [];
      for (const p of points) {
        const x = width*position(0, p.values[0]), y = height*position(1, p.values[1]);
        if (occupied.some(q => Math.hypot(q.x-x,q.y-y) < 26)) return null;
        occupied.push({x,y});
      }
      label(10, 15, axisTitle(axes[1]), 'start');
      label(left + width/2, 255, axisTitle(axes[0]));
      for (let k=0; k<=2; k++) {
        const t=k/2, x=left + width*t, y=top + height*(1-t);
        const scale = i => tick(ranges[i][0] + (ranges[i][1] - ranges[i][0])*t);
        plot.append(svg('path', {d:'M'+x+' '+top+'v'+height+' M'+left+' '+y+'h'+width,
          fill:'none',stroke:'#3d586c'}));
        label(x,227,scale(0));
        label(left-21,y+4,scale(1),'end');
      }
      for (const p of points) {
        const x = left + width*position(0,p.values[0]), y = top + height*(1-position(1,p.values[1]));
        const g = svg('g', {transform:'translate('+x+','+y+')'});
        g.append(svg('title',{}, p.name + ' · ' + ranks[p.rank]),
          svg('circle',{r:12,fill:({pareto:'#87e3c9',slater:'#9bc9ff',dominated:'#b3c3cf'})[p.rank]}),
          svg('text', {x:0,y:4,fill:'#102535','text-anchor':'middle','font-size':12,'font-weight':700},
            String(p.number)));
        plot.append(g);
      }
      return plot;
    }

    get('sweepAxis').onchange = () => {
      if (!state) return;
      state.sweepAxis = get('sweepAxis').value;
      save();
      render();
    };

    function bandLabel(b) {
      if (b.to === null) return (b.includeFrom ? 'от ' : 'свыше ') + format(b.from);
      return (b.includeFrom ? '[' : '(') + format(b.from) + ' … ' + format(b.to) + (b.includeTo ? ']' : ')');
    }

    function sweepCSV(sweep, axes, describe) {
      const criteria = axes.map(axisTitle).join(' | ');
      const group = list => list.map(describe).join(' | ');
      const decimal = value => value === null ? '' : String(Number(value.toPrecision(15))).replace('.', ',');
      const data = [['Критерии','Параметр','Предел в исходном ТЗ','От','Включая нижнюю границу','До','Включая верхнюю границу',
        'Отбор','Оставлены при отборе','Допустимы из оставленных','Допустимы из полного списка','Парето полного списка','Итог']];
      for (const b of sweep.bands) for (const [k, names] of Object.entries(sweep.strategies)) {
        const {status, kept} = b.outcomes[k];
        data.push([criteria, sweepLabels[sweep.axis], decimal(sweep.baseline), decimal(b.from), b.includeFrom ? 'да' : 'нет',
          decimal(b.to), b.includeTo ? 'да' : 'нет', strategyLabels[k], group(names), group(kept),
          group(b.feasible), group(b.frontier), outcomeLabels[status]]);
      }
      const quote = value => '"' + value.replaceAll('"','""') + '"';
      return '\uFEFF' + data.map(line => line.map(quote).join(';')).join('\r\n') + '\r\n';
    }

    function pairCSV(sweep, name) {
      const s = sweep.widthPairs;
      const decimal = x => x === null ? '' : String(Number(x.toPrecision(15))).replace('.', ',');
      const line = fields => fields.map(v => '"' + String(v).replaceAll('"','""') + '"').join(';');
      const group = list => list.map(name).join(' | ');
      const lines = [line(['Предел каждой фазы от, включительно, Вт/м',
        'До, исключительно, Вт/м (пусто — без верхней границы)', 'Вариант 1', 'Вариант 2',
        'Самые узкие из полного списка', 'Мин. ширина полного списка, мм', 'Итог',
        'Самые узкие из пары', 'Мин. ширина пары, мм', 'Проигрыш по ширине, мм',
        'Сохраняет решение везде', 'Наибольший проигрыш при полном покрытии, мм', 'Оптимальная пара'])];
      for (const [i,b] of sweep.bands.entries()) {
        const ref = s.reference[i];
        for (const pair of s.pairs) {
          const cell = pairCell(s, pair, i);
          lines.push(line([decimal(b.from), decimal(b.to), ...pair.members.map(j => name(s.designs[j].name)),
            ref ? group(ref.best) : '', ref ? decimal(ref.widthMm) : '',
            {none:'Нет решения в полном списке',lost:'Решение потеряно',ok:'Решение сохранено'}[cell.status],
            group(cell.best), decimal(cell.widthMm), decimal(cell.extraMm), pair.lost ? 'Нет' : 'Да',
            decimal(pair.worstExtraMm), pair.optimal ? 'Да' : 'Нет']));
        }
      }
      return '\uFEFF' + lines.join('\r\n') + '\r\n';
    }

    function showWidthPairs(box, sweep, rows) {
      const s = sweep.widthPairs;
      const pitches = new Map(rows.filter(r => (r.name === 'Исходная' || r.name.startsWith('Шаг ')) &&
        !Object.hasOwn(r.geometry, 'phase_centers_mm')).map(r =>
          [r.name, String(r.geometry.phase_pitch_mm).replace('.', ',')]));
      const name = key => pitches.has(key) ? 'Шаг ' + pitches.get(key) + ' мм' : key;
      const pairName = p => {
        const keys = p.members.map(j => s.designs[j].name);
        return keys.every(k => pitches.has(k)) ?
          'Шаги ' + keys.map(k => pitches.get(k)).join(' и ') + ' мм' : keys.map(name).join(' + ');
      };
      const best = s.pairs.filter(p => p.optimal);
      const section = make('section','');
      section.dataset.pairStudy = '';
      const title = make('div','','row space');
      title.append(make('h3', 'Все пары по ширине при изменении пофазного предела'),
        button('Скачать все пары CSV', 'pairs-csv', () => app.download('ipb-width-pairs.csv',
          pairCSV(sweep, name), 'text/csv;charset=utf-8')));
      section.append(title, make('p', 'Сначала сохраняем решение везде, где оно есть в полном списке. Среди таких пар выбираем наименьший максимальный проигрыш по ширине. Остальные требования фиксированы.', 'note'));
      const summary = make('p', '');
      summary.append(make('strong', (best.length === 1 ? 'Лучшая пара — ' + pairName(best[0]).replace(/^Шаги /,'шаги ') :
        'Равноценных лучших пар — ' + best.length) + '. Наибольший проигрыш — ' + format(s.minWorstExtraMm) + ' мм.'));
      section.append(summary);
      const scroll = make('div','','scroll'), controls = make('div','','row');
      section.append(controls, scroll);
      const pageSize = 4;
      function draw(start) {
        const pairs = s.pairs.slice(start, start + pageSize);
        controls.replaceChildren();
        if (s.pairs.length > pageSize) {
          const prev = button('Назад', 'pairs-prev', () => draw(start-pageSize));
          const next = button('Дальше', 'pairs-next', () => draw(start+pageSize));
          prev.disabled = start === 0;
          next.disabled = start + pageSize >= s.pairs.length;
          controls.append(prev, make('span', 'Пары ' + (start+1) + '–' + (start+pairs.length) +
            ' из ' + s.pairs.length), next);
        }
        const table = make('table','','table'), head = make('tr','');
        table.setAttribute('aria-label','Минимальная ширина и проигрыш для каждой пары');
        head.append(make('th','Предел на фазу, Вт/м'), make('th','Полный список'));
        for (const pair of pairs) {
          const th = make('th',pairName(pair));
          if (pair.optimal) th.append(make('div', 'Лучший результат', 'note'));
          head.append(th);
        }
        table.createTHead().append(head);
        const body = table.createTBody();
        for (const [i,band] of sweep.bands.entries()) {
          const tr = make('tr',''), interval = make('th',bandLabel(band));
          tr.dataset.widthBand = i;
          interval.scope = 'row';
          if (band.initial && sweep.baseline !== null) interval.append(make('div', 'Текущий предел', 'note'));
          const ref = s.reference[i];
          const full = make('td', ref ? format(ref.widthMm) + ' мм' : 'Нет решения');
          if (ref) full.append(make('div', ref.best.map(name).join(', '), 'note'));
          tr.append(interval, full);
          for (const pair of pairs) {
            const cell = pairCell(s, pair, i);
            const td = make('td','');
            td.dataset.outcome = cell.status === 'none' ? 'none' : cell.status === 'lost' ?
              'empty' : cell.extraMm ? 'feasible' : 'full';
            if (cell.status !== 'ok') td.textContent = cell.status === 'none' ? '—' : 'Решение потеряно';
            else td.append(make('strong', (cell.extraMm > 0 ? '+' : '') + format(cell.extraMm) + ' мм'),
              make('div', cell.best.map(name).join(', '), 'note'));
            tr.append(td);
          }
          body.append(tr);
        }
        const foot = make('tr','');
        const th = make('th','Наибольший проигрыш');
        th.colSpan = 2;
        foot.append(th);
        for (const pair of pairs) {
          const td = make('td',pair.lost ? 'Есть потеря решения' : format(pair.worstExtraMm) + ' мм');
          td.dataset.outcome = pair.lost ? 'empty' : pair.optimal ? 'full' : 'feasible';
          foot.append(td);
        }
        table.createTFoot().append(foot);
        scroll.replaceChildren(table);
        scroll.scrollLeft = 0;
      }
      draw(0);
      section.append(make('p', 'Для каждой пары показаны проигрыш по ширине и самый узкий доступный вариант. Прочерк означает, что ни одна конструкция из полного списка не проходит. Левая граница включена, правая исключена. Частоты изменения требований неизвестны.', 'note'));
      box.append(section, make('h3','Сравнение стратегий по отмеченным критериям'));
    }


    function showSweep(report) {
      const box = get('sweep'), sweep = report.sweep;
      if (!state.sweepAxis) return;
      box.hidden = false;
      const title = make('div', '', 'row space');
      title.append(make('h3', 'Устойчивость отбора при изменении ТЗ'));
      box.append(title);
      if (!sweep) {
        box.append(make('p', 'Отметьте хотя бы один критерий сравнения конструкций.', 'note'));
        return;
      }
      if (sweep.excluded.length)
        box.append(make('p','Вне анализа из-за ошибок задания или других обязательных требований — ' +
          sweep.excluded.join(', ') + '.', 'note'));
      if (sweep.incomplete.length) {
        const warning = make('div', 'Для анализа всех интервалов нужны однозначные данные. Проверьте архив или подготовьте недостающие расчёты.', 'note');
        warning.dataset.incomplete = '';
        box.append(warning);
        for (const r of sweep.incomplete) {
          const info = make('details', '');
          info.append(make('summary', r.name + ' · уточнить данные FEMM'));
          for (const s of r.scenarios) {
            if (s.evidence.length > 1) info.append(make('p', 'Получены разные значения потерь при одном токе.'));
            info.append(scenarioLine(s, report.limits));
          }
          box.append(info);
        }
        return;
      }
      if (sweep.joint) {
        const g = report.rows[0].geometry;
        box.append(make('p', 'Исходная конструкция · ' + geometry.describe(g, format), 'note'));
        joint.render(box, sweep.joint, sweep.baseline, app.download);
        return;
      }
      if (!sweep.bands.length) {
        box.append(make('p','Нет подходящих вариантов даже после снятия выбранных ограничений.'));
        return;
      }
      if (sweep.widthPairs) showWidthPairs(box, sweep, report.rows);
      const keys = Object.keys(sweep.strategies);
      const base = report.rows[0];
      const describe = name => name === base.name && !Object.hasOwn(base.geometry, 'phase_centers_mm')
        ? name + ' (шаг ' + format(base.geometry.phase_pitch_mm) + ' мм)' : name;
      const names = items => items.map(describe).join(', ');
      const axes = report.comparison.axes;
      title.append(button('Скачать таблицу CSV', 'sweep-csv', () =>
        app.download('ipb-sensitivity-' + sweep.axis + '.csv', sweepCSV(sweep, axes, describe), 'text/csv;charset=utf-8')));
      box.append(make('p', 'Отбор сделан по текущему ТЗ. Меняется только один предел. Во всех интервалах сравниваем с полным набором по исходным критериям — ' +
        axes.map(axisTitle).join(', ') + '.', 'note'));
      const scroll = make('div', '', 'scroll'), table = make('table', '', 'table');
      const head = make('tr', '');
      for (const text of [sweepLabels[sweep.axis], 'Парето при новом ТЗ', ...keys.map(k =>
        strategyLabels[k] + ' (' + sweep.strategies[k].length + ')')]) head.append(make('th', text));
      table.createTHead().append(head);
      const body = table.createTBody();
      for (const [i,b] of sweep.bands.entries()) {
        const tr = make('tr', '');
        tr.dataset.band = i;
        const interval = make('th', bandLabel(b));
        interval.scope = 'row';
        if (b.initial) interval.append(make('div', 'Исходное ТЗ', 'note'));
        tr.append(interval, make('td', names(b.frontier) || 'Нет допустимых'));
        for (const k of keys) {
          const outcome = b.outcomes[k];
          const td = make('td', outcome.status === 'none' ? '—' : outcomeLabels[outcome.status]);
          td.dataset.strategy = k;
          td.dataset.outcome = outcome.status;
          if (outcome.kept.length) td.title = 'Проходят — ' + names(outcome.kept);
          tr.append(td);
        }
        body.append(tr);
      }
      scroll.append(table);
      box.append(scroll);
      box.append(make('p', 'Квадратная скобка включает границу, круглая исключает. Число в заголовке — размер сохранённого набора. Прочерк означает, что допустимых решений нет даже в полном списке.', 'note'));
      const reserve = sweep.strategies.reserve.filter(n => !sweep.strategies.pareto.includes(n));
      if (reserve.length) box.append(make('p', 'Резерв к исходному множеству Парето — ' + names(reserve) + '.'));
      const byName = new Map(sweep.candidates.map(c => [c.name, c.values]));
      for (const b of sweep.bands) {
        const {status, kept} = b.outcomes.reserve;
        if (status !== 'feasible' || kept.length !== 1 || b.frontier.length !== 1) continue;
        const best = b.frontier[0], alternative = kept[0];
        const diff = axes.flatMap((a,i) => {
          const delta = comparable(byName.get(alternative)[i]) - comparable(byName.get(best)[i]);
          return delta === 0 ? [] : [axisName(a) + ' ' + (delta > 0 ? '+' : '−') +
            Math.abs(delta).toLocaleString('ru-RU', {maximumSignificantDigits: 8}) + ' ' + a.unit];
        });
        box.append(make('p', 'В интервале ' + bandLabel(b) + ' у варианта «' + describe(alternative) +
          '» по сравнению с «' + describe(best) + '» следующие отличия. ' + diff.join(', ') + '.', 'note'));
      }
      box.append(make('p', 'Минимальный набор для сохранения всех оптимальных сочетаний показателей во всех выполнимых интервалах — ' +
        names(sweep.cover) + '.'));
      const explain = make('details', '');
      explain.append(make('summary', 'Как устроен эксперимент и что сохранено'),
        make('p', '«Весь фронт» означает, что доступны все сочетания значений критериев из множества Парето при новом ТЗ. Равнозначные конструкции взаимозаменяемы в этом тесте. «Только допустимые» означает, что решение есть, но ни одно из лучших сочетаний не сохранилось.', 'note'),
        make('p', 'К исходному множеству Парето можно добавить одну конструкцию с наибольшим запасом по проверяемому пределу. Последний столбец учитывает этот запас как дополнительный критерий при первоначальном отборе. При оценке результата исходные критерии не меняются.', 'note'));
      for (const k of keys) explain.append(make('p', strategyLabels[k] + ' — ' +
        (names(sweep.strategies[k]) || 'пустой набор') + '.', 'note'));
      explain.append(make('p', 'Каждая граница взята из данных конструкции или расчёта. Для предела потерь используется наибольшее значение по указанным токам. Минимальный набор ищется среди всех вариантов, включая возвращающиеся при ослаблении предела. Интервалы не задают вероятности изменения ТЗ.', 'note'));
      box.append(explain);
    }

    function showSets(report, remember) {
      const panel = get('pair'), body = get('pairBody');
      const eligible = report.rows.filter(selectable);
      const sets = reference?.sets;
      panel.hidden = !sets && eligible.length < 2;
      body.replaceChildren();
      if (panel.hidden) {
        clearSets();
        return;
      }
      const groups = [['regular', 'Обычный отбор'], ['reserve', 'С резервом']];
      const describe = row => row.name === 'Исходная' && !Object.hasOwn(row.geometry, 'phase_centers_mm') ?
        row.name + ' (шаг ' + format(row.geometry.phase_pitch_mm) + ' мм)' : row.name;
      const table = make('table', '', 'table');
      const header = make('tr', '');
      for (const t of ['Вариант', ...groups.map(g => g[1])]) header.append(make('th', t));
      table.append(header);
      if (!sets) {
        body.append(make('p', 'До изменения ТЗ вручную выберите одинаковое число вариантов в двух столбцах. Можно включить один вариант в оба набора. После фиксации скачайте проверку JSON. Смена проекта, обновление исходной конструкции или перезагрузка страницы сбросят фиксацию.', 'note'));
        // Background archive loads may re-render this form between clicks.
        // Never transfer a selection to a different geometry with the same name.
        const items = eligible.map(row => ({row, id:identity(row)}));
        const active = new Set(items.map(item => item.id));
        for (const set of Object.values(pendingSets)) {
          for (const id of set) if (!active.has(id)) set.delete(id);
        }
        const names = key => items.filter(item => pendingSets[key].has(item.id)).map(item => item.row.name);
        const saveSets = button('Зафиксировать два набора', 'freeze', () => {
          const sets = {regular:names('regular'), reserve:names('reserve')};
          clearSets();
          remember(sets);
        });
        const count = make('span', '', 'note');
        const refresh = () => {
          const a = pendingSets.regular.size, b = pendingSets.reserve.size;
          saveSets.disabled = !a || a !== b;
          count.textContent = 'Выбрано ' + a + ' и ' + b;
        };
        for (const {row, id} of items) {
          const tr = make('tr', '');
          tr.append(make('td', describe(row)));
          for (const [k, label] of groups) {
            const td = make('td', ''), input = make('input', '');
            input.type = 'checkbox';
            input.dataset.set = k;
            input.checked = pendingSets[k].has(id);
            input.setAttribute('aria-label', label + ' · ' + describe(row));
            input.onchange = () => {
              if (input.checked) pendingSets[k].add(id);
              else pendingSets[k].delete(id);
              refresh();
            };
            td.append(input);
            tr.append(td);
          }
          table.append(tr);
        }
        refresh();
        const controls = make('div', '', 'row');
        controls.append(saveSets, count);
        body.append(table, controls);
        return;
      }
      const result = compareSets(reference.report, report, sets, app.cfgKey);
      const descriptions = rows => new Map(rows.map(r => [r.name, describe(r)]));
      const original = descriptions(reference.report.rows), revised = descriptions(report.rows);
      for (const [k, label] of groups)
        body.append(make('p', label + ' — ' + sets[k].map(name => original.get(name)).join(', ') + '.'));
      if (result) {
        const labels = {retained:'Есть решение', lost:'Решение потеряно', none:'В исходном пуле нет решения', unknown:'Недостаточно данных'};
        const row = (label, f) => {
          const tr = make('tr', '');
          tr.append(make('td', label));
          for (const [k] of groups) tr.append(make('td', String(f(result[k]))));
          table.append(tr);
        };
        header.firstChild.textContent = 'Показатель';
        row('Вывод по текущему ТЗ', r => labels[r.outcome]);
        row('Проходят', r => r.pass.length + ' из ' + r.total);
        row('Какие проходят', r => r.pass.map(name => revised.get(name)).join(', ') || '—');
        row('Без вывода, включая удалённые', r => r.unknown.length + r.removed.length);
        row('Задания с данными в обеих проверках', r => r.jobs.same);
        row('Другие задания с результатом сейчас', r => r.jobs.available);
        row('Нет результата', r => r.jobs.missing);
        row('Конфликт или ошибка задания', r => r.jobs.conflict + r.jobs.invalid);
        body.append(table, make('p', 'Общих вариантов — ' + result.shared.length +
          '. Из всех ранее допустимых проходят ' + result.all.pass.length + ' из ' + result.all.total +
          '. Считаются задания для текущей проверки потерь после отбора по геометрии. Для подсчёта запусков FEMM и затрат нужен журнал работ.', 'note'));
      } else body.append(make('p', 'Задайте хотя бы одно требование для сравнения.', 'note'));
      body.append(button('Снять фиксацию и выбрать заново', 'reset-sets', () => {
        reference = null;
        render();
      }));
      return result;
    }

    function showRevision(revision) {
      const box = get('revision');
      if (!revision) return;
      box.hidden = false;
      box.append(make('h3', 'Сколько вариантов выдержали пересмотр ТЗ'));
      const counts = make('div', '', 'row');
      for (const [k, title] of [['pareto','Парето'],['slater','Слейтер'],['all','Весь список']]) {
        const part = revision[k];
        const unresolved = part.unknown.length + part.removed.length;
        const text = title + ' · ' + part.pass.length + ' из ' + part.total +
          (unresolved ? ' · без вывода ' + unresolved : '');
        counts.append(make('span', text, 'badge ' + (part.pass.length ? 'good' : 'warn')));
      }
      box.append(counts);
      const {pareto, all} = revision;
      if (pareto.fail.length === pareto.total && all.pass.length) {
        box.append(make('p', 'Если бы оставили только прежнее множество Парето, ни один вариант не прошёл бы новые требования при всех токах. Из полного списка проходят следующие варианты. ' +
          all.pass.join(', ') + '.'));
      }
      let note = 'Показано, сколько конструкций из каждого запомненного набора проходят текущие требования при всех заданных токах. Новые конструкции в подсчёт не входят.';
      if (all.removed.length) note += ' Отсутствуют в текущем списке — ' + all.removed.join(', ') + '.';
      if (all.unknown.length) note += ' Не хватает данных для вывода — ' + all.unknown.join(', ') + '.';
      if (reference.report.comparison.pending) note += ' На момент запоминания сравнение было предварительным.';
      box.append(make('p', note, 'note'));
    }

    function showComparison(report) {
      const front = get('front'), c = report.comparison;
      if (!c) return;
      front.hidden = false;
      front.append(make('h3', 'Сравнение по выбранным критериям'));
      const header = make('div', '', 'row');
      header.append(make('span', 'Сопоставимо ' + c.compared + ' из ' + c.entries.length),
        make('span', 'Парето · ' + c.pareto.length, 'badge good'),
        make('span', 'Слейтер · ' + c.slater.length, 'badge'));
      if (c.pending) header.append(make('span', 'Нужны данные · ' + c.pending, 'badge warn'));
      front.append(header);
      const table = make('table', '', 'table'), tr = make('tr', '');
      for (const title of ['Вариант', ...c.axes.map(axisTitle), 'Вывод среди сопоставимых вариантов'])
        tr.append(make('th', title));
      table.createTHead().append(tr);
      const body = table.createTBody();
      c.entries.forEach((entry, i) => {
        const row = report.rows[i], line = make('tr', '');
        line.dataset.rank = entry.rank;
        const name = make('td', '');
        name.append(button((i+1) + '. ' + entry.name, 'details', () => {
          const card = get('rows').querySelectorAll('[data-verdict]')[i];
          card.focus({preventScroll:true});
          card.scrollIntoView({block:'start'});
        }));
        line.append(name);
        for (const value of entry.values) line.append(make('td', value === null ? '—' : format(value)));
        const result = make('td', '');
        result.append(make('strong', ranks[entry.rank]));
        let why;
        if (entry.witness) {
          const gains = entry.witness.better.map(k => axisName(c.axes[k]).toLowerCase()).join(', ');
          why = 'Преимущество варианта «' + entry.witness.name + '» — ' + gains + '.';
        } else if (entry.rank === 'excluded') {
          why = row.errors.length ? 'Ошибка задания' : row.failed.length ? 'Нарушена геометрия по ТЗ' :
            'Есть превышение хотя бы при одном токе';
        } else if (entry.rank === 'pending') {
          why = entry.mayDisplace.length ? 'Может вытеснить из множества Парето — ' +
            entry.mayDisplace.join(', ') : c.pareto.length ?
              'Даже в лучшем случае не вытеснит текущие варианты Парето.' : 'Нет полностью оценённых вариантов.';
        }
        if (why) result.append(make('div', why, 'note'));
        if (reference) {
          const old = reference.statuses.get(identity(row));
          if (old?.rank && old.rank !== entry.rank)
            result.append(make('div', 'Ранее — ' + ranks[old.rank], 'note'));
        }
        line.append(result);
        body.append(line);
      });
      const display = make('div', ''), scroll = make('div', '', 'scroll');
      const chart = scatter(c);
      if (chart) {
        display.className = 'plot';
        display.append(chart);
      }
      scroll.append(table);
      display.append(scroll);
      front.append(display);
      if (c.pending) front.append(make('p', 'Сравнение предварительное. Для части вариантов не хватает данных или расходятся расчёты. Все варианты остаются в списке.', 'note'));
      if (c.goals.some(isLoss)) front.append(make('p', 'Порядок по потерям отражает расчётные значения. Погрешность FEMM здесь не оценивалась.', 'note'));
      if (c.constantAxes.length) front.append(make('p', 'Одинаковые показатели — ' +
        c.constantAxes.map(i => axisName(c.axes[i]).toLowerCase()).join(', ') +
        '. Поэтому ни один вариант не выигрывает строго по всем критериям и все сопоставимые варианты входят в множество Слейтера.', 'note'));
      const help = make('details', '');
      help.append(make('summary','Как читать сравнение'),
        make('p', 'Для попадания в множество Парето у конструкции не должно быть конкурента, который не хуже по всем критериям и лучше хотя бы по одному. В множество Слейтера входят все конструкции, для которых нет конкурента, строго лучшего по каждому критерию. Оно включает множество Парето.', 'note'),
        make('p', 'Сравниваются варианты, которые проходят обязательные проверки при всех указанных токах. Без требований ТЗ сравниваются корректные варианты с полными данными. У потерь каждый ток образует отдельную координату. Значения сравниваются по 12 значащим цифрам. Погрешность расчёта и инженерная значимость различий не оценивались.', 'note'),
        make('p', 'Для неполных данных оценивается только возможность вытеснения. Вместо неизвестных потерь берётся их нижняя граница 0 Вт/м. В таблицу результатов это значение не подставляется. Нажмите название варианта для перехода к исходным данным и расчётам.', 'note'));
      front.append(help);
    }

    function scenarioLine(s, limits) {
      const status = {available: 'расчёт найден', pass: 'в пределах', fail: 'превышение', missing: 'нет подходящего результата среди загруженных',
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
      if (s.evidence.length && s.status !== 'conflict' && state.goals.some(k => isLoss(k) && score(s, k) === null))
        line.append(make('p', 'Для одного задания получены разные потери. Уточните результат для сравнения.', 'failed'));
      for (const e of s.evidence) {
        const row = make('div', '', 'row');
        const badSum = limits.loss !== null && !le(e.loss, limits.loss);
        const badPhase = limits.phaseLoss !== null && !le(e.phaseLoss, limits.phaseLoss);
        row.append(make('strong', 'Сумма ' + format(e.loss) + ' Вт/м' + (badSum ? ' · превышение' : ''), badSum ? 'failed' : ''),
          make('strong', 'Максимум (' + e.worstPhases.join(', ') + ') ' + format(e.phaseLoss) +
            ' Вт/м' + (badPhase ? ' · превышение' : ''), badPhase ? 'failed' : ''));
        const byPhase = make('div', '', 'row');
        for (const [phase, watts] of Object.entries(e.phases)) {
          const over = limits.phaseLoss !== null && !le(watts, limits.phaseLoss);
          byPhase.append(make('span', phase + ' · ' + format(watts) + ' Вт/м' +
            (over ? ' · превышение' : ''), over ? 'failed' : ''));
        }
        const source = make('div', '', 'row');
        source.append(
          make('span', e.label + ' · ' + e.source + ' · ' + e.id, 'note'),
          button('Результат', 'result', () => app.openResult(e.id)));
        line.append(row, byPhase, source);
      }
      return line;
    }

    function card(row, limits) {
      const block = make('section', '', 'card');
      block.dataset.verdict = row.verdict;
      block.tabIndex = -1;
      const title = make('div', '', 'row space');
      const style = row.verdict === 'pass' ? 'good' : row.verdict === 'unrated' ? '' : 'warn';
      title.append(make('h3', row.name), make('span', labels[row.verdict], 'badge ' + style));
      block.append(title);
      if (reference) {
        const old = reference.statuses.get(identity(row));
        block.append(make('div', !old ? 'Новый вариант' : old.verdict === row.verdict ?
          'Вывод по требованиям сохранился' : 'Ранее — ' + labels[old.verdict], 'note'));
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
      if (state.goals.includes('metal'))
        measures.append(make('strong', 'Сечение металла ' + format(row.metal) + ' мм²'));
      block.append(measures);
      if (row.scenarios.length || lossKeys.some(k => limits[k] !== null || state.goals.includes(k))) {
        if (row.failed.length) block.append(make('p', 'Потери не проверялись из-за ограничений по геометрии.', 'note'));
        else {
          const bounds = ['Потери FEMM с учётом оболочек'];
          if (limits.loss !== null) bounds.push('сумма ≤ ' + format(limits.loss) + ' Вт/м');
          if (limits.phaseLoss !== null) bounds.push('каждая фаза ≤ ' + format(limits.phaseLoss) + ' Вт/м');
          block.append(make('p', bounds.join(' · '), 'note'));
          for (const s of row.scenarios) block.append(scenarioLine(s, limits));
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
      get('pair').hidden = true;
      get('sweep').hidden = true;
      get('sweep').replaceChildren();
      get('revision').hidden = true;
      get('revision').replaceChildren();
      get('front').hidden = true;
      get('front').replaceChildren();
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
      get('summary').textContent = 'Вариантов — ' + report.rows.length + (unrated ? ' · без ограничений ТЗ' :
        ' · проходят заданные проверки — ' + passed) + (missing ? ' · недостающих расчётов — ' + missing : '');
      const revision = compareRevision(reference?.report, report);
      showRevision(revision);
      showSweep(report);
      showComparison(report);
      if (missing)
        rows.append(make('p', '«Открыть в расчёте» заменит задание редактора. Запуск выполняется отдельно.', 'note'));
      if (reference) get('reference').textContent = 'Сравнение с запомненными условиями в этой вкладке. ' + reference.caption;
      for (const row of report.rows) rows.append(card(row, report.limits));
      const remember = sets => {
        const {width, gap, loss, phaseLoss} = report.limits;
        reference = {
          report, sets,
          caption: [
            width === null ? '' : 'Ширина ≤ ' + width + ' мм',
            gap === null ? '' : 'Зазор ≥ ' + gap + ' мм',
            loss === null ? '' : 'Сумма потерь ≤ ' + loss + ' Вт/м',
            phaseLoss === null ? '' : 'Каждая фаза ≤ ' + phaseLoss + ' Вт/м',
            'Токи, А — ' + report.currents.join(', ')
          ].filter(Boolean).join(' · ') +
            '. Критерии — ' + (state.goals.map(k => criteria[k].label.toLowerCase()).join(', ') || 'не заданы') + '.',
          statuses: new Map(report.rows.map((r, i) => [identity(r), {
            verdict: r.verdict, rank: report.comparison?.entries[i].rank
          }]))
        };
        render();
      };
      get('remember').disabled = !!reference?.sets;
      get('remember').onclick = () => remember(null);
      const trial = showSets(report, remember);
      get('export').onclick = () => app.download('ipb-design-selection.json', JSON.stringify({
        schema: 'ipb-design-selection-v1', project: inputs.name, base: j,
        units: {width:'mm', gap:'mm', metal:'mm² (3 phases incl. shells)', current:'A RMS', loss:'W/m (3 phases incl. shells)',
          phases:'W/m per phase (conductor + its shell)', phaseLoss:'W/m (max of phases A, B, C)' },
        labels, ranks, ...report, ...(reference ? {baseline: reference.report, revision} : {}),
        ...(reference?.sets ? {sets:reference.sets, trial} : {})
      }, null, 2));
    }
    return {load, metadata, render};
  }
  return {readState, evaluate, compareRevision, compareSets, pairCell, mount};
});
