"""Verified cavity benchmark and controlled low-Rayleigh IPB air-gap pilots.

No electromagnetic or thermal archive is altered. The pilots use the exact
nominal contours (polygonal circles) but artificial dimensionless Ra=10^4;
they are NOT a prediction of heat transfer at full-scale operating conditions.
"""
import argparse
import json
import math
from pathlib import Path
import numpy as np
import geometry_study as gs
from geometry import four_angles
import gap_flow as gf

SOURCE_RUN=47354845145
SOURCE_SHA="e9b3a3d0539b9bad216cee276b1a0b8e080d144d"
ARCHIVE=Path(__file__).resolve().parents[1]/"studies"/"coupled-thermal-field"/f"run-{SOURCE_RUN}.json"
BENCH={1000:(16,1.118),10000:(16,2.243),100000:(24,4.519),1000000:(40,8.800)}
PILOT_RA=10000
PR=.71
CASES=[f"cavity-{r}" for r in BENCH]+[f"{shape}-{size}" for shape in ("circular","four_angles") for size in ("coarse","fine")]

def source(shape):
    a=gs.read(ARCHIVE);assert a["provenance"]["workflow_run_id"]==SOURCE_RUN and a["provenance"]["source_commit_sha"]==SOURCE_SHA
    r=next(x for x in a["cases"] if x["case"]==shape+"-bonded-surface")
    assert r["converged"] and r["history"][-1]["temperature_residual_K"]<=.05
    g=r["final_job"]["geometry"]
    rc=g["conductor_outer_diameter_mm"]*.0005
    rs=(g["shell_outer_diameter_mm"]/2-g["shell_wall_mm"])*.001
    L=rs-rc
    T=r["history"][-1]["computed_temperatures_C"]["B"]
    dt=T["conductor_C"]-T["shell_C"]
    # Approximate constant air properties around 325 K, atmospheric pressure.
    # A scale estimate, not a validated property correlation.
    props={"g_m_s2":9.81,"beta_per_K":1/325,"nu_m2_s":1.8e-5,"thermal_diffusivity_m2_s":2.55e-5}
    Ra=props["g_m_s2"]*props["beta_per_K"]*dt*L**3/(props["nu_m2_s"]*props["thermal_diffusivity_m2_s"])
    return g,rc/L,rs/L,{"reference_gap_m":L,"reference_temperature_difference_K":dt,
        "approximate_air_properties":props,"estimated_Ra":Ra,"reference_phase":"B","source_case":r["case"]}

def make_gap(shape,size,g,ri,ro):
    import triangle
    # PSLG with explicit hole markers and boundary identities. Every
    # polygon boundary is a conforming wall; no immersed/stair-step cells.
    fine=size=="fine";n=216 if fine else 144;area=.016 if fine else .035
    outer=np.array([(ro*math.cos(2*math.pi*j/n),ro*math.sin(2*math.pi*j/n)) for j in range(n)])
    L=(g["shell_outer_diameter_mm"]/2-g["shell_wall_mm"]-g["conductor_outer_diameter_mm"]/2)*.001
    if shape=="circular":
        profiles=[np.array([(ri*math.cos(2*math.pi*j/n),ri*math.sin(2*math.pi*j/n)) for j in range(n)])]
        holes=[[0.,0.]]
    else:
        p,_=four_angles(g,g["shell_outer_diameter_mm"]/2-g["shell_wall_mm"])
        profiles=[np.array(poly)*.001/L for poly,seed in p]
        holes=[(np.array(seed)*.001/L).tolist() for poly,seed in p]
    vertices=[];segments=[];markers=[]
    def add(p,marker):
        # Split long straight profile edges, especially the narrow openings.
        q=[]
        for a,b in zip(p,np.roll(p,-1,axis=0)):
            m=max(1,math.ceil(np.linalg.norm(b-a)/(.10 if fine else .15)))
            q.extend(a+(b-a)*i/m for i in range(m))
        s=len(vertices);vertices.extend(q);segments.extend((s+i,s+(i+1)%len(q)) for i in range(len(q)));markers.extend([marker]*len(q))
    add(outer,2)
    for p in profiles:add(p,1)
    mesh=triangle.triangulate({"vertices":np.array(vertices),"segments":np.array(segments),"segment_markers":np.array(markers)[:,None],"holes":np.array(holes)},f"pq28a{area:.9g}Q")
    xy=mesh["vertices"];tri=mesh["triangles"];edges=mesh["segments"];mark=mesh["segment_markers"].ravel()
    assert set(mark)=={1,2}
    boundary=gf.boundary_edges(tri)
    assert {tuple(x) for x in np.sort(edges,axis=1)}=={tuple(x) for x in boundary}
    p=xy[tri];A=abs((p[:,1,0]-p[:,0,0])*(p[:,2,1]-p[:,0,1])-(p[:,2,0]-p[:,0,0])*(p[:,1,1]-p[:,0,1])).sum()/2
    def polyarea(v):return abs(np.sum(v[:,0]*np.roll(v[:,1],-1)-v[:,1]*np.roll(v[:,0],-1)))/2
    expected=polyarea(outer)-sum(polyarea(v) for v in profiles)
    assert abs(A/expected-1)<1e-9
    return xy,tri,edges[mark==1],edges[mark==2]

def render(f,state,out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.tri as mt
    n=f.nd;m=f.np;u=state[:n];v=state[n:2*n];T=state[2*n+m:]
    a,b,c,d,e,h=f.el.T
    t=np.vstack([np.column_stack(x) for x in ((a,d,h),(d,b,e),(h,e,c),(d,e,h))])
    mesh=mt.Triangulation(f.points[:,0],f.points[:,1],t)
    fig,axs=plt.subplots(1,2,figsize=(10,4.9),layout="constrained")
    for ax,z,title,cmap in zip(axs,[T,np.hypot(u,v)],["Dimensionless temperature","Speed / free-fall velocity"],["inferno","viridis"]):
        im=ax.tripcolor(mesh,z,shading="gouraud",cmap=cmap);fig.colorbar(im,ax=ax,shrink=.78)
        ax.set(aspect="equal",title=title,xlabel="x / L",ylabel="y / L")
    # Directions sampled only at real fluid mesh nodes.
    stride=max(1,n//260);idx=np.arange(0,n,stride)
    axs[1].quiver(f.points[idx,0],f.points[idx,1],u[idx],v[idx],color="white",alpha=.8,scale_units="width",scale=12)
    fig.savefig(out/"flow.png",dpi=150);plt.close(fig)

def run(case,out):
    out.mkdir(parents=True,exist_ok=False)
    if case.startswith("cavity-"):
        ra=int(case.split("-")[1]);n,ref=BENCH[ra];f,r,state=gf.cavity(n,ra)
        r.update(reference_Nu=ref,Nu_relative_error=abs(r["hot_flux"]/ref-1),mesh_intervals=n)
        assert r["Nu_relative_error"]<.01 and abs(r["conduction_flux"]-1)<1e-8
        r["kind"]="benchmark"
    else:
        shape,size=case.rsplit("-",1);g,ri,ro,scale=source(shape)
        xy,tri,hot,cold=make_gap(shape,size,g,ri,ro)
        f=gf.Flow(xy,tri,hot,cold,PR);r,state=f.solve(PILOT_RA)
        r.update(kind="dimensionless_gap_pilot",shape=shape,mesh_size=size,
                 geometry=g,source_run_id=SOURCE_RUN,source_commit_sha=SOURCE_SHA,physical_scale_estimate=scale)
        if shape=="circular":
            exact=2*math.pi/math.log(ro/ri);r["analytic_conduction_flux"]=exact
            assert abs(r["conduction_flux"]/exact-1)<.005
    r.update(schema="ipb-natural-convection-case-v1",case=case)
    gs.dump(out/"result.json",r)
    np.savez_compressed(out/"flow.npz",points=f.points,triangles_p2=f.el,triangles_p1=f.tri,
                        u=state[:f.nd],v=state[f.nd:2*f.nd],p=state[2*f.nd:2*f.nd+f.np],theta=state[2*f.nd+f.np:])
    render(f,state,out)
    print(json.dumps(r,ensure_ascii=False,indent=2),flush=True)

def summarize(root,out):
    rows=[gs.read(root/c/"result.json") for c in CASES];comparisons=[]
    for c,r in zip(CASES,rows):
        assert r["case"]==c and r["schema"]=="ipb-natural-convection-case-v1"
        assert r["balance_relative"]<1e-5 and r["pressure_residual"]<1e-8
        assert r["continuation"][-1][0]==r["Ra"] and r["continuation"][-1][2]<1e-10
        if r["kind"]=="benchmark":assert r["Nu_relative_error"]<.01
        else:assert r["Ra"]==PILOT_RA and r["source_run_id"]==SOURCE_RUN
    for shape in ("circular","four_angles"):
        a,b=[next(r for r in rows if r["case"]==shape+"-"+s) for s in ("coarse","fine")]
        err=abs(a["hot_flux"]/b["hot_flux"]-1);ke=abs(a["enhancement"]/b["enhancement"]-1)
        comparisons.append({"shape":shape,"hot_flux_relative_change":err,"enhancement_relative_change":ke,
                            "passes_3percent_screen":max(err,ke)<.03})
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-natural-convection-study-v1","cases":rows,"mesh_comparisons":comparisons,
        "limitations":["steady 2D laminar Boussinesq equations; numerical benchmark is not full-scale validation",
        "isothermal walls and artificial Ra=1e4 in both IPB pilots",
        "no radiation, Joule source, conjugate heat transfer, axial flow or turbulence in fluid solve",
        "no new effective heat-transfer coefficient applied to earlier thermal models"]})
    lines=["# Natural convection: cavity benchmark and dimensionless IPB pilots","",
        "P2 velocity and temperature, P1 pressure; heat flux from conservative weak boundary reactions.",
        "The two IPB contours use a shared reference circular gap length. Ra=10000 is deliberately artificial.","",
        "| Case | Ra | Hot flux / kΔT | Conductive flux / kΔT | Enhancement | Heat balance relative |",
        "|---|---:|---:|---:|---:|---:|"]
    for r in rows:lines.append(f"| {r['case']} | {r['Ra']:.6g} | {r['hot_flux']:.6g} | {r['conduction_flux']:.6g} | {r['enhancement']:.6g} | {r['balance_relative']:.4g} |")
    lines+=["","| Shape | Heat flux mesh change % | Enhancement change % | 3% screen |","|---|---:|---:|---|"]
    for r in comparisons:lines.append(f"| {r['shape']} | {100*r['hot_flux_relative_change']:.5f} | {100*r['enhancement_relative_change']:.5f} | {r['passes_3percent_screen']} |")
    lines+=["","A failed mesh screen remains visible, not an accepted converged prediction. Physical Ra is much larger; no full-scale temperatures or velocities inferred."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("run","summarize"));p.add_argument("--case",choices=CASES);p.add_argument("--root",type=Path);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.task=="run":run(a.case,a.out)
    else:summarize(a.root,a.out)
