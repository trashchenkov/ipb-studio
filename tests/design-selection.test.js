const test = require('node:test');
const assert = require('node:assert/strict');
const geometry = require('../geometry_ui.js');
const {readState, evaluate, compareRevision, compareSets, pairCell} = require('../design_selection.js');

function example() {
  return {
    schema: 'ipb-femm-job-v1',
    geometry: {
      conductor_outer_diameter_mm: 951.5, conductor_wall_mm: 10.9,
      shell_outer_diameter_mm: 1498.6, shell_wall_mm: 6.86,
      phase_pitch_mm: 1727.2, display_length_m: 8
    },
    electrical: {frequency_hz: 50, phase_current_rms_A: 20000, mode: 'bonded'},
    materials: {rho20_ohm_m: 2.826e-8, alpha_per_K: 0.00403, conductor_C: 105, shell_C: 95},
    solver: {mesh_mm: 4, outer_radius_mm: 12000, software: 'FEMM 4.2'}
  };
}
const validate = job => geometry.errors(job.geometry);
const cfgKey = job => JSON.stringify({...job, geometry: geometry.physical(job.geometry)});
function run(options = {}, records = [], drafts = []) {
  const state = readState({base: example(), ...options}, validate);
  return evaluate(state, {drafts, records, validate, cfgKey});
}
function record(id, watts, current = 20000) {
  const job = example();
  job.electrical.phase_current_rms_A = current;
  const regions = ['main','shell'].flatMap(region =>
    ['A','B','C'].map(phase => ({phase, region, P_W_per_m: watts})));
  return {id, job, regions, label: id, source: 'test'};
}

test('no active limits cannot produce a positive recommendation', () => {
  assert.equal(run().rows[0].verdict, 'unrated');
  assert.equal(run({loss: '0'}).rows[0].verdict, 'unknown');
});

test('inclusive width and gap, decimal comma and duplicate pitches', () => {
  const options = {pitches: '1727,2; 1650; 1900; 1900', width: '4953', gap: '228,6'};
  const {rows} = run(options);
  assert.deepEqual(rows.map(r => r.verdict), ['pass','fail','fail']);
  assert.deepEqual(rows.map(r => r.failed), [[],['gap'],['width']]);
  assert.equal(run({...options, width: '5400'}).rows[2].verdict, 'pass');
  assert.equal(run({...options, gap: '228.600001'}).rows[0].verdict, 'fail');
});

test('roundoff when subtracting large diameters does not reject the exact gap', () => {
  const base = example();
  Object.assign(base.geometry, {phase_pitch_mm: 1508.1, shell_outer_diameter_mm: 1498});
  assert.equal(run({base, gap: '10.1'}).rows[0].verdict, 'pass');
});

test('invalid geometry stays visible and geometric rejections do not request FEMM', () => {
  const {rows} = run({pitches: '1250; 2000', width: '5000', loss: '100'});
  assert.deepEqual(rows.map(r => r.verdict), ['unknown','invalid','fail']);
  assert.deepEqual(rows.map(r => r.scenarios.length), [1,0,0]);
  assert.ok(rows[1].errors.length);
});

test('custom ABC centers support width and clearance, never silently change layout', () => {
  const base = example();
  base.geometry.phase_centers_mm = geometry.layout('vertical', 2000);
  const r = run({base, width: '1500', gap: '501.4'}).rows[0];
  assert.equal(r.width, 1498.6);
  assert.equal(r.verdict, 'pass');
  assert.throws(() => run({base, pitches:'1800'}), /в ряд/);
});

test('take only geometry from drafts and keep common conditions, without mutating drafts', () => {
  const draft = example();
  draft.geometry.phase_pitch_mm = 1800;
  draft.electrical.mode = 'isolated';
  draft.materials.conductor_C = 40;
  const before = JSON.stringify(draft);
  const {rows} = run({drafts:true, loss:'100', currents:'11000'}, [], [example(), draft, draft]);
  assert.equal(rows.length, 2);
  const j = rows[1].scenarios[0].job;
  assert.equal(j.materials.conductor_C, 105);
  assert.equal(j.electrical.mode, 'bonded');
  assert.equal(j.electrical.phase_current_rms_A, 11000);
  assert.equal(j.geometry.phase_pitch_mm, 1800);
  assert.equal(JSON.stringify(draft), before);
});

test('evidence covers all six regions and all required currents, with no interpolation', () => {
  const a = record('a', 10), b = record('b', 20, 22000);
  const options = {loss: '60', currents: '20000; 22000; 20000'};
  const result = run(options, [a,b]).rows[0];
  assert.equal(result.verdict, 'conditional');
  assert.deepEqual(result.scenarios.map(s => s.evidence[0].loss), [60,120]);
  assert.deepEqual(result.scenarios.map(s => s.evidence[0].id), ['a','b']);
  assert.equal(run({...options, loss:'120'}, [a,b]).rows[0].verdict, 'pass');
  assert.equal(run({...options, loss:'59.99'}, [a,b]).rows[0].verdict, 'fail');
  for (const one of [a,b]) assert.equal(run(options, [one]).rows[0].verdict, 'unknown');
  assert.equal(run({loss:'121',currents:'21000'}, [a,b]).rows[0].verdict, 'unknown');
});

test('two matching results that straddle the limit require review', () => {
  const r = run({loss:'100'}, [record('a',20),record('b',10)]).rows[0];
  assert.equal(r.verdict, 'unknown');
  assert.equal(r.scenarios[0].status, 'conflict');
  assert.equal(r.scenarios[0].evidence.length, 2);
});

test('loss checks cannot reuse incompatible conditions or coupled results', () => {
  for (const mutate of [
    r => r.job.materials.conductor_C++,
    r => r.job.solver.mesh_mm++,
    r => r.job.geometry.shell_wall_mm++,
    r => r.job.electrical.mode = 'isolated',
    r => r.job.electrical.frequency_hz++,
    r => r.requested_job = example(),
    r => r.thermal = {},
    r => r.job.electrical.fault_phasors_rms_A = [],
    r => r.job.fault_case = {},
    r => r.regions.pop(),
    r => r.regions[1] = r.regions[2],
    ...[null, '', NaN, -1, Infinity, '10'].map(x => r => r.regions[0].P_W_per_m = x)
  ]) {
    const r = record('x',10);
    mutate(r);
    assert.equal(run({loss:'100'}, [r]).rows[0].verdict, 'unknown', String(mutate));
  }
});

test('malformed constraints and unsupported studies never yield stale answers', () => {
  for (const options of [{width:'-1'}, {currents:'0'}, {gap:'NaN'}, {pitches:'1700;;1800'},
    {currents:'1e309'}, {loss:'10 W'}, {width:'0'}, {base:{...example(), thermal:{}}},
    {base:{...example(), fault_case:{}}}, {base:{...example(), schema:'other'}}]) {
    assert.throws(() => run(options));
  }
  assert.equal(readState(undefined, validate), null);
});

function computed(pitch, current, total, id = pitch + '-' + current) {
  const r = record(id, 0, current);
  r.job.geometry.phase_pitch_mm = pitch;
  r.regions[0].P_W_per_m = total;
  return r;
}

test('objectives are opt-in, independent from requirements, with known keys only', () => {
  assert.equal(run().comparison, null);
  assert.throws(() => run({goals: ['price']}), /критерий/);
  assert.throws(() => run({goals: 'width'}));
  const result = run({goals:['loss','loss'], width:'5000'});
  assert.equal(result.rows[0].verdict, 'pass');
  assert.equal(result.rows[0].scenarios[0].status, 'missing');
  assert.deepEqual(result.comparison.goals, ['loss']);
  assert.equal(result.comparison.entries[0].rank, 'pending');
  assert.equal(result.comparison.compared, 0);
  assert.deepEqual(result.comparison.pareto, []);
  assert.equal(run({loss:'100', goals:['gap']}).comparison.entries[0].rank, 'pending');
});

test('one vector per design, a separate loss axis per current, ties are retained', () => {
  const records = [
    computed(1727.2, 10000, 10), computed(1727.2, 20000, 30),
    computed(1800, 10000, 12), computed(1800, 20000, 28),
    computed(1900, 10000, 10), computed(1900, 20000, 32)
  ];
  for (const currents of ['10000;20000;10000', '20000;10000']) {
    const {rows, comparison: c} = run({goals:['loss'], pitches:'1800;1900', currents}, records);
    assert.deepEqual(rows.map(r => r.verdict), ['unrated','unrated','unrated']);
    assert.deepEqual(c.entries.map(e => e.rank), ['pareto','pareto','slater']);
    assert.deepEqual(c.pareto, rows.slice(0,2).map(r => r.name));
    assert.deepEqual(c.slater, rows.map(r => r.name));
    const witness = c.entries[2].witness;
    assert.equal(witness.name, rows[0].name);
    assert.deepEqual(witness.better.map(i => c.axes[i].current), [20000]);
  }
});

test('weak and strong frontiers are recomputed when criteria change', () => {
  const compare = goals => run({goals, pitches:'1900; 1950'}).comparison;
  const tradeoff = compare(['width','gap']);
  assert.equal(tradeoff.pareto.length, 3);
  assert.equal(compare(['width']).slater.length, 1);
  assert.equal(compare(['gap']).pareto[0], tradeoff.entries[2].name);
  const c = compare(['width','metal']);
  assert.deepEqual(c.constantAxes, [1]);
  assert.deepEqual(c.entries.map(e => e.rank), ['pareto','slater','slater']);
  assert.equal(compare(['metal']).pareto.length, 3);
});

test('sum metal area for three phases, including four angles and the three shells', () => {
  const draft = example();
  Object.assign(draft.geometry, {
    conductor_shape: 'four_angles', conductor_width_mm: 800, conductor_height_mm: 800,
    conductor_profile_thickness_mm: 10, conductor_gap_x_mm: 50, conductor_gap_y_mm: 50
  });
  const result = run({drafts:true, goals:['metal']}, [], [draft]);
  const shell = Math.PI * 6.86 * (1498.6 - 6.86);
  assert.ok(Math.abs(result.rows[0].metal - 3 * (Math.PI * 10.9 * (951.5 - 10.9) + shell)) < 1e-8);
  assert.ok(Math.abs(result.rows[1].metal - 3 * (4 * 10 * (750 - 10) + shell)) < 1e-8);
  assert.equal(result.comparison.entries[1].rank, 'pareto');
});

test('different loss results passing the same limit can still block numerical ranking', () => {
  const a = computed(1727.2, 20000, 80, 'a'), b = computed(1727.2, 20000, 95, 'b');
  for (const records of [[a,b], [b,a]]) {
    const {rows,comparison} = run({goals:['loss'],loss:'100'},records);
    assert.equal(rows[0].verdict, 'pass');
    assert.equal(comparison.entries[0].rank, 'pending');
    assert.deepEqual(comparison.entries[0].values, [null]);
    assert.equal(run({goals:['width'],loss:'100'},records).comparison.compared, 1);
  }
  assert.equal(run({goals:['loss']}, [a,a]).comparison.compared, 1);
});

test('incomplete alternatives get sensitivity bounds, never a zero-loss score', () => {
  const {comparison:c} = run({goals:['width','loss'], pitches:'1600;1900'}, [record('a',10)]);
  assert.deepEqual(c.entries.map(e => e.rank), ['pareto','pending','pending']);
  assert.deepEqual(c.entries[1].mayDisplace, [c.entries[0].name]);
  assert.deepEqual(c.entries[1].mayDisplaceWeak, [c.entries[0].name]);
  assert.deepEqual(c.entries[2].mayDisplace, []);
  assert.equal(c.entries[1].values[1], null);
  assert.deepEqual(c.pareto, [c.entries[0].name]);
});

test('one mandatory violation blocks all-current ranking even with other results missing', () => {
  const opts = {goals:['width'], loss:'100', currents:'10000;20000', pitches:'1000'};
  const a = record('a', 20), b = record('b', 10, 10000);
  for (const records of [[a],[a,b]]) {
    const {rows, comparison:c} = run(opts,records);
    assert.equal(rows[0].verdict, records.length === 2 ? 'conditional' : 'unknown');
    assert.deepEqual(c.entries.map(e => e.rank), ['excluded','excluded']);
    assert.deepEqual(c.pareto, []);
  }
  assert.equal(run({...opts,loss:'120'}, [a,b]).comparison.compared, 1);
});

test('revision of the minimum clearance restores the next feasible alternative', () => {
  const records = [computed(1727.2,20000,300),computed(1600,20000,280),computed(1616.2,20000,290)];
  const compare = gap => run({goals:['width','loss'],pitches:'1600;1616.2',gap}, records).comparison;
  const first = compare('100'), second = compare('110');
  assert.deepEqual(first.pareto,[first.entries[1].name]);
  assert.deepEqual(second.pareto,[first.entries[2].name]);
  assert.equal(second.entries[1].rank,'excluded');
  assert.deepEqual(compare('100'), first);
});

test('all pairs on a tied 3-by-3 loss grid agree with the definitions of Pareto and Slater', () => {
  const pitches = [1727.2, ...Array.from({length:8},(_,i) => 1800 + 10*i)];
  const sample = pitches.map((p,i) => [i % 3, Math.floor(i / 3)]);
  const records = pitches.flatMap((p,i) => [computed(p,1,sample[i][0]),computed(p,2,sample[i][1])]);
  const {comparison:c} = run({goals:['loss'],pitches:pitches.slice(1).join(';'),currents:'1;2'},records);
  for (const [i,[x,y]] of sample.entries()) {
    const pareto = !sample.some(([a,b]) => a <= x && b <= y && (a < x || b < y));
    const slater = !sample.some(([a,b]) => a < x && b < y);
    const name = c.entries[i].name;
    assert.equal(c.pareto.includes(name), pareto);
    assert.equal(c.slater.includes(name), slater);
    if (!pareto) assert.ok(c.entries[i].witness);
  }
});

test('screening comparison counts the same physical designs even after renaming or reordering', () => {
  const common = {goals:['width','metal'], pitches:'1600;1616.2', gap:'100'};
  const previous = run(common);
  const updated = run({...common, pitches:'1616.2;1600;2000', gap:'110'});
  const revision = compareRevision(previous, updated);
  assert.equal(revision.pareto.total, 1);
  assert.deepEqual(revision.pareto.fail, [previous.rows[1].name]);
  assert.equal(revision.slater.total, 3);
  assert.equal(revision.all.total, 3);
  assert.deepEqual(revision.all.pass, [previous.rows[0].name, previous.rows[2].name]);
  const draft = example();
  draft.geometry.phase_pitch_mm = 1600;
  const renamed = run({...common, pitches:'', drafts:true}, [], [draft]);
  const changed = compareRevision(previous, renamed);
  assert.deepEqual(changed.pareto.pass, [renamed.rows[1].name]);
  assert.deepEqual(changed.all.removed, [previous.rows[2].name]);
  assert.deepEqual(changed.all.fail, []);
});

test('missing loss evidence, missing geometry and failure remain distinct in revision counts', () => {
  const earlier = run({goals:['width'], pitches:'1600;1900'});
  const later = run({loss:'100',pitches:'1600'}, [record('large', 20)]);
  const revision = compareRevision(earlier, later);
  assert.deepEqual(revision.pareto.unknown, [later.rows[1].name]);
  assert.equal(revision.pareto.fail.length,0);
  assert.deepEqual(revision.all.fail, [later.rows[0].name]);
  assert.equal(revision.all.removed.length,1);
  assert.equal(compareRevision(null, later), null);
  assert.equal(compareRevision(earlier, run()), null);
  assert.equal(compareRevision(run({width:'5000'}),later),null);
});

test('sweep is opt-in and does not change the main checks or force an objective', () => {
  assert.throws(() => run({sweepAxis:'metal'}), /параметр/);
  const a = run({width:'5000', goals:['gap']});
  assert.equal(a.sweep, undefined);
  assert.equal(run({sweepAxis:'gap'}).sweep, undefined);
  const {sweep, ...b} = run({width:'5000', goals:['gap'], sweepAxis:'loss'});
  assert.deepEqual(b, a);
  assert.equal(sweep.incomplete.length,1);
  assert.equal(sweep.bands.length,0);
});

function publishedNominalRuns() {
  return [45607323529,45631607104,45609880997].map(id => {
    const data = require('../results/run-' + id + '.json');
    return {id:String(id), job:data.job, regions:data.result.regions, source:'GitHub Actions'};
  });
}

test('three published FEMM jobs give distinct thresholds for feasibility and performance', () => {
  const runs = publishedNominalRuns();
  const input = {base:runs[0].job, goals:['width','loss'], sweepAxis:'gap',
    width:'5000', gap:'100', pitches:'1600;1616.2'};
  const {sweep:s,rows} = run(input,runs);
  assert.deepEqual(s.bands.map(b => b.to === null ? null : +b.to.toFixed(5)), [101.4,117.6,228.6,null]);
  assert.deepEqual(s.bands.map(b => b.feasible.length),[3,2,1,0]);
  assert.deepEqual(s.bands.map(b => b.outcomes.pareto.status),['full','empty','empty','none']);
  assert.deepEqual(s.bands.map(b => b.outcomes.reserve.status),['full','feasible','full','none']);
  assert.deepEqual(s.bands.map(b => b.outcomes.extended.status),['full','full','full','none']);
  assert.equal(s.cover.length,3);
  assert.deepEqual(s.bands[1].outcomes.reserve.kept,[rows[0].name]);
  assert.deepEqual(s.bands[1].frontier,[rows[2].name]);
  assert.equal(rows[0].width - rows[2].width,222);
  assert.ok(Math.abs(rows[0].scenarios[0].value - rows[2].scenarios[0].value - 1.4410186) < 1e-8);
  for (const [gap,count] of [['101.4',3],['101.4001',2],['117.6',2],['117.6001',1],['228.6',1],['228.6001',0]]) {
    const study = run({...input,gap},runs).sweep;
    assert.equal(study.bands.find(b => b.initial).feasible.length,count);
  }
  const expanded = run({...input,goals:['width','gap','loss']}, runs).sweep;
  assert.equal(expanded.strategies.pareto.length,3);
  assert.equal(expanded.bands[1].outcomes.pareto.status,'full');
});

test('relaxation revives earlier geometry rejections and looks up missing calculations', () => {
  const opts = {width:'4900', pitches:'1600', sweepAxis:'width', goals:['gap','loss']};
  const r = computed(1600,20000,100);
  const limited = run(opts,[r]);
  assert.equal(limited.rows[0].scenarios.length,0);
  assert.equal(limited.sweep.incomplete[0].scenarios[0].job.geometry.phase_pitch_mm,1727.2);
  assert.equal(limited.sweep.bands.length,0);
  const {sweep:s} = run(opts,[r,computed(1727.2,20000,90)]);
  assert.deepEqual(s.bands.map(b => b.outcomes.extended.status),['none','full','feasible']);
  assert.equal(s.cover.length,2);
  assert.equal(s.bands[0].includeFrom,false);
  assert.equal(s.bands.at(-1).includeFrom,true);
  assert.equal(s.bands.at(-1).to,null);
});

test('loss breakpoints use the worst of all currents, handle ties, zero and disagreement', () => {
  const input = {goals:['width'], currents:'15000;20000', pitches:'1600', sweepAxis:'loss'};
  const records = [computed(1727.2,15000,0),computed(1727.2,20000,0),
    computed(1600,15000,90),computed(1600,20000,80)];
  const {sweep:s} = run(input,records);
  assert.deepEqual(s.bands.map(b => [b.from,b.to]),[[0,90],[90,null]]);
  assert.ok(s.bands.every(b => b.includeFrom && !b.includeTo));
  assert.deepEqual(s.bands.map(b => b.outcomes.pareto.status),['empty','full']);
  assert.equal(run(input,[...records,records[3]]).sweep.bands.length,2);
  const ambiguous = run({...input, loss:'120'},[...records,computed(1600,15000,100,'repeat')]);
  assert.equal(ambiguous.rows[1].verdict,'pass');
  assert.equal(ambiguous.sweep.incomplete.length,1);
  assert.equal(ambiguous.sweep.bands.length,0);
});

test('equal objective values can be represented by one design, not every tied physical layout', () => {
  const {sweep:s} = run({pitches:'1600;1750;1800',sweepAxis:'gap',goals:['metal']});
  assert.equal(s.strategies.pareto.length,4);
  assert.deepEqual(s.cover,['Шаг 1800 мм']);
  assert.deepEqual(s.strategies.extended,s.cover);
  assert.ok(s.bands.filter(b=>b.frontier.length).every(b => b.outcomes.extended.status === 'full'));
});

test('compare every sweep band with a fresh evaluation and exhaustively verify minimum cover', () => {
  const pitches = [1727.2,1520,1595,1680,1800];
  const losses = [[20,33],[19,31],[15,34],[15,34],[22,28]];
  const records = pitches.flatMap((p,i) => [computed(p,1,losses[i][0]),computed(p,2,losses[i][1])]);
  for (const sweepAxis of ['gap','loss','width']) {
    for (const goals of [['width','loss'],['gap','loss'],['loss'],['width','gap'],['metal']]) {
      const input = {pitches:pitches.slice(1).join(';'),currents:'1;2',goals, [sweepAxis]:
        {gap:'100',loss:'32',width:'4900'}[sweepAxis]};
      const {sweep:s} = run({...input,sweepAxis},records);
      assert.equal(s.bands.filter(b=>b.initial).length,1);
      const values = new Map(s.candidates.map(c=>[c.name,JSON.stringify(c.values)]));
      for (const band of s.bands) {
        const sample = band.to === null ? band.from + 1 : (band.from + band.to)/2;
        const direct = run({...input, [sweepAxis]:String(sample)}, records).comparison;
        assert.deepEqual([...band.frontier].sort(), [...direct.pareto].sort());
        assert.equal(band.feasible.length, direct.compared);
      }
      const covers = names => s.bands.every(band => band.frontier.every(name =>
        names.some(n => band.feasible.includes(n) && values.get(n) === values.get(name))));
      assert.ok(covers(s.cover));
      for (let mask=0;mask < 2 ** pitches.length;mask++) {
        const subset = s.candidates.filter((_,i)=>mask & (1<<i)).map(c=>c.name);
        if (subset.length < s.cover.length) assert.equal(covers(subset),false);
      }
    }
  }
});

// Split each phase over both regions, then scramble the order. The phase
// identity comes from the region labels, never from array positions.
function phaseRecord(id, [A,B,C], current = 20000) {
  const r = record(id, 0, current);
  const totals = {A,B,C};
  for (const part of r.regions) {
    part.P_W_per_m = totals[part.phase] * (part.region === 'main' ? 0.75 : 0.25);
  }
  r.regions = [5,3,1,2,4,0].map(i => r.regions[i]);
  return r;
}

test('published FEMM jobs: a 960 W/m cap on every phase is stricter than a 2880 W/m total', () => {
  const runs = publishedNominalRuns();
  const common = {base:runs[0].job, goals:['width','loss'], width:'5000', gap:'100', pitches:'1600;1616.2'};
  const previous = run({...common, loss:'2880'},runs);
  const revised = run({...common, phaseLoss:'960'},runs);
  const expected = [
    [939.2250745, 949.6381965, 958.6144636, 2847.4777346],
    [932.9244702, 948.5208553, 963.7829440, 2845.2282695],
    [934.2955940, 948.9250583, 962.8160637, 2846.0367160]
  ];
  for (const [i,row] of revised.rows.entries()) {
    const s = row.scenarios[0], e = s.evidence[0];
    const [a,b,c,total] = expected[i];
    for (const [actual,target] of [[e.phases.A,a],[e.phases.B,b],[e.phases.C,c],
      [e.loss,total],[e.phaseLoss,c],[s.phaseValue,c]]) assert.ok(Math.abs(actual-target) < 1e-8);
    assert.deepEqual(e.worstPhases,['C']);
    assert.equal(e.id,runs[i].id);
    assert.ok(e.loss / 3 < 960);
  }
  assert.deepEqual(previous.rows.map(r => r.verdict),['pass','pass','pass']);
  assert.deepEqual(revised.rows.map(r => r.verdict),['pass','fail','fail']);
  assert.deepEqual(previous.comparison.pareto,[previous.rows[1].name]);
  assert.deepEqual(revised.comparison.pareto,[revised.rows[0].name]);
  const revision = compareRevision(previous,revised);
  assert.deepEqual(revision.pareto.fail,[previous.rows[1].name]);
  assert.deepEqual(revision.all.pass,[revised.rows[0].name]);
  for (const [phaseLoss,count] of [['958.6144635',0],['958.6144636',1],
    ['962.8160636',1],['962.8160637',2],['963.7829439',2],['963.7829440',3]]) {
    assert.equal(run({...common,phaseLoss},runs).comparison.compared,count,phaseLoss);
  }
  assert.equal(run({...common,goals:['loss','phaseLoss']},runs).comparison.pareto.length,3);
});

test('phase limits accept equality, ties and zero without interpreting missing values as zero', () => {
  const r = phaseRecord('tie',[40,15,40]);
  const scenario = run({phaseLoss:'40,0'},[r]).rows[0].scenarios[0];
  assert.equal(scenario.status,'pass');
  assert.equal(scenario.phaseValue,40);
  assert.deepEqual(scenario.evidence[0].phases,{A:40,B:15,C:40});
  assert.deepEqual(scenario.evidence[0].worstPhases,['A','C']);
  assert.equal(run({phaseLoss:'39.999'},[r]).rows[0].verdict,'fail');
  const zero = run({phaseLoss:'0'},[record('zero',0)]).rows[0];
  assert.equal(zero.verdict,'pass');
  assert.deepEqual(zero.scenarios[0].evidence[0].worstPhases,['A','B','C']);
  assert.equal(run({phaseLoss:'0'}).rows[0].verdict,'unknown');
  assert.equal(run({phaseLoss:''}).rows[0].verdict,'unrated');
  for (const phaseLoss of ['-1','NaN','960 W/m','1;2','Infinity']) assert.throws(() => run({phaseLoss}));
});

test('phase loss needs six unique finite main and shell samples at the requested current', () => {
  for (const edit of [
    r => r.regions.pop(),
    r => r.regions[1] = r.regions[0],
    r => r.regions[1].phase = 'D',
    r => r.regions[1].region = 'contact',
    r => r.job.electrical.phase_current_rms_A++,
    ...[null,undefined,'1',Infinity,NaN,-1].map(x => r => r.regions[1].P_W_per_m = x)
  ]) {
    const r = phaseRecord('bad',[1,2,3]);
    edit(r);
    const result = run({phaseLoss:'10',goals:['phaseLoss']},[r]);
    assert.equal(result.rows[0].verdict,'unknown',String(edit));
    assert.equal(result.comparison.entries[0].rank,'pending');
    assert.equal(result.rows[0].scenarios[0].evidence.length,0);
  }
});

test('sum and phase limits must hold together in a single FEMM result', () => {
  const input = {loss:'100',phaseLoss:'50'};
  const phaseFail = phaseRecord('phase-fail',[70,10,10]);
  const sumFail = phaseRecord('sum-fail',[40,40,40]);
  const pass = phaseRecord('pass',[40,30,30]);
  for (const records of [[sumFail,phaseFail],[phaseFail,sumFail]]) {
    const r = run(input,records).rows[0];
    assert.equal(r.verdict,'fail');
    assert.equal(r.scenarios[0].evidence.length,2);
  }
  for (const failed of [sumFail,phaseFail]) {
    const r = run(input,[pass,failed]).rows[0];
    assert.equal(r.verdict,'unknown');
    assert.equal(r.scenarios[0].status,'conflict');
  }
  assert.equal(run(input,[pass,pass]).rows[0].verdict,'pass');
});

test('consensus on one metric need not resolve the other objective or its sweep', () => {
  const records = [phaseRecord('balanced',[30,30,30]),phaseRecord('shifted',[20,20,50])];
  const options = {phaseLoss:'50',goals:['phaseLoss']};
  const r = run({...options,sweepAxis:'phaseLoss'},records);
  assert.equal(r.rows[0].verdict,'pass');
  assert.equal(r.rows[0].scenarios[0].phaseValue,null);
  assert.equal(r.comparison.entries[0].rank,'pending');
  assert.equal(r.sweep.incomplete.length,1);
  assert.equal(r.sweep.bands.length,0);
  assert.equal(run({goals:['loss']},records).comparison.compared,1);
  const samePeak = [phaseRecord('abc',[20,20,50]),phaseRecord('cab',[50,15,10])];
  assert.equal(run(options,samePeak).comparison.compared,1);
  assert.equal(run({goals:['loss']},samePeak).comparison.compared,0);
  assert.equal(run({goals:['phaseLoss']}).comparison.entries[0].rank,'pending');
});

test('phase objective and sweep use every current, even when total loss peaks elsewhere', () => {
  const records = [phaseRecord('one',[70,5,5],10000),phaseRecord('two',[40,40,40])];
  const opts = {currents:'10000;20000', goals:['phaseLoss']};
  const r = run({...opts,phaseLoss:'50'},records);
  assert.equal(r.rows[0].verdict,'conditional');
  assert.deepEqual(r.rows[0].scenarios.map(s => s.status),['fail','pass']);
  assert.deepEqual(run(opts,records).comparison.entries[0].values,[70,40]);
  assert.equal(run({...opts,sweepAxis:'phaseLoss'},records).sweep.candidates[0].limit,70);
  assert.equal(run({...opts,sweepAxis:'loss'},records).sweep.candidates[0].limit,120);
  const missing = run({...opts,sweepAxis:'phaseLoss'},records.slice(1));
  assert.equal(missing.sweep.incomplete[0].scenarios[0].current,10000);
});

test('varying one loss constraint preserves the other and retrieves only eligible designs', () => {
  const records = publishedNominalRuns();
  const opts = {base:records[0].job, pitches:'1600;1616.2', goals:['width'],
    loss:'2847', phaseLoss:'960'};
  const phase = run({...opts,sweepAxis:'phaseLoss'},records).sweep;
  assert.equal(phase.candidates.length,2);
  assert.deepEqual(phase.bands.map(b => b.feasible.length),[0,1,2]);
  assert.deepEqual(phase.bands.map(b => +b.from.toFixed(7)),[0,962.8160637,963.782944]);
  const sum = run({...opts,sweepAxis:'loss'},records).sweep;
  assert.equal(sum.candidates.length,1);
  assert.deepEqual(sum.bands.map(b => +b.from.toFixed(7)),[0,2847.4777346]);
  const geom = run({...opts,loss:'2880',sweepAxis:'width+gap'},records).sweep;
  assert.equal(geom.joint.designs.length,1);
});

test('joint phase-limit sweeps agree with direct checks at and between published thresholds', () => {
  const joint = require('../joint_selection.js');
  const records = publishedNominalRuns();
  const opts = {base:records[0].job,pitches:'1600;1616.2',goals:['width'],phaseLoss:'960',
    width:'5000',gap:'100',loss:'2880'};
  const samples = {width:[4698.6,4731,4953],gap:[101.4,110,117.6,228.6],loss:[2845.2282695,2847,2847.4777346],
    phaseLoss:[958.6144635,958.6144636,960,962.8160637,963.782944]};
  for (const [sweepAxis,count,possible] of [['loss+phaseLoss',16,6],['width+gap+phaseLoss',64,14]]) {
    const s = run({...opts,sweepAxis},records).sweep.joint;
    assert.equal(s.count,count);
    assert.equal(s.summary.possible,possible);
    assert.equal(s.sets.feasible.length,3);
    const keys = s.axes.map(a => a.key);
    assert.deepEqual([...keys].sort(),sweepAxis.split('+').sort());
    let grid = [[]];
    for (const k of keys) grid = grid.flatMap(point => samples[k].map(v => [...point,v]));
    for (const point of grid) {
      const limits = Object.fromEntries(keys.map((k,i) => [k,String(point[i])]));
      const direct = run({...opts,...limits},records);
      const cell = joint.cell(s,joint.locate(s,point));
      assert.deepEqual(cell.feasible,direct.rows.filter(row => row.verdict === 'pass').map(row => row.name));
      assert.deepEqual(cell.frontier,direct.comparison.pareto);
    }
    const incomplete = run({...opts,sweepAxis},records.slice(1)).sweep;
    assert.equal(incomplete.incomplete.length,1);
    assert.equal(incomplete.joint,undefined);
  }
});

test('equal-size choices on archive jobs: revising only caps needs no missing result', () => {
  const runs = publishedNominalRuns();
  const common = {base:runs[0].job, width:'5000', gap:'100', pitches:'1600;1616.2', loss:'2880'};
  const a = run(common,runs);
  const [big,small,medium] = a.rows.map(r => r.name);
  const sets = {regular:[small,medium], reserve:[small,big]};
  const update = opts => compareSets(a,run({...common,...opts},runs),sets,cfgKey);
  const trial = update({phaseLoss:'960'});
  assert.deepEqual(trial.shared,[small]);
  assert.equal(trial.regular.outcome,'lost');
  assert.equal(trial.reserve.outcome,'retained');
  assert.deepEqual(trial.reserve.pass,[big]);
  assert.deepEqual(trial.regular.jobs,{same:2,available:0,missing:0,conflict:0,invalid:0});
  assert.deepEqual(trial.reserve.jobs, trial.regular.jobs);
  assert.equal(update({phaseLoss:'958'}).regular.outcome,'none');
  assert.deepEqual(update({phaseLoss:'963'}).regular.pass,[medium]);
  assert.deepEqual(update({phaseLoss:'963'}).reserve.pass,[big]);
  assert.equal(update({phaseLoss:'960',pitches:'1616.2'}).regular.outcome,'unknown');
  assert.equal(update({phaseLoss:'960',pitches:'1616.2;1600;1800'}).all.total,3);
  assert.equal(update({phaseLoss:'960',width:'4700'}).regular.jobs.same,1);
  for (const regular of [[],[small],[small,small],[medium,'typo']])
    assert.throws(() => compareSets(a,a,{...sets,regular},cfgKey));
  assert.throws(() => compareSets(run({...common,width:'4900'},runs),a,sets,cfgKey));
});

test('sets separate new jobs, missing data and conflicts from earlier matches', () => {
  const a = run({width:'5300',pitches:'1800',loss:'100'},[record('first',10),computed(1800,20000,60)]);
  const [x,y] = a.rows.map(r => r.name);
  const sets = {regular:[x],reserve:[y]};
  const review = (edits, data) => compareSets(a,run({loss:'100',pitches:'1800',...edits},data),sets,cfgKey);
  const b = review({currents:'20000;21000'},[record('new-id',10),record('new-mode',10,21000)]);
  assert.deepEqual(b.regular.jobs,{same:1,available:1,missing:0,conflict:0,invalid:0});
  assert.equal(b.reserve.jobs.missing,2);
  assert.equal(b.reserve.outcome,'unknown');
  const c = review({},[record('same',10),record('other',20)]);
  assert.equal(c.regular.jobs.conflict,1);
  assert.equal(c.regular.jobs.same,0);
  assert.equal(c.regular.outcome,'unknown');
  const changed = record('fine',10);
  changed.job.solver.mesh_mm = 1;
  assert.equal(review({base:changed.job},[changed]).regular.jobs.available,1);
  assert.equal(review({loss:''},[]),null);
  const d = review({width:'5000',pitches:'1600;1800'},[computed(1600,20000,60)]);
  assert.equal(d.reserve.outcome,'unknown'); // only a new design passes
  assert.equal(d.all.pass.length,0);
});

test('all three published pairs distinguish impossible, lost and wider solutions over the entire range', () => {
  const runs = publishedNominalRuns();
  const opts = {base:runs[0].job, pitches:'1600;1616.2', width:'5000', gap:'100', loss:'2880',
    goals:['width'], phaseLoss:'960', sweepAxis:'phaseLoss'};
  const {sweep, rows} = run(opts,runs);
  const study = sweep.widthPairs;
  const [big,small,medium] = rows.map(r => r.name);
  const points = [0,958.6144636,962.8160637,963.7829440];
  assert.deepEqual(sweep.bands.map(b => +b.from.toFixed(7)),points);
  assert.ok(sweep.bands.every(b => b.includeFrom && !b.includeTo));
  assert.equal(sweep.bands.at(-1).to,null);
  assert.deepEqual(study.reference.map(r => r?.best ?? []),[[],[big],[medium],[small]]);
  assert.deepEqual(study.reference.map(r => r?.widthMm ?? null),[null,4953,4731,4698.6]);
  assert.equal(study.pairs.length,3);
  assert.ok(Math.abs(study.minWorstExtraMm - 32.4) < 1e-8);
  for (const [x,y,expected,extra] of [
    [small,medium,[null,'lost',medium,small],[null,null,0,0]],
    [small,big,[null,big,big,small],[null,0,222,0]],
    [medium,big,[null,big,medium,medium],[null,0,0,32.4]]
  ]) {
    const pair = study.pairs.find(p => {
      const names = p.members.map(i => study.designs[i].name);
      return names.includes(x) && names.includes(y);
    });
    assert.ok(pair);
    assert.equal(pair.optimal,x === medium);
    if (y === medium) {
      assert.equal(pair.worstExtraMm,null);
      assert.equal(pair.lost.from,sweep.bands[1].from);
      assert.equal(pair.lost.to,sweep.bands[1].to);
    } else {
      assert.equal(pair.lost,null);
      assert.ok(Math.abs(pair.worstExtraMm - Math.max(...extra.slice(1))) < 1e-8);
    }
    for (const [k,name] of expected.entries()) {
      const cell = pairCell(study,pair,k);
      const status = !name ? 'none' : name === 'lost' ? 'lost' : 'ok';
      assert.equal(cell.status,status);
      assert.deepEqual(cell.best,status === 'ok' ? [name] : []);
      if (extra[k] === null) {
        assert.equal(cell.extraMm,null);
        assert.equal(cell.widthMm,null);
      } else {
        assert.ok(Math.abs(cell.extraMm - extra[k]) < 1e-8);
        assert.equal(cell.widthMm,rows.find(r => r.name === name).width);
      }
    }
  }
  assert.deepEqual(run({...opts,phaseLoss:''},runs).sweep.widthPairs,study);
});

test('pair study agrees with fresh two-current evaluations at every breakpoint and between them', () => {
  const pitches = [1727.2,1600,1650,1800,1900,1700];
  const peaks = [[10,45],[100,65],[70,55],[40,10],[0,0],[20,70]];
  const records = pitches.flatMap((p,i) => [computed(p,1,peaks[i][0]),computed(p,2,peaks[i][1])]);
  const input = {pitches:pitches.slice(1).join(';'),currents:'1;2',goals:['width']};
  const {bands,widthPairs:study} = run({...input,sweepAxis:'phaseLoss'},records).sweep;
  assert.deepEqual(bands.map(b => b.from),[0,40,45,70,100]);
  assert.equal(study.designs.length,6);
  assert.equal(study.pairs.length,15);
  assert.equal(new Set(study.pairs.map(p => [...p.members].sort().join(','))).size,15);
  const worst = study.pairs.map(() => 0);
  for (const [k,b] of bands.entries()) {
    for (const t of [b.from, b.to === null ? b.from+100 : (b.from+b.to)/2]) {
      const pass = run({...input,phaseLoss:String(t)},records).rows.filter(r => r.verdict === 'pass');
      const width = Math.min(...pass.map(r => r.width));
      assert.equal(study.reference[k].widthMm,width);
      for (const [j,pair] of study.pairs.entries()) {
        const names = pair.members.map(i => study.designs[i].name);
        const kept = pass.filter(r => names.includes(r.name));
        const cell = pairCell(study,pair,k);
        if (!kept.length) {
          assert.equal(cell.status,'lost');
          assert.ok(pair.lost.from <= t && t < pair.lost.to);
          worst[j] = null;
          continue;
        }
        const min = Math.min(...kept.map(r => r.width));
        assert.equal(cell.status,'ok');
        assert.equal(cell.widthMm,min);
        assert.ok(Math.abs(cell.extraMm - (min-width)) < 1e-8);
        if (worst[j] !== null) worst[j] = Math.max(worst[j],min-width);
      }
    }
  }
  const optimum = Math.min(...worst.filter(n => n !== null));
  assert.ok(Math.abs(study.minWorstExtraMm - optimum) < 1e-8);
  study.pairs.forEach((pair,j) => {
    if (worst[j] === null) assert.equal(pair.worstExtraMm,null);
    else assert.ok(Math.abs(pair.worstExtraMm - worst[j]) < 1e-8);
    assert.equal(pair.optimal,worst[j] === optimum);
  });
});

test('pairs preserve ties in width and in optimal subset selection', () => {
  const records = [record('base',0),record('draft',0),computed(1900,20000,0)];
  records[1].job.geometry.conductor_wall_mm = 11;
  const {sweep,rows} = run({goals:['width'],sweepAxis:'phaseLoss',drafts:true,pitches:'1900'},
    records,[records[1].job]);
  const study = sweep.widthPairs;
  const tied = [rows[0].name,rows[2].name].sort();
  assert.deepEqual([...study.reference[0].best].sort(),tied);
  assert.equal(study.pairs.length,3);
  assert.ok(study.pairs.every(p => p.optimal && p.worstExtraMm === 0 && p.lost === null));
  const both = study.pairs.find(p => p.members.every(i => tied.includes(study.designs[i].name)));
  assert.deepEqual([...pairCell(study,both,0).best].sort(),tied);
});

test('pairs require complete evidence and at least two designs passing all fixed constraints', () => {
  const runs = publishedNominalRuns();
  const input = {base:runs[0].job, pitches:'1600;1616.2', goals:['width'], sweepAxis:'phaseLoss'};
  const study = (options,records=runs) => run({...input,...options},records).sweep.widthPairs;
  assert.equal(study({},runs.slice(1)),undefined);
  const other = structuredClone(runs[0]);
  other.regions[0].P_W_per_m += 100;
  assert.equal(study({},[...runs,other]),undefined);
  assert.equal(study({loss:'2846'}),undefined);
  assert.equal(study({sweepAxis:'loss'}),undefined);
  assert.equal(study({sweepAxis:'loss+phaseLoss'}),undefined);
  assert.equal(study({loss:'2847'}).pairs.length,1);
  assert.equal(study({width:'4800'},runs.slice(1)).pairs.length,1);
});
