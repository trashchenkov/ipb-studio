#!/usr/bin/env python3
"""Controlled OpenFOAM v2512 cavity verification after the Ra=1e4 error.
Only mesh, mesh topology, or convection discretization changes.
Historical gap cases and acceptance criteria remain unchanged.
"""
import argparse
import math
from pathlib import Path
import os
import numpy as np
import geometry_study as gs
import gap_flow as gf
import natural_convection_study as prior
import openfoam_gap_study as of

CASES={
    "tri40-limited-ra10000":("tri",40,"limited",10000),
    "tri80-upwind-ra10000":("tri",80,"upwind",10000),
    "tri80-limited-ra10000":("tri",80,"limited",10000),
    "quad40-limited-ra10000":("quad",40,"limited",10000),
    "tri80-limited-ra1000":("tri",80,"limited",1000),
}
BASELINE={1000:1.097556410999971,10000:2.134969563000197}
BASE_RUN=47517142715
BASE_COMMIT="86b672f9d3d48bc77abb7f9cbbfb73f61f5bf9c2"

def setup(root,name):
    topology,n,scheme,ra=CASES[name]
    if topology=="quad":xy,tri,walls=of.quad_cavity(n)
    else:
        xy,tri=gf.cavity_mesh(n)
        e=gf.boundary_edges(tri);hot=np.all(xy[e,0]==0,axis=1);cold=np.all(xy[e,0]==1,axis=1)
        walls={"hot":e[hot],"cold":e[cold],"insulated":e[~(hot|cold)]}
    meta={"kind":"cavity_refinement","case":name,"reference_Nu":prior.BENCH[ra][1],
          "topology":topology,"intervals":n,"advection_scheme":scheme,
          "baseline_run_id":BASE_RUN,"baseline_commit":BASE_COMMIT}
    j=of.setup(root,xy,tri,walls,float(ra),meta)
    if scheme=="limited":
        p=root/"system/fvSchemes";s=p.read_text()
        # Modify only convective interpolation, not gradients/diffusion,
        # time integrator, pressure corrections, or convergence thresholds.
        for a,b in (("div(phi,U) bounded Gauss upwind;","div(phi,U) bounded Gauss limitedLinearV 1;"),
                    ("div(phi,T) bounded Gauss upwind;","div(phi,T) bounded Gauss limitedLinear 1;")):
            assert s.count(a)==1
            s=s.replace(a,b)
        of.put(p,s)
    return j

def run(root,out,name):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512","Use pinned v2512 runtime"
    j=setup(root,name)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (60,120,240,360):
        of.control(root,end,.05)
        of.command(root,[of.SOLVER],f"solve-{end}.log")
        times=of.time_dirs(root);assert times and abs(times[-1][0]-end)<1e-6
        hist,checks,T,U=of.assess(root,j)
        print("Screen",checks,flush=True)
        if checks["accepted"]:break
    error=abs(hist[-1]["hot_flux"]/j["reference_Nu"]-1)
    r={"schema":"ipb-cavity-refinement-v1","job":j,"checks":checks,"snapshots":hist,
       "relative_Nu_error":error,"benchmark_passed":checks["accepted"] and error<.03}
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",r)
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    print(r,flush=True)

def summarize(root,out):
    rows=[]
    for name,(topology,n,scheme,ra) in CASES.items():
        r=gs.read(root/("cavity-"+name)/"result.json");j=r["job"]
        assert r["schema"]=="ipb-cavity-refinement-v1" and j["case"]==name and j["Ra"]==ra
        assert (j["topology"],j["intervals"],j["advection_scheme"])==(topology,n,scheme)
        assert j["openfoam_version"]=="2512"
        nu=r["snapshots"][-1]["hot_flux"];err=abs(nu/prior.BENCH[ra][1]-1)
        assert math.isclose(err,r["relative_Nu_error"],rel_tol=1e-12,abs_tol=1e-14)
        assert r["benchmark_passed"]==(r["checks"]["accepted"] and err<.03)
        rows.append(r)
    lines=["# OpenFOAM v2512 cavity refinement","",
           "Same equations, boundary conditions and Ra/Pr as run 47517142715. No production IPB coefficients are inferred.",
           "", "| Case | Cells | Nu | Reference | Relative error % | Steady/balance/bounds | Benchmark <3% |",
           "|---|---:|---:|---:|---:|---|---|"]
    for ra,nu in BASELINE.items():
        ref=prior.BENCH[ra][1];err=abs(nu/ref-1)
        lines.append(f"| original tri40 upwind Ra={ra} | 3200 | {nu:.8g} | {ref} | {100*err:.5g} | True | {err<.03} |")
    for r in rows:
        j=r["job"];nu=r["snapshots"][-1]["hot_flux"]
        lines.append(f"| {j['case']} | {j['cells']} | {nu:.8g} | {j['reference_Nu']} | {100*r['relative_Nu_error']:.5g} | {r['checks']['accepted']} | {r['benchmark_passed']} |")
    lines+=["","A green workflow means the diagnostic executed. Individual benchmark acceptance is reported separately.",
            "Compare tri40/80 upwind for grid sensitivity, tri40/80 limited for refined advection, and quad40 as topology control. Do not promote a numerical setting from one Ra alone."]
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-cavity-refinement-study-v1","baseline_run_id":BASE_RUN,"cases":rows})
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--case",choices=CASES);p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.task=="run":run(a.root,a.out,a.case)
    else:summarize(a.root,a.out)
