#!/usr/bin/env python3
"""Independent cavity/annulus/quad-topology checks for pinned OpenFOAM v2512."""
import argparse
import math
import os
from pathlib import Path
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_gap_diagnostics as diag
import natural_convection_study as prior

CASES={
    "cavity-tri40-repeat":("cavity","tri",40,"limited","limited","gauss"),
    "cavity-tri40-corrected":("cavity","tri",40,"limited","corrected","gauss"),
    "cavity-tri40-ls-corrected":("cavity","tri",40,"limited","corrected","leastSquares"),
    "cavity-quad40":("cavity","quad",40,"limited","limited","gauss"),
    "ring-conduction":("ring","quad",24,"limited","corrected","gauss"),
    "ring-coarse":("ring","quad",12,"limited","corrected","gauss"),
    "ring-fine":("ring","quad",24,"limited","corrected","gauss"),
    "angles-quad-coarse":("angles","quad","coarse","limited","corrected","leastSquares"),
    "angles-quad-fine":("angles","quad","fine","limited","corrected","leastSquares"),
}
RA=10000.
REFERENCE_RUN=47517142715
REFINEMENT_RUN=47518931339

def ring_mesh(ri,ro,nr,base_angles=216,split=1):
    """Concentric polygonal annulus, one block of convex quadrilaterals.
    Fine angular sampling splits the SAME chords: no geometry change.
    The radial coordinate is linear between the two concentric polygons.
    """
    assert 0<ri<ro and nr>=1 and base_angles>=12 and split>=1
    theta=np.arange(base_angles)*2*np.pi/base_angles
    p=np.column_stack((np.cos(theta),np.sin(theta)))
    u=np.arange(split)/split
    v=(p[:,None,:]*(1-u[None,:,None])+np.roll(p,-1,axis=0)[:,None,:]*u[None,:,None]).reshape(-1,2)
    nt=len(v)
    xy=(np.linspace(ri,ro,nr+1)[:,None,None]*v[None,:,:]).reshape(-1,2)
    cells=np.array([(i*nt+k,(i+1)*nt+k,(i+1)*nt+(k+1)%nt,i*nt+(k+1)%nt)
                    for i in range(nr) for k in range(nt)])
    walls={"hot":np.array([(k,(k+1)%nt) for k in range(nt)]),
           "cold":np.array([(nr*nt+k,nr*nt+(k+1)%nt) for k in range(nt)])}
    return xy,cells,walls

def prepare(root,name):
    kind,topology,size,advection,diffusion,grad=CASES[name]
    meta={"kind":kind,"case":name,"topology":topology,"resolution":size,
          "advection":advection,"diffusion":diffusion,"gradient":grad,
          "baseline_run_id":REFERENCE_RUN,"refinement_run_id":REFINEMENT_RUN,
          "effective_Ra":0. if name=="ring-conduction" else RA}
    if kind=="cavity":
        xy,tri,walls=of.quad_cavity(size) if topology=="quad" else diag.cavity(size)
        meta["reference_Nu"]=prior.BENCH[int(RA)][1]
    elif kind=="ring":
        g,ri,ro,scale=prior.source("circular")
        xy,tri,walls=ring_mesh(ri,ro,size,216,1 if size==12 else 2)
        meta.update(geometry=g,reference_radii=[ri,ro],analytic_conduction_flux=2*math.pi/math.log(ro/ri),
                    previous_P2_fine_flux=of.P2_FINE_CIRCULAR,polygon_sides=216)
    else:
        g,ri,ro,scale=prior.source("four_angles")
        xy,tri,hot,cold=prior.make_gap("four_angles",size,g,ri,ro)
        xy,tri,walls=diag.quadrangulate(xy,tri,{"hot":hot,"cold":cold})
        meta.update(geometry=g,mesh_origin="three convex quadrilaterals per original Triangle cell")
    j=of.setup(root,xy,tri,walls,RA,meta)
    f=root/"system/fvSchemes";s=f.read_text()
    if advection=="limited":
        for a,b in (("div(phi,U) bounded Gauss upwind;","div(phi,U) bounded Gauss limitedLinearV 1;"),
                    ("div(phi,T) bounded Gauss upwind;","div(phi,T) bounded Gauss limitedLinear 1;")):
            assert s.count(a)==1;s=s.replace(a,b)
    if diffusion=="corrected":
        assert s.count("limited 0.3333333333")==2
        s=s.replace("limited 0.3333333333","corrected")
    if grad=="leastSquares":
        assert s.count("gradSchemes { default Gauss linear; }")==1
        s=s.replace("gradSchemes { default Gauss linear; }","gradSchemes { default leastSquares; }")
    of.put(f,s)
    if name=="ring-conduction":diag.no_gravity(root)
    return j

def native_flux_from_gradient(root,j,gradient_text):
    """Independent code path: project native OpenFOAM grad(T) patch vectors
    onto actual outward face normals. This checks our Python reconstruction,
    not the continuum accuracy of a discrete wall derivative.
    """
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        normals=d["face_normals"];areas=d["face_areas"]
    result={}
    for patch,sign in (("hot",1.),("cold",-1.)):
        p=j["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        gradient=of.boundary_values(gradient_text,patch,p["count"],3)
        result[patch]=float(sign*np.dot(np.sum(gradient*normals[a:b],axis=1),areas[a:b])/of.DEPTH)
    return result

def native_check(root,j,h):
    try:
        of.command(root,[of.SOLVER,"-postProcess","-func","grad(T)","-latestTime"],"native-gradient.log")
        p=of.time_dirs(root)[-1][1]/"grad(T)"
        if not p.is_file():raise ValueError("Native grad(T) field not written")
        flux=native_flux_from_gradient(root,j,of.strip(p.read_text()))
        old={"hot":h["hot_flux"],"cold":h["cold_flux"]}
        err=max(abs(flux[k]-old[k])/max(1e-12,abs(old[k])) for k in old)
        return {"status":"compared","flux":flux,"max_relative_difference":err,"passed":err<1e-5}
    except (AssertionError,ValueError,OSError) as exc:
        # Preserve valid solver data and the error/log, but do NOT claim
        # independent agreement if the native function object is unavailable.
        return {"status":"unavailable","error":str(exc),"passed":False}

def run(root,out,name):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=prepare(root,name)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (60,120,240,360):
        of.control(root,end,.05)
        of.command(root,[of.SOLVER],f"solve-{end}.log")
        ts=of.time_dirs(root);assert ts and abs(ts[-1][0]-end)<1e-6
        hist,checks,T,U=of.assess(root,j)
        print("Screen",checks,flush=True)
        if checks["accepted"]:break
    h=hist[-1]
    native=native_check(root,j,h)
    result={"schema":"ipb-openfoam-topology-case-v1","job":j,"checks":checks,
            "snapshots":hist,"native_wall_gradient":native}
    if j["kind"]=="cavity":
        error=abs(h["hot_flux"]/j["reference_Nu"]-1)
        result.update(relative_reference_error=error,reference_passed=checks["accepted"] and error<.03)
    if name=="ring-conduction":
        error=abs(h["hot_flux"]/j["analytic_conduction_flux"]-1)
        result.update(relative_reference_error=error,reference_passed=checks["accepted"] and error<.01 and h["velocity_max_freefall"]<1e-8)
    if j["kind"]=="ring" and name!="ring-conduction":
        result["relative_difference_vs_P2_fine"]=abs(h["hot_flux"]/of.P2_FINE_CIRCULAR-1)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    # Preserve quad topology separately; triangle plotting cannot consume it.
    # Split each quad into two triangles and repeat its cell-centred values
    # ONLY for visualisation, never for flux or mesh convergence.
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        xy,tri=d["xy"],d["tri"]
    np.savez_compressed(out/"mesh.npz",xy=xy,cells=tri)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    fig,axs=plt.subplots(1,2,figsize=(10,4.8),layout="constrained")
    for ax,values,title,cmap in zip(axs,[T,np.linalg.norm(U,axis=1)],["Dimensionless temperature","Speed / free-fall velocity"],["inferno","viridis"]):
        im=PolyCollection(xy[tri],array=values,cmap=cmap,edgecolors="none")
        ax.add_collection(im);ax.autoscale_view();ax.set(aspect="equal",title=title)
        fig.colorbar(im,ax=ax,shrink=.78)
    fig.savefig(out/"flow.png",dpi=145);plt.close(fig)
    print(result,flush=True)

def summary(root,out):
    rows={}
    for name in CASES:
        r=gs.read(root/("topology-"+name)/"result.json");j=r["job"]
        assert r["schema"]=="ipb-openfoam-topology-case-v1" and j["case"]==name and j["openfoam_version"]=="2512"
        assert (j["kind"],j["topology"],j["resolution"],j["advection"],j["diffusion"],j["gradient"])==CASES[name]
        rows[name]=r
    meshes=[]
    for name,a,b in (("ring","ring-coarse","ring-fine"),("four-angle quads","angles-quad-coarse","angles-quad-fine")):
        x,y=rows[a],rows[b];error=abs(x["snapshots"][-1]["hot_flux"]/y["snapshots"][-1]["hot_flux"]-1)
        meshes.append({"geometry":name,"relative_flux_change":error,"passed":error<.03 and all(r["checks"]["accepted"] for r in (x,y))})
    lines=["# OpenFOAM v2512 topology and flux diagnostics","",
           "| Case | Cells | Hot Q/(k dT) | Balance % | Reference error % | Reference pass | Native flux | Steady/balance/bounds |",
           "|---|---:|---:|---:|---:|---|---|---|"]
    for name,r in rows.items():
        j=r["job"];h=r["snapshots"][-1];n=r["native_wall_gradient"]
        error=f"{100*r['relative_reference_error']:.5g}" if "relative_reference_error" in r else "n/a"
        nat=f"{100*n['max_relative_difference']:.5g}% ({n['passed']})" if n["status"]=="compared" else "unavailable"
        lines.append(f"| {name} | {j['cells']} | {h['hot_flux']:.8g} | {100*h['balance_relative']:.5g} | {error} | {r.get('reference_passed','n/a')} | {nat} | {r['checks']['accepted']} |")
    lines+=["","| Geometry | Mesh change % | Pass <3% |","|---|---:|---|"]
    for m in meshes:lines.append(f"| {m['geometry']} | {100*m['relative_flux_change']:.6g} | {m['passed']} |")
    lines+=["",f"Ring fine vs P2 fine: {100*rows['ring-fine']['relative_difference_vs_P2_fine']:.6g}%.",
            "Native gradient compares two discrete postprocessing paths, not experimental accuracy.",
            "No operating IPB heat-transfer coefficient is accepted by this workflow."]
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"study.json",{"schema":"ipb-openfoam-topology-study-v1","cases":list(rows.values()),"mesh_comparisons":meshes})
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("run","summarize"));p.add_argument("--case",choices=CASES)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.task=="run":run(a.root,a.out,a.case)
    else:summary(a.root,a.out)
