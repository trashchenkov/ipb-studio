const test=require('node:test'),assert=require('node:assert/strict'),geo=require('../geometry_ui.js'),view=require('../view3d.js');
const angle=require('../femm/four_angles_job.json').geometry,round=require('../femm/example_job.json').geometry;
const triangleArea=([a,b,c])=>Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
function endArea(mesh,part,phase){return mesh.filter(t=>t.part===part&&t.phase===phase&&t.normal[2]===1).reduce((s,t)=>s+triangleArea(t.v),0);}
test('opaque depth test is independent of triangle drawing order',()=>{const tri=z=>[[1,1,z],[12,1,z],[1,12,z]];const near={v:tri(2),color:[10,20,30,255]},far={v:tri(1),color:[200,100,0,255]};const a=view.raster(16,16,[near,far]),b=view.raster(16,16,[far,near]);assert.deepEqual(a.pixels,b.pixels);assert.deepEqual([...a.pixels.slice((16*3+3)*4,(16*3+3)*4+4)],near.color);});
test('L-profile end faces preserve the exact metal area and do not bridge the void',()=>{const m=view.mesh(angle,geo,{shell:false});assert.equal(m.length,3*4*20);for(let k=0;k<3;k++)assert(Math.abs(endArea(m,'conductor',k)*1e6-geo.area(angle))<1e-6);const caps=m.filter(t=>t.part==='conductor'&&t.phase===1&&t.normal[2]===1);for(const t of caps){const p=t.v.reduce((a,v)=>[a[0]+v[0]/3,a[1]+v[1]/3],[0,0]);assert(Math.abs(p[0])>angle.conductor_width_mm/2000-angle.conductor_profile_thickness_mm/1000||Math.abs(p[1])>angle.conductor_height_mm/2000-angle.conductor_profile_thickness_mm/1000);}});
test('tube caps are annuli and the cutaway removes half the shell, not the conductor',()=>{for(const g of [angle,round]){const a=view.mesh(g,geo,{mode:'whole'}),b=view.mesh(g,geo,{mode:'window'});for(let k=0;k<3;k++){const shell=Math.PI*(g.shell_outer_diameter_mm*g.shell_wall_mm-g.shell_wall_mm**2)/1e6;assert(Math.abs(endArea(a,'shell',k)/shell-1)<.001);assert(Math.abs(endArea(b,'shell',k)/endArea(a,'shell',k)-.5)<1e-10);assert.equal(endArea(a,'conductor',k),endArea(b,'conductor',k));}assert.deepEqual(a.filter(t=>t.part==='conductor'),b.filter(t=>t.part==='conductor'));}});
test('triangle and arbitrary centers keep the same cross section per phase',()=>{const g={...angle,phase_centers_mm:geo.layout('triangle',angle.phase_pitch_mm)};const m=view.mesh(g,geo);for(let k=0;k<3;k++)assert(Math.abs(endArea(m,'conductor',k)*1e6-geo.area(g))<1e-6);});

test('longitudinal cut is fixed in phase coordinates and independent of camera rotation',()=>{
 for(const g of [angle,round,{...angle,phase_centers_mm:geo.layout('triangle',angle.phase_pitch_mm)}]){
  const initial=view.mesh(g,geo,{mode:'window',yaw:-.62,pitch:.28});
  for(const [yaw,pitch] of [[0,0],[Math.PI/2,.9],[-Math.PI/2,-1.2],[Math.PI,0],[-.62,.28]]){
   assert.deepEqual(view.mesh(g,geo,{mode:'window',yaw,pitch}),initial,'Camera must not alter any mesh vertex or normal');
  }
  const centers=geo.centers(g);
  for(const t of initial.filter(t=>t.part==='shell')){
   const cx=centers[t.phase][0]/1000;
   for(const p of t.v)assert(p[0]>=cx-1e-12,'Retained shell must stay on the positive-X side of its own axis');
  }
 }
});
