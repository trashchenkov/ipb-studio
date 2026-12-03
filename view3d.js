/* Orthographic IPB solid preview. All geometry comes from the FEMM job.
 * Opaque triangles use a per-pixel depth buffer, not painter sorting.
 * Cutaway is a display-only half-shell removal, fixed in model coordinates,
 * including its end rings. Rotating the camera does not change the mesh.
 */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;root.IPBView3D=api;})(globalThis,function(){
'use strict';
const N=128,TAU=2*Math.PI,PHASES=[[228,181,95],[118,192,154],[141,181,216]],SHELL=[151,174,190];
// Remove the negative-X half of each shell in phase-local coordinates.
// The cut plane is parallel to YZ, through the longitudinal phase axis.
// Camera yaw and pitch affect projection and illumination only.
const CUT_ANGLE=Math.PI;
const unit=a=>{const h=Math.hypot(...a);return h?a.map(v=>v/h):[0,0,0];};
function rotate([x,y,z],yaw,pitch){const c=Math.cos(yaw),s=Math.sin(yaw),p=Math.cos(pitch),q=Math.sin(pitch),a=x*c-z*s,b=x*s+z*c;return [a,y*p+b*q,b*p-y*q];}
function triangle(out,a,b,c,normal,color,part,phase){out.push({v:[a,b,c],normal,color,part,phase});}
function quad(out,a,b,c,d,n,col,part,phase){triangle(out,a,b,c,n,col,part,phase);triangle(out,a,c,d,n,col,part,phase);}
function tube(out,cx,cy,ro,ri,half,col,part,phase,cutAngle=null){
 const cut=cutAngle!==null,start=cut?Math.round((cutAngle+Math.PI/2)*N/TAU):0,count=cut?N/2:N;
 const v=(i,r,z)=>[cx+r*Math.cos(i*TAU/N),cy+r*Math.sin(i*TAU/N),z];
 for(let j=0;j<count;j++){const i=start+j,k=i+1,a=(i+.5)*TAU/N,n=[Math.cos(a),Math.sin(a),0];
  quad(out,v(i,ro,-half),v(k,ro,-half),v(k,ro,half),v(i,ro,half),n,col,part,phase);
  quad(out,v(i,ri,-half),v(i,ri,half),v(k,ri,half),v(k,ri,-half),n.map(x=>-x),col,part,phase);
  for(const z of [-half,half])quad(out,v(i,ro,z),v(k,ro,z),v(k,ri,z),v(i,ri,z),[0,0,Math.sign(z)],col,part,phase);
 }
 if(cut){for(const [i,sign] of [[start,-1],[start+count,1]]){const a=i*TAU/N;quad(out,v(i,ro,-half),v(i,ri,-half),v(i,ri,half),v(i,ro,half),[-sign*Math.sin(a),sign*Math.cos(a),0],col,part,phase);}}
}
function extrude(out,p,cx,cy,half,col,phase){
 const v=(i,z)=>[cx+p[i][0]/1000,cy+p[i][1]/1000,z];
 const area=p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[1]-a[1]*b[0];},0),sign=Math.sign(area);
 for(let i=0;i<p.length;i++){const j=(i+1)%p.length,dx=p[j][0]-p[i][0],dy=p[j][1]-p[i][1];quad(out,v(i,-half),v(j,-half),v(j,half),v(i,half),unit([sign*dy,-sign*dx,0]),col,'conductor',phase);}
 // The six-vertex L consists of two adjoining quadrilaterals; no triangle spans the hollow interior.
 for(const z of [-half,half])for(const [a,b,c] of [[0,1,4],[0,4,5],[1,2,3],[1,3,4]])triangle(out,v(a,z),v(b,z),v(c,z),[0,0,Math.sign(z)],col,'conductor',phase);
}
function mesh(g,geometry,{mode='whole',shell=true,conductor=true}={}){
 const out=[],half=g.display_length_m/2,ro=g.shell_outer_diameter_mm/2000,ri=ro-g.shell_wall_mm/1000;
 geometry.centers(g).forEach(([x,y],phase)=>{const cx=x/1000,cy=y/1000,col=PHASES[phase];
  if(shell)tube(out,cx,cy,ro,ri,half,SHELL,'shell',phase,mode==='window'?CUT_ANGLE:null);
  if(conductor){if(geometry.angles(g))for(const p of geometry.profiles(g))extrude(out,p,cx,cy,half,col,phase);else{const r=g.conductor_outer_diameter_mm/2000;tube(out,cx,cy,r,r-g.conductor_wall_mm/1000,half,col,'conductor',phase);}}
 });return out;
}
function project(g,geometry,W,H,yaw,pitch,zoom){
 const b=geometry.bounds(g).map(x=>x/1000),half=g.display_length_m/2,pts=[];
 for(const x of [b[0],b[2]])for(const y of [b[1],b[3]])for(const z of [-half,half])pts.push(rotate([x,y,z],yaw,pitch));
 const x0=Math.min(...pts.map(p=>p[0])),x1=Math.max(...pts.map(p=>p[0])),y0=Math.min(...pts.map(p=>p[1])),y1=Math.max(...pts.map(p=>p[1]));
 const scale=Math.min((W-90)/(x1-x0),(H-135)/(y1-y0))*zoom;
 return p=>{const [x,y,z]=rotate(p,yaw,pitch);return [W/2+(x-(x0+x1)/2)*scale,H/2+15-(y-(y0+y1)/2)*scale,z];};
}
function raster(W,H,triangles){
 const pixels=new Uint8ClampedArray(W*H*4),depth=new Float64Array(W*H);depth.fill(-Infinity);
 for(let y=0;y<H;y++){const f=y/Math.max(1,H-1),r=23-9*f,g=42-16*f,b=61-23*f;for(let x=0;x<W;x++){const i=(y*W+x)*4;pixels[i]=r;pixels[i+1]=g;pixels[i+2]=b;pixels[i+3]=255;}}
 for(const t of triangles){const [a,b,c]=t.v,den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(den)<1e-10)continue;
  const xmin=Math.max(0,Math.floor(Math.min(a[0],b[0],c[0]))),xmax=Math.min(W-1,Math.ceil(Math.max(a[0],b[0],c[0]))),ymin=Math.max(0,Math.floor(Math.min(a[1],b[1],c[1]))),ymax=Math.min(H-1,Math.ceil(Math.max(a[1],b[1],c[1])));
  for(let y=ymin;y<=ymax;y++)for(let x=xmin;x<=xmax;x++){const u=((b[1]-c[1])*(x+.5-c[0])+(c[0]-b[0])*(y+.5-c[1]))/den,v=((c[1]-a[1])*(x+.5-c[0])+(a[0]-c[0])*(y+.5-c[1]))/den,w=1-u-v;if(u< -1e-9||v< -1e-9||w< -1e-9)continue;const z=u*a[2]+v*b[2]+w*c[2],i=y*W+x;if(z<=depth[i])continue;depth[i]=z;pixels.set(t.color,4*i);}
 }return {pixels,depth};
}
function render(ctx,g,geometry,options={}){
 const {yaw=-.62,pitch=.28,zoom=1}=options,W=ctx.canvas.width,H=ctx.canvas.height,pr=project(g,geometry,W,H,yaw,pitch,zoom),light=unit([-.35,.7,.9]);
 const tris=mesh(g,geometry,options).map(t=>{const n=rotate(t.normal,yaw,pitch),shade=.46+.54*Math.max(0,n.reduce((s,x,i)=>s+x*light[i],0));return {v:t.v.map(pr),color:[...t.color.map(x=>Math.round(x*shade)),255]};});
 const out=raster(W,H,tris),image=ctx.createImageData(W,H);image.data.set(out.pixels);ctx.putImageData(image,0,0);return {triangles:tris.length};
}
return {mesh,project,raster,render,rotate};
});
