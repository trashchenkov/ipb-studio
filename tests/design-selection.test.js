const test = require('node:test');
const assert = require('node:assert/strict');
const geometry = require('../geometry_ui.js');
const {readState, evaluate} = require('../design_selection.js');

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
