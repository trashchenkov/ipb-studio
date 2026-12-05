const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const geo=require('../geometry_ui.js');
const thermal=require('../thermal.js');
const circuit=require('../circuit.js');
const et=require('../electrothermal.js');
const base=require('../femm/example_job.json');
const clone=x=>JSON.parse(JSON.stringify(x));
const phases=['A','B','C'];
const near=(a,b,tol)=>assert.ok(Math.abs(a-b)<=tol, a+' vs '+b);

test('parameter sweep: 432 fixed-loss thermal balances',()=>{
  for(const size of [.5,1,1.5])for(const power of [0,.25,1,2])
  for(const ambient of [-20,25,48])for(const model of ['constant_h','agrawal_natural'])
  for(const h of [3,10,25])for(const sun of [0,1100]){
    const x={conductor_d_mm:951.5*size,shell_d_mm:1498.6*size,shell_wall_mm:6.86*size,
      P_conductor_W_per_m:500*power,P_shell_W_per_m:470*power,ambient_C:ambient,
      convection_model:model,h_gap_W_m2K:h,h_out_W_m2K:h,eps_conductor:.3,
      eps_shell:.65,eps_shell_inner:.3,solar_irradiance_W_m2:sun};
    const a=thermal.solve(x);
    near(a.gap_transfer_W_per_m,x.P_conductor_W_per_m,1e-6);
    near(a.outer_transfer_W_per_m,x.P_conductor_W_per_m+x.P_shell_W_per_m+a.solar_gain_W_per_m,1e-6);
    assert.ok(a.T_conductor_C>=a.T_shell_C-1e-8&&a.T_shell_C>=ambient-1e-8);
    if(a.T_conductor_C>200)assert.equal(a.validity,'HIGH_TEMPERATURE_EXTRAPOLATION');
  }
});
test('parameter sweep: 1080 three-phase circuit cases satisfy KCL and KVL',()=>{
  const {add,sub,mul,mag}=circuit.complex;
  for(const V of [4,6,20])for(const L of [2,8,100,300])
  for(const position of [0,.1,.5,.9,1])for(const [rg,xg,rt,xt] of [[.02,.15,.03,.2],[.1,0,0,.1],[0,.05,.05,0]])
  for(const tap of [0,.02,.5])for(const where of ['main','tap']){
    const x={voltageLL_kV:V,length_m:L,position,rg,xg,rt,xt,r_per_km:.05,x_per_km:.12,tap_r:tap,tap_x:tap};
    const a=circuit.network(x,where),E={re:V*1000/Math.sqrt(3),im:0};
    near(a.balance_A,0,1e-6);
    for(const p of [a.generator,a.grid])near(mag(sub(add(mul(p.impedance,p.phasor),a.node_voltage_V),E)),0,E.re*1e-10);
    assert.ok(a.branch.rms_A<=a.generator.rms_A+a.grid.rms_A+1e-7);
  }
});
test('parameter sweep: 48 geometry cases, including rejected shell overlaps',()=>{
  for(const shape of ['circular','four_angles'])for(const layout of ['row','triangle','vertical','custom'])
  for(const scale of [.5,1,1.5])for(const overlap of [false,true]){
    const g={...base.geometry,conductor_shape:shape,conductor_width_mm:850,conductor_height_mm:850,
      conductor_profile_thickness_mm:10,conductor_gap_x_mm:50,conductor_gap_y_mm:50};
    for(const k of Object.keys(g))if(k.endsWith('_mm'))g[k]*=scale;
    const p=g.phase_pitch_mm;
    if(layout!=='row')g.phase_centers_mm=layout==='custom'?[[0,0],[p,100*scale],[2*p,-100*scale]]:geo.layout(layout,p);
    if(overlap)g.phase_centers_mm=[[0,0],[0,0],[p,p]];
    assert.equal(geo.errors(g).length>0,overlap);
    assert.ok(geo.area(g)>0);
  }
});
test('parameter sweep: 48 coupled iterations with SYNTHETIC temperature-dependent losses (not FEMM)',async()=>{
  for(const I of [5000,10000,20000])for(const f of [50,60])for(const mode of ['bonded','isolated'])
  for(const scale of [.75,1.25])for(const rho of [1.72e-8,2.826e-8]){
    const x=clone(base);
    Object.assign(x.electrical,{phase_current_rms_A:I,frequency_hz:f,mode});
    for(const k of Object.keys(x.geometry))if(k.endsWith('_mm'))x.geometry[k]*=scale;
    x.materials.rho20_ohm_m=rho;
    x.thermal={mode:'steady_coupled',ambient_C:25,h_gap_W_m2K:7,h_out_W_m2K:10};
    const r=await et.solve(x,job=>{
      const t=et.temperaturesFromJob(job);
      const regions=phases.flatMap((ph,i)=>['main','shell'].map(region=>{
        const temp=t[ph][region==='main'?'conductor_C':'shell_C'];
        return {phase:ph,region,P_W_per_m:(region==='main'?400:mode==='bonded'?350:120)*(I/20000)**2*
          (f/50)**.25*(rho/2.826e-8)/scale**2*(1+.004*(temp-20))*(1+i*.1)};
      }));
      return {schema:'ipb-femm-result-v2',job:clone(job),result:{mode,regions},field:{}};
    });
    const meta=et.validateResult(r);
    assert.ok(meta.max_temperature_residual_C<=.1&&meta.max_loss_relative_change<=.001);
  }
});
test('browser and coupled job validators reject incomplete field domains; Lua keeps exterior label outside shell',()=>{
  const html=fs.readFileSync(require('node:path').join(__dirname,'..','index.html'),'utf8');
  const take=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
  const context=vm.createContext({IPBGeometry:geo,window:{IPBElectrothermal:et}});
  vm.runInContext(take('function geometryValidation(','function makeRecord(')+take('function luaFromJob(','// Save fully specified results'),context);
  const j=clone(base);
  Object.assign(j.geometry,{conductor_outer_diameter_mm:180,conductor_wall_mm:5,shell_outer_diameter_mm:300,shell_wall_mm:4,phase_pitch_mm:5000});
  for(const radius of [5301,Math.hypot(5400,1750)+.01]){
    j.solver.outer_radius_mm=radius;
    assert.ok(context.validate(j).length>0);
    assert.throws(()=>et.validateJob({...j,thermal:{mode:'steady_coupled'}}),/Outer boundary/);
  }
  j.solver.outer_radius_mm=6500;
  assert.equal(context.validate(j).length,0);
  et.validateJob({...j,thermal:{mode:'steady_coupled'}});
  const big=clone(base);
  Object.assign(big.geometry,{conductor_outer_diameter_mm:6500,shell_outer_diameter_mm:8000,phase_pitch_mm:9000});
  big.solver.outer_radius_mm=18000;
  assert.equal(context.validate(big).length,0);
  assert.equal(geo.exteriorAirLabelY(big.geometry,18000),17500);
  assert.match(context.luaFromJob(big),/label\(0,17500,"Air","<None>",0,250\)/);
  assert.equal(geo.exteriorAirLabelY(base.geometry,12000),3500);
});
