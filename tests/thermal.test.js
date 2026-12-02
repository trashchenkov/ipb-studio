const test=require('node:test');
const assert=require('node:assert/strict');
const {solve,heatFlows}=require('../thermal.js');
const example={P_conductor_W_per_m:500,P_shell_W_per_m:470,
conductor_d_mm:951.5,shell_d_mm:1498.6,shell_wall_mm:6.86,
ambient_C:25,h_gap_W_m2K:5,h_out_W_m2K:10,
eps_conductor:.3,eps_shell:.5};
// Exact SI geometry converted from Agrawal's dimensions. The independent
// numerical references below use the original in²/ft convection expression,
// and Stefan–Boltzmann radiation with 273.15 K (not the book's rounded form).
const agrawal={conductor_d_mm:951.484,shell_d_mm:1498.6,shell_wall_mm:6.858,
 ambient_C:48,eps_conductor:.85,eps_shell_inner:1,eps_shell:.65,
 convection_model:'agrawal_natural',pressure_factor:1};
const outdoor={...agrawal,P_conductor_W_per_m:489.56692913385825,
 P_shell_W_per_m:448.3923884514435,solar_irradiance_W_m2:1100,
 solar_absorptivity:.65,solar_area_model:'agrawal_half_circumference'};
function approx(a,b,tol=1e-6){assert.ok(Math.abs(a-b)<tol, String(a)+' vs '+String(b));}
test('thermal balances both nodes independently',()=>{
 const r=solve(example);
 approx(r.gap_transfer_W_per_m,example.P_conductor_W_per_m);
 approx(r.outer_transfer_W_per_m,example.P_conductor_W_per_m+example.P_shell_W_per_m);
 approx(r.conductor_energy_residual_W_per_m,0);
 approx(r.shell_energy_residual_W_per_m,0);
 assert.ok(r.T_conductor_C>r.T_shell_C&&r.T_shell_C>example.ambient_C);
});
test('zero losses produce ambient temperatures',()=>{
 const r=solve({...example,P_conductor_W_per_m:0,P_shell_W_per_m:0});
 approx(r.T_conductor_C,25);approx(r.T_shell_C,25);
});
test('higher external convection lowers both temperatures',()=>{
 const lo=solve({...example,h_out_W_m2K:5});
 const hi=solve({...example,h_out_W_m2K:30});
 assert.ok(hi.T_shell_C<lo.T_shell_C);
 assert.ok(hi.T_conductor_C<lo.T_conductor_C);
});
test('higher gap convection lowers conductor but not shell at fixed total loss',()=>{
 const lo=solve({...example,h_gap_W_m2K:2});
 const hi=solve({...example,h_gap_W_m2K:20});
 assert.ok(hi.T_conductor_C<lo.T_conductor_C);
 approx(lo.T_shell_C,hi.T_shell_C);
});
test('higher emissivity on external shell improves cooling',()=>{
 const lo=solve({...example,eps_shell:.15});
 const hi=solve({...example,eps_shell:.8});
 assert.ok(hi.T_shell_C<lo.T_shell_C);
});
test('reject invalid geometry or negative losses',()=>{
 assert.throws(()=>solve({...example,shell_d_mm:950}));
 assert.throws(()=>solve({...example,P_shell_W_per_m:-10}));
 assert.throws(()=>solve({...example,h_out_W_m2K:0}));
});

test('distinct inner and outer shell emissivity affect different heat paths',()=>{
 const base=solve({...example,eps_shell:.65,eps_shell_inner:.2});
 const inner=solve({...example,eps_shell:.65,eps_shell_inner:.9});
 assert.ok(inner.T_conductor_C<base.T_conductor_C);
 approx(inner.T_shell_C,base.T_shell_C);
 const outer=solve({...example,eps_shell:.95,eps_shell_inner:.2});
 assert.ok(outer.T_shell_C<base.T_shell_C);
 assert.ok(outer.T_conductor_C<base.T_conductor_C);
});
test('legacy shell emissivity applies to both faces if inner is omitted',()=>{
 const legacy=solve(example);
 const explicit=solve({...example,eps_shell_inner:example.eps_shell});
 approx(legacy.T_conductor_C,explicit.T_conductor_C);
 approx(legacy.T_shell_C,explicit.T_shell_C);
});
test('reject invalid inner shell emissivity',()=>{
 for(const value of [0,-.2,1.1,NaN,Infinity,'0.7']){
   assert.throws(()=>solve({...example,eps_shell_inner:value}));
 }
});

test('legacy constant-h calculation retains its exact recorded result',()=>{
 const r=solve(example);
 assert.equal(r.T_conductor_C,64.5336203005138);
 assert.equal(r.T_shell_C,40.55064600990663);
 assert.equal(r.gap_transfer_W_per_m,500.00000000000017);
 assert.equal(r.outer_transfer_W_per_m,970.0000000000002);
 assert.equal(r.conductor_energy_residual_W_per_m,-1.7053025658242404e-13);
 assert.equal(r.shell_energy_residual_W_per_m,0);
 assert.equal(r.model,'2-node steady coaxial convection+radiation; constant losses; independent phases');
 const explicit=solve({...example,convection_model:'constant_h',pressure_factor:1,
  solar_irradiance_W_m2:0,solar_absorptivity:.65,solar_area_model:'projected'});
 assert.deepEqual(r,explicit);
 assert.equal(r.h_gap_effective_W_m2K,5);
 assert.equal(r.h_out_effective_W_m2K,10);
 assert.equal(r.solar_gain_W_per_m,0);
 assert.equal(r.convection_model,'constant_h');
 assert.equal(r.solar_area_model,'projected');
 assert.equal(r.radiation_model,'gray_coaxial');
});

test('Agrawal heat flows agree with independent inch-foot and SI radiation references',()=>{
 // heatFlows needs no electrical losses or constant h values.
 const r=heatFlows(agrawal,105,95);
 approx(r.gap_convection_W_per_m,73.26805566140737,1e-10);
 approx(r.outer_convection_W_per_m,712.8533059607972,1e-9);
 approx(r.h_gap_effective_W_m2K,2.4511128362106165,1e-12);
 approx(r.h_out_effective_W_m2K,3.2215635967487426,1e-12);
 approx(r.gap_radiation_W_per_m,299.4817224340124,1e-9);
 approx(r.outer_radiation_W_per_m,1341.7383683325656,1e-9);
 approx(r.gap_transfer_W_per_m,r.gap_convection_W_per_m+r.gap_radiation_W_per_m,1e-10);
 approx(r.outer_transfer_W_per_m,r.outer_convection_W_per_m+r.outer_radiation_W_per_m,1e-10);
 assert.equal(r.convection_model,'agrawal_natural');
 assert.equal(r.radiation_model,'gray_coaxial');
 assert.equal(r.emissivity_shell_inner_used,1);
 assert.equal(r.emissivity_shell_outer_used,.65);
});

test('natural convection retains the gray coaxial inner-face radiation factor',()=>{
 const gray=heatFlows({...agrawal,eps_shell_inner:.65},105,95);
 const lower=heatFlows({...agrawal,eps_shell_inner:.3},105,95);
 approx(gray.gap_radiation_W_per_m,231.56756653280732,1e-9);
 approx(lower.gap_radiation_W_per_m,131.87912752117822,1e-9);
 assert.equal(gray.gap_convection_W_per_m,lower.gap_convection_W_per_m);
 assert.equal(gray.outer_transfer_W_per_m,lower.outer_transfer_W_per_m);
});

test('projected and book solar areas differ by pi over two and heat only the shell',()=>{
 const projected=heatFlows({...agrawal,solar_irradiance_W_m2:1100,solar_absorptivity:.65},105,95);
 const half=heatFlows({...agrawal,solar_irradiance_W_m2:1100,solar_absorptivity:.65,
  solar_area_model:'agrawal_half_circumference'},105,95);
 approx(projected.solar_exposed_area_m2_per_m,1.4986,1e-12);
 approx(half.solar_exposed_area_m2_per_m,4.707990750669664/2,1e-12);
 approx(projected.solar_gain_W_per_m,1071.499,1e-9);
 approx(half.solar_gain_W_per_m,1683.106693364405,1e-9);
 approx(half.solar_gain_W_per_m/projected.solar_gain_W_per_m,Math.PI/2,1e-12);
 const noSun=heatFlows(agrawal,105,95);
 for(const field of ['gap_transfer_W_per_m','outer_transfer_W_per_m',
  'gap_convection_W_per_m','gap_radiation_W_per_m',
  'outer_convection_W_per_m','outer_radiation_W_per_m']){
  assert.equal(projected[field],noSun[field]);
  assert.equal(half[field],noSun[field]);
 }
 const halfSun=heatFlows({...agrawal,solar_irradiance_W_m2:550,solar_absorptivity:.65},105,95);
 const halfAbsorption=heatFlows({...agrawal,solar_irradiance_W_m2:1100,solar_absorptivity:.325},105,95);
 approx(halfSun.solar_gain_W_per_m,projected.solar_gain_W_per_m/2,1e-9);
 approx(halfAbsorption.solar_gain_W_per_m,projected.solar_gain_W_per_m/2,1e-9);
});

test('natural convection is signed, vanishes at zero delta T and scales with sqrt pressure',()=>{
 const forward=heatFlows(agrawal,105,95);
 const reverse=heatFlows(agrawal,95,105);
 approx(reverse.gap_convection_W_per_m,-forward.gap_convection_W_per_m,1e-10);
 approx(reverse.gap_radiation_W_per_m,-forward.gap_radiation_W_per_m,1e-10);
 const coldShell=heatFlows(agrawal,11,1);
 approx(coldShell.outer_convection_W_per_m,-forward.outer_convection_W_per_m,1e-9);
 assert.ok(coldShell.outer_radiation_W_per_m<0);
 const zero=heatFlows(agrawal,48,48);
 for(const field of ['gap_transfer_W_per_m','outer_transfer_W_per_m',
  'gap_convection_W_per_m','gap_radiation_W_per_m','outer_convection_W_per_m',
  'outer_radiation_W_per_m','h_gap_effective_W_m2K','h_out_effective_W_m2K']){
  assert.equal(zero[field],0);
 }
 const lowPressure=heatFlows({...agrawal,pressure_factor:.25},105,95);
 approx(lowPressure.gap_convection_W_per_m,forward.gap_convection_W_per_m/2,1e-10);
 approx(lowPressure.outer_convection_W_per_m,forward.outer_convection_W_per_m/2,1e-9);
 assert.equal(lowPressure.gap_radiation_W_per_m,forward.gap_radiation_W_per_m);
 assert.equal(lowPressure.outer_radiation_W_per_m,forward.outer_radiation_W_per_m);
});

test('natural convection with solar heating matches an independent stationary solution',()=>{
 // Independent Python bisection of the two fixed-loss balances, 200 iterations.
 const r=solve(outdoor);
 approx(r.T_conductor_C,117.30766689327314,1e-10);
 approx(r.T_shell_C,105.1981476879071,1e-10);
 approx(r.gap_convection_W_per_m,93.07290986714207,1e-9);
 approx(r.gap_radiation_W_per_m,396.4940192667153,1e-9);
 approx(r.outer_convection_W_per_m,911.1823561168884,1e-9);
 approx(r.outer_radiation_W_per_m,1709.8836548328168,1e-9);
 approx(r.solar_gain_W_per_m,1683.106693364405,1e-9);
 approx(r.gap_transfer_W_per_m,outdoor.P_conductor_W_per_m,1e-9);
 approx(r.outer_transfer_W_per_m,outdoor.P_conductor_W_per_m+outdoor.P_shell_W_per_m+r.solar_gain_W_per_m,1e-9);
 approx(r.conductor_energy_residual_W_per_m,0,1e-9);
 approx(r.shell_energy_residual_W_per_m,0,1e-9);
 const diagnostic=heatFlows(outdoor,r.T_conductor_C,r.T_shell_C);
 for(const [field,value] of Object.entries(diagnostic))assert.equal(r[field],value);
});

test('solar-only load warms both nodes equally and zero sun returns ambient',()=>{
 for(const convection_model of ['constant_h','agrawal_natural']){
  const input={...outdoor,convection_model,h_gap_W_m2K:5,h_out_W_m2K:10,
   P_conductor_W_per_m:0,P_shell_W_per_m:0};
  const sun=solve(input);
  assert.ok(sun.T_shell_C>input.ambient_C);
  approx(sun.T_conductor_C,sun.T_shell_C,1e-10);
  approx(sun.gap_transfer_W_per_m,0,1e-9);
  approx(sun.outer_transfer_W_per_m,sun.solar_gain_W_per_m,1e-9);
  approx(sun.shell_energy_residual_W_per_m,0,1e-9);
  const dark=solve({...input,solar_irradiance_W_m2:0});
  const noAbsorption=solve({...input,solar_absorptivity:0});
  for(const r of [dark,noAbsorption]){
   approx(r.T_conductor_C,input.ambient_C,1e-10);
   approx(r.T_shell_C,input.ambient_C,1e-10);
   assert.equal(r.solar_gain_W_per_m,0);
  }
 }
});

test('natural convection is independent of supplied constant h and defaults to zero solar input',()=>{
 const noSun={...outdoor,solar_irradiance_W_m2:undefined};
 const r=solve(noSun);
 assert.deepEqual(r,solve({...noSun,solar_irradiance_W_m2:0}));
 assert.deepEqual(r,solve({...noSun,h_gap_W_m2K:50,h_out_W_m2K:100}));
 assert.deepEqual(r,solve({...noSun,pressure_factor:undefined}));
 const sunny=solve(outdoor);
 assert.ok(sunny.T_shell_C>r.T_shell_C);
 assert.ok(sunny.T_conductor_C>r.T_conductor_C);
 approx(r.gap_transfer_W_per_m,noSun.P_conductor_W_per_m,1e-9);
 approx(r.outer_transfer_W_per_m,noSun.P_conductor_W_per_m+noSun.P_shell_W_per_m,1e-9);
});

test('new model settings reject unsupported enums and nonnumeric or out-of-range values',()=>{
 const invalid={
  convection_model:['natural','',null,0,false,{}],
  solar_area_model:['half_circumference','',null,1,true,{}],
  pressure_factor:[0,-1,NaN,Infinity,null,'1',true],
  solar_irradiance_W_m2:[-1,NaN,Infinity,null,'1100',false],
  solar_absorptivity:[-.1,1.1,NaN,Infinity,null,'.65',true]
 };
 for(const [field,values] of Object.entries(invalid)){
  for(const value of values){
   const input={...outdoor,[field]:value};
   assert.throws(()=>solve(input),field+'='+String(value));
   assert.throws(()=>heatFlows(input,105,95),field+'='+String(value));
  }
 }
 assert.throws(()=>heatFlows({...outdoor,solar_irradiance_W_m2:Number.MAX_VALUE,solar_absorptivity:1},105,95));
});

test('h values are required for constant mode and validated when supplied for natural mode',()=>{
 for(const field of ['h_gap_W_m2K','h_out_W_m2K']){
  for(const value of [undefined,0,-1,null,NaN,Infinity,'5',true]){
   assert.throws(()=>solve({...example,[field]:value}));
   if(value!==undefined)assert.throws(()=>solve({...outdoor,[field]:value}));
  }
 }
});

test('heat-flow temperatures and solve electrical losses must be finite and physical',()=>{
 for(const value of [undefined,null,NaN,Infinity,'105',true,-273.15,-300]){
  assert.throws(()=>heatFlows(agrawal,value,95));
  assert.throws(()=>heatFlows(agrawal,105,value));
 }
 for(const field of ['P_conductor_W_per_m','P_shell_W_per_m']){
  for(const value of [undefined,null,NaN,Infinity,'500',true,-1]){
   assert.throws(()=>solve({...outdoor,[field]:value}));
  }
 }
 assert.throws(()=>heatFlows(agrawal,Number.MAX_VALUE,95));
 for(const value of [null,undefined,[],42]){
  assert.throws(()=>solve(value));
  assert.throws(()=>heatFlows(value,105,95));
 }
});
