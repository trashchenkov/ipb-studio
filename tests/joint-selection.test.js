const test = require('node:test');
const assert = require('node:assert/strict');
const joint = require('../joint_selection.js');
const {readState,evaluate} = require('../design_selection.js');
const geo = require('../geometry_ui.js');
const axes = [
  {key:'gap',label:'gap',direction:'max'},
  {key:'width',label:'width',direction:'min',positive:true},
  {key:'loss',label:'loss',direction:'min'}
];
const goals = [{label:'min',direction:'min'},{label:'max',direction:'max'}];
const validate = job => geo.errors(job.geometry);
const cfgKey = job => JSON.stringify({...job,geometry:geo.physical(job.geometry)});
function sample(sweepAxis, changes = {}, drop = []) {
  const records = [45607323529,45631607104,45609880997].map(id => {
    const data = require('../results/run-' + id + '.json');
    return {id:String(id),job:data.job,regions:data.result.regions,source:'GitHub Actions'};
  });
  const state = readState({base:records[0].job, goals:['width','loss'], sweepAxis,
    width:'5000', gap:'100', pitches:'1600;1616.2', ...changes}, validate);
  return evaluate(state,{validate,cfgKey,drafts:[],records:records.filter((_,i)=>!drop.includes(i))});
}

test('published FEMM jobs: separate one-limit reserves do not guarantee joint feasibility', () => {
  for (const [mode,possible,size] of [
    ['width+gap',6,3],['gap+loss',6,3],['width+loss',9,1],['width+gap+loss',14,3]
  ]) {
    const {joint:s} = sample(mode).sweep;
    assert.equal(s.count,mode==='width+gap+loss'?64:16);
    assert.equal(s.summary.possible,possible);
    assert.equal(s.sets.feasible.length,size);
    assert.equal(s.sets.optimal.length,size);
    assert.equal(s.summary.feasible.empty,0);
    assert.equal(s.summary.optimal.full,possible);
  }
  const {joint:s} = sample('width+gap+loss').sweep;
  assert.equal(s.summary.pareto.empty,5);
  assert.equal(s.summary.separate.empty,3);
  assert.equal(s.summary.separate.feasible,1);
  assert.equal(s.summary.separate.full,10);
  const cell = joint.cell(s,joint.locate(s,[110,4800,2847]));
  assert.deepEqual(cell.feasible,['Шаг 1616,2 мм']);
  assert.equal(cell.outcomes.separate.status,'empty');
  assert.equal(cell.outcomes.optimal.status,'full');
});

test('each exact limit and adjacent interiors agree with direct all-current checks', () => {
  const s = sample('width+gap+loss').sweep.joint;
  for (const g of [0,101.4,101.4001,117.6,228.6,228.7]) {
    for (const w of [4698.5,4698.6,4731,4953,5100]) {
      for (const p of [0,2845.2282695,2846.036716,2847.4777346]) {
        const direct = sample('',{gap:String(g),width:String(w),loss:String(p)});
        const result = joint.cell(s, joint.locate(s,[g,w,p]));
        assert.deepEqual(result.feasible,direct.rows.filter(r => r.verdict === 'pass').map(r => r.name));
        assert.deepEqual(result.frontier,direct.comparison.pareto);
      }
    }
  }
});

test('relax only varying limits and never assume a loss for an incomplete job', () => {
  const opts = {width:'4800',gap:'110'};
  const r = sample('width+gap',opts,[0]);
  assert.equal(r.sweep.incomplete.length,1);
  assert.equal(r.sweep.joint,undefined);
  assert.equal(r.rows[0].verdict,'fail');
  const fixed = sample('gap+loss',opts,[0]).sweep;
  assert.equal(fixed.excluded.length,1);
  assert.equal(fixed.joint.designs.length,2);
  const empty = sample('width+gap',{width:'1000'}).sweep.joint;
  assert.equal(empty.summary.pareto.absent,6);
  assert.equal(empty.summary.pareto.empty,0);
  assert.equal(empty.summary.optimal.full,6);
  assert.throws(() => sample('width+width'),/параметр/);
});

test('identical values at incomparable limit vectors require two different representatives', () => {
  const s=joint.build(axes.slice(0,2),goals.slice(0,1),[
    {name:'a',limits:[1,1],values:[5]}, {name:'b',limits:[2,2],values:[5]},
    {name:'c',limits:[2,2],values:[5]}, {name:'d',limits:[1,2],values:[6]}
  ]);
  assert.deepEqual(s.sets.optimal,['a','b']);
  assert.deepEqual(s.sets.feasible,['a','b']);
  assert.equal(joint.cell(s,joint.locate(s,[2,2])).outcomes.optimal.status,'full');
  assert.throws(()=>joint.locate(s,[1,0]));
  assert.throws(()=>joint.cell(s,[0,-1]));
  assert.throws(()=>joint.build(axes,goals,[{name:'a',limits:[1,2,3],values:[1,null]}]));
});

// Independent oracle. For every cell enumerate every subset using raw limits,
// without using the module's ranks, dominance function or cover construction.
function verifyMinimum(s) {
  const n=s.designs.length;
  const obligations = [];
  for (const coord of joint.coordinates(s)) {
    const requirements = coord.map((v,k) => {
      const {from,to} = s.axes[k].bins[v];
      return to === null ? from+1 : (from+to)/2;
    });
    const valid=s.designs.filter(d => d.limits.every((v,k) =>
      s.axes[k].direction==='min' ? v <= requirements[k] : v >= requirements[k]));
    const frontier=valid.filter(d => !valid.some(a => {
      const differences=a.values.map((v,i)=>(v-d.values[i])*(s.objectives[i].direction==='min'?1:-1));
      return Math.max(...differences)<=0 && Math.min(...differences)<0;
    }));
    const answer=joint.cell(s,coord);
    assert.deepEqual(answer.frontier,frontier.map(d=>d.name));
    assert.deepEqual(answer.feasible,valid.map(d=>d.name));
    if (valid.length) obligations.push({valid,frontier});
  }
  assert.equal(obligations.length,s.summary.possible);
  for (const kind of ['feasible','optimal']) {
    const covers = subset => obligations.every(({valid,frontier}) => {
      const options=valid.filter(d=>subset.includes(d.name));
      return kind==='feasible' ? options.length>0 : frontier.every(f =>
        options.some(d=>d.values.every((v,i)=>v===f.values[i])));
    });
    assert.ok(covers(s.sets[kind]));
    let minimum=Infinity;
    for (let mask=0;mask<2**n;mask++) {
      const subset=s.designs.filter((_,i)=>mask & (1<<i)).map(d=>d.name);
      if (covers(subset)) minimum=Math.min(minimum,subset.length);
    }
    assert.equal(s.sets[kind].length,minimum);
  }
}

test('all subsets on 40 small grids with repeated thresholds, zero loss and mixed directions', () => {
  let seed=413;
  const next=()=> (seed=seed*16807%2147483647)%4;
  for (let i=0;i<40;i++) {
    const dim=i%2+2;
    const designs=Array.from({length:5},(_,k)=>({
      name:'v'+k,limits:[next()+1,next()+1,next()].slice(0,dim),values:[next(),next()]
    }));
    verifyMinimum(joint.build(axes.slice(0,dim),goals,designs));
  }
});

test('ten catalog entries, always within the same nominal current and voltage', () => {
  const expected=[[[180,300],[128,180,300]],[[300,375,560],[300,375,560]],[[375],[375]]];
  for (const [i,g] of joint.groups.entries()) {
    const s=joint.catalogStudy(g);
    const suffix=items=>items.map(n=>Number(n.split('-').at(-1)));
    assert.deepEqual([suffix(s.sets.feasible),suffix(s.sets.optimal)],expected[i]);
    for (const objective of ['mass','loss','both']) verifyMinimum(joint.catalogStudy(g,objective));
  }
  const s=joint.catalogStudy(joint.groups[0]);
  assert.equal(s.sets.pareto.length,2);
  assert.equal(s.sets.feasible.length,2);
  const result=joint.cell(s,joint.locate(s,[150,1600]));
  assert.deepEqual(result.feasible,['ТЭНЕ-10-4000-180']);
  assert.equal(result.outcomes.pareto.status,'empty');
  assert.equal(s.summary.pareto.empty,1);
  assert.equal(s.summary.feasible.empty,0);
  assert.equal(s.summary.feasible.feasible,1);
});

test('CSV export covers precisely the selected layer and separates impossible cells', () => {
  const s=sample('width+gap+loss').sweep.joint;
  const csv=joint.matrixCSV(s,2);
  assert.equal(csv.trim().split('\r\n').length,17);
  assert.ok(csv.includes('Нет решения в полном списке'));
  assert.ok(csv.includes('Решение потеряно'));
  assert.equal([...joint.coordinates(s)].length,64);
});

