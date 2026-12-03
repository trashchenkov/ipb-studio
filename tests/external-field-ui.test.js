const test=require('node:test'),assert=require('node:assert/strict');
const ui=require('../external_field_ui.js');
function fixture(schema='ipb-nominal-geometry-study-v1'){
 const probes=Array.from({length:72},(_,i)=>{const r=[3000,4000,5000][Math.floor(i/24)],a=i%24*Math.PI/12;return [r*Math.cos(a),r*Math.sin(a)]});
 const values=probes.map((_,i)=>.01+i*.001),rings=[3,4,5].map((r,i)=>{const v=values.slice(i*24,i*24+24);return {radius_m:r,min_mT:Math.min(...v),max_mT:Math.max(...v),mean_mT:v.reduce((a,b)=>a+b,0)/24,rms_over_angles_mT:Math.sqrt(v.reduce((a,b)=>a+b*b,0)/24)};});
 const cases=Array.from({length:24},(_,i)=>({case:'case'+i,shape:'four_angles',layout:'row',mode:'bonded',mesh_mm:1,external_samples_mT:[...values],external_rings:structuredClone(rings)}));
 const comparisons=Array.from({length:schema==='ipb-nominal-geometry-study-v1'?24:20},(_,i)=>({case:'case'+i,reference:'case0',max_sample_delta_mT:0,max_region_loss_delta_percent:0,external_delta_relative_to_max_reference_percent:0,loss_field_screen_pass:true}));
 return {schema,probes_mm:probes,cases,[schema==='ipb-nominal-geometry-study-v1'?'mesh_comparisons':'comparisons']:comparisons};
}
test('direct measurements are selected in the right ring, in microtesla',()=>{const s=ui.validate(fixture());const a=ui.ringSamples(s.cases[0],4);assert.equal(a.length,24);assert.equal(a[0].angle,0);assert.equal(a[23].angle,345);assert(Math.abs(a[0].uT-34)<1e-10);assert(Math.abs(ui.profile(s.cases[0])[1].uT-57)<1e-10);});
test('reject corrupted field, coordinates and derived extrema',()=>{for(const change of [s=>s.cases[0].external_samples_mT[3]=-1,s=>s.probes_mm[5][0]+=10,s=>s.cases[0].external_rings[0].max_mT+=.001,s=>s.cases.pop(),s=>s.mesh_comparisons[0].reference='missing']){const s=fixture();change(s);assert.throws(()=>ui.validate(s));}});
test('accept sensitivity study schema with twenty comparisons',()=>assert.equal(ui.validate(fixture('ipb-external-field-sensitivity-v1')).comparisons.length,20));
