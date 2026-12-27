const test = require('node:test');
const assert = require('node:assert/strict');
const geometry = require('../geometry_ui.js');
const {readState, evaluate, compareRevision} = require('../design_selection.js');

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
