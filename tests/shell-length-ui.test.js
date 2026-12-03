const test=require('node:test'),assert=require('node:assert/strict'),u=require('../shell_length_ui.js');
const base=require('../studies/shell-connections/run-47163476667.json');
function norm(v){return Math.hypot(...v.map(x=>Math.hypot(x.re,x.im)));}
function diff(a,b){return a.map((x,k)=>({re:x.re-b[k].re,im:x.im-b[k].im}));}
test('length model agrees with actual 100m archive and preserves R/L',()=>{for(const a of base.cases){const p=u.predict(base,100,a.resistance_mohm_per_shell);assert(norm(diff(p.shell_current_rms_A,a.job.electrical.shell_phasors_rms_A))<1e-8);assert(Math.abs(p.end_losses_W-a.end_losses_W)<.1);}const a=u.predict(base,8,1),b=u.predict(base,80,10);assert(norm(diff(a.shell_current_rms_A,b.shell_current_rms_A))<1e-8);assert(Math.abs(a.end_losses_W*10-b.end_losses_W)<1e-6);assert.throws(()=>u.solve(base.model,0,1));assert.throws(()=>u.solve(base.model,100,-1));});
test('8 m is not silently replaced by 100 m',()=>{assert(Math.abs(Math.max(...u.solve(base.model,8,10).map(x=>Math.hypot(x.re,x.im)))-842.707619885)<1e-6);assert(Math.max(...u.solve(base.model,300,10).map(x=>Math.hypot(x.re,x.im)))>17000);});
