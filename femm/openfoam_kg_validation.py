#!/usr/bin/env python3
"""Kuehn–Goldstein 1976 concentric annulus: preregistered numerical and experimental checks.
No fit to the measured heat transfer. Same nondimensional Boussinesq model,
with exact reported Ra and Pr, nominal L/Di=0.8, and fixed isothermal walls.
"""
import argparse
import math
import os
from pathlib import Path
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_topology_study as topology

REFERENCE=gs.read(Path(__file__).with_name("kuehn_goldstein_reference.json"))
REF={r["id"]:r for r in REFERENCE["cases"]}
CASES={f"{name}-{level}":(name,level) for name in REF for level in ("coarse","fine")}
CASES["air-47000-time"] = ("air-47000","time")
# Predeclared project screens; NOT quoted experimental uncertainties.
MESH_TOL=.03
TIME_TOL=.01
EXPERIMENT_TOL=.05
NUMERICAL_TOL=.03
BALANCE_TOL=.003
STABILITY_TOL=.003
RI=1/(2*REFERENCE["gap_to_inner_diameter"])
RO=RI+1
CONDUCTION=2*math.pi/math.log(RO/RI)

def setup(root,name):
    refname,level=CASES[name];ref=REF[refname]
    nr,split=(12,1) if level=="coarse" else (24,2)
    dt=.025 if level=="time" else .05
    xy,tri,walls=topology.ring_mesh(RI,RO,nr,144,split)
    meta={"kind":"kg1976_validation","case":name,"reference":ref,"reference_doi":REFERENCE["doi"],
          "gap_to_inner_diameter":REFERENCE["gap_to_inner_diameter"],"normalized_radii":[RI,RO],
          "analytic_conduction_flux":CONDUCTION,"radial_intervals":nr,"angular_intervals":144*split,
          "polygon_sides":144,"scheme":"limitedLinear/limitedLinearV 1; corrected diffusion; Gauss linear",
          "mesh_level":level}
    j=of.setup(root,xy,tri,walls,ref["Ra"],meta,dt=dt,pr=ref["Pr"])
    p=root/"system/fvSchemes";s=p.read_text()
    for old,new in (("div(phi,U) bounded Gauss upwind;","div(phi,U) bounded Gauss limitedLinearV 1;"),
                    ("div(phi,T) bounded Gauss upwind;","div(phi,T) bounded Gauss limitedLinear 1;")):
        assert s.count(old)==1;s=s.replace(old,new)
    assert s.count("limited 0.3333333333")==2
    of.put(p,s.replace("limited 0.3333333333","corrected"))
    return j

def assess(root,j):
    hist,checks,T,U=of.assess(root,j)
    # Compare three snapshots and impose tighter integral balance and drift
    # than the preliminary topology experiment.
    accepted=(checks["accepted"] and checks["max_wall_heat_balance_relative"]<BALANCE_TOL
              and checks["hot_flux_max_relative_change"]<STABILITY_TOL)
    return hist,{**checks,"kg_steady_screen_passed":accepted},T,U

def angular_flux(root,j,T):
    """Local conductivity ratio relative to radial conduction at each wall.
    0 deg at top, 180 at bottom. Average mirror locations, but record
    asymmetry instead of imposing symmetry on the full domain.
    """
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        xy,cells=d["xy"],d["tri"]
        centers=d["cell_centers"];normals=d["face_normals"];owners=d["owners"]
        dist=d["face_owner_normal_distance"];areas=d["face_areas"]
    # Face centre direction is equal to that of cell centre for the
    # linear-radius quadrilateral mesh, including split polygon chords.
    results={}
    for patch,radius,wall,sign in (("hot",RI,1.,1.),("cold",RO,0.,-1.)):
        p=j["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        center=centers[owners[a:b],:2]
        direction=np.degrees(np.arctan2(center[:,0],center[:,1]))%360
        flux=sign*(wall-T[owners[a:b]])/dist[a:b]
        local=flux*radius*math.log(RO/RI)
        order=np.argsort(direction);angles=direction[order];values=local[order]
        points=np.arange(0,181,30)
        left=np.interp(points,angles,values,period=360);right=np.interp((-points)%360,angles,values,period=360)
        results[patch]={"angle_deg":points.tolist(),"keq":((left+right)/2).tolist(),
                        "max_mirror_difference":float(np.max(np.abs(left-right))),
                        "wall_flux_W_over_k_dT":float(np.dot(flux,areas[a:b])/of.DEPTH),
                        "all_angles_deg":angles.tolist(),"all_local_keq":values.tolist()}
    return results

def reference_error(ref,hot,cold):
    if ref["kind"]=="numerical":
        return max(abs(hot/ref["keq_inner"]-1),abs(cold/ref["keq_outer"]-1))
    return abs((hot+cold)/2/ref["keq"]-1)

def run(root,out,name):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=setup(root,name);s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (120,240,360,480):
        of.control(root,end,j["max_delta_t"])
        of.command(root,[of.SOLVER],f"solve-{end}.log")
        ts=of.time_dirs(root);assert ts and abs(ts[-1][0]-end)<1e-6
        hist,checks,T,U=assess(root,j)
        print("Screen",checks,flush=True)
        if checks["kg_steady_screen_passed"]:break
    h=hist[-1];native=topology.native_check(root,j,h)
    hot=h["hot_flux"]/CONDUCTION;cold=h["cold_flux"]/CONDUCTION
    ref=j["reference"];error=reference_error(ref,hot,cold)
    tol=NUMERICAL_TOL if ref["kind"]=="numerical" else EXPERIMENT_TOL
    local=angular_flux(root,j,T)
    for patch,k in (("hot","hot_flux"),("cold","cold_flux")):
        assert math.isclose(local[patch]["wall_flux_W_over_k_dT"],h[k],rel_tol=1e-9)
    r={"schema":"ipb-kg1976-case-v1","job":j,"snapshots":hist,"checks":checks,
       "native_wall_gradient":native,"keq_hot":hot,"keq_cold":cold,"keq_mean":(hot+cold)/2,
       "reference_relative_error":error,"reference_tolerance":tol,
       "reference_passed":checks["kg_steady_screen_passed"] and native["passed"] and error<tol,
       "angular":local}
    if ref["kind"]=="numerical":
        for patch,key in (("hot","local_inner"),("cold","local_outer")):
            r["angular"][patch]["reference"]=ref[key]
            r["angular"][patch]["max_absolute_keq_difference"]=max(abs(a-b) for a,b in zip(local[patch]["keq"],ref[key]))
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",r);np.savez_compressed(out/"field.npz",theta=T,U=U)
    print({k:v for k,v in r.items() if k!="angular"},flush=True)

def summary(root,out):
    rows={}
    for name,(refname,level) in CASES.items():
        r=gs.read(root/("kg-"+name)/"result.json");j=r["job"];ref=REF[refname]
        assert r["schema"]=="ipb-kg1976-case-v1" and j["case"]==name and j["reference"]==ref and j["mesh_level"]==level
        assert (j["Ra"],j["Pr"])==(ref["Ra"],ref["Pr"]) and j["openfoam_version"]=="2512"
        assert math.isclose(j["nu_virtual_m2_s"]/j["alpha_virtual_m2_s"],ref["Pr"],rel_tol=1e-12)
        assert math.isclose(j["analytic_conduction_flux"],CONDUCTION,rel_tol=1e-12)
        assert math.isclose(r["keq_hot"],r["snapshots"][-1]["hot_flux"]/CONDUCTION,rel_tol=1e-12)
        assert math.isclose(r["keq_cold"],r["snapshots"][-1]["cold_flux"]/CONDUCTION,rel_tol=1e-12)
        assert math.isclose(r["keq_mean"],(r["keq_hot"]+r["keq_cold"])/2,rel_tol=1e-12)
        err=reference_error(ref,r["keq_hot"],r["keq_cold"])
        assert math.isclose(err,r["reference_relative_error"],rel_tol=1e-12,abs_tol=1e-14)
        tol=NUMERICAL_TOL if ref["kind"]=="numerical" else EXPERIMENT_TOL
        assert r["reference_tolerance"]==tol and r["reference_passed"]==(r["checks"]["kg_steady_screen_passed"] and r["native_wall_gradient"]["passed"] and err<tol)
        rows[name]=r
    comparisons=[]
    for ref in REF:
        a,b=rows[ref+"-coarse"],rows[ref+"-fine"]
        err=abs(a["keq_mean"]/b["keq_mean"]-1)
        comparisons.append(dict(case=ref,kind="mesh",relative_change=err,
            passed=err<MESH_TOL and all(r["checks"]["kg_steady_screen_passed"] for r in (a,b))))
    a,b=rows["air-47000-fine"],rows["air-47000-time"]
    err=abs(a["keq_mean"]/b["keq_mean"]-1)
    comparisons.append(dict(case="air-47000",kind="time",relative_change=err,
        passed=err<TIME_TOL and all(r["checks"]["kg_steady_screen_passed"] for r in (a,b))))
    gate=all(rows[n+"-fine"]["reference_passed"] for n in REF) and rows["air-47000-time"]["reference_passed"] and all(c["passed"] for c in comparisons)
    lines=["# Kuehn–Goldstein 1976 concentric annulus validation","",
        "Nominal L/Di=0.8; full 2-D laminar Boussinesq annulus, actual reported Ra and Pr; no fit.",
        "Experimental mean values: Table 1, p.702; numerical reference: Table 2, p.715.",
        "Project screens: experimental 5%, numerical 3%, grid 3%, step 1%, native gradient agreement 1e-5 relative.",
        "", "| Case | Cells | Ra | Pr | keq hot | keq cold | Reference | Error % | Pass |","|---|---:|---:|---:|---:|---:|---|---:|---|"]
    for name,r in rows.items():
        j=r["job"];ref=j["reference"];v=str(ref["keq"]) if ref["kind"]=="experiment" else f"{ref['keq_inner']}/{ref['keq_outer']}"
        lines.append(f"| {name} | {j['cells']} | {j['Ra']} | {j['Pr']} | {r['keq_hot']:.7g} | {r['keq_cold']:.7g} | {v} | {100*r['reference_relative_error']:.5g} | {r['reference_passed']} |")
    lines+=["","| Reference | Comparison | Change % | Pass |","|---|---|---:|---|"]
    for c in comparisons:lines.append(f"| {c['case']} | {c['kind']} | {100*c['relative_change']:.5g} | {c['passed']} |")
    lines+=["",f"All fine-reference, mesh and time checks passed: {gate}.",
            "Local wall profiles in JSON are diagnostic, not an acceptance criterion. The measurements use finite cylinders and corrected losses; constant-property 2-D similarity is an approximation.",
            "A green workflow is successful execution, not validation if any reference screen is false. No extrapolation to IPB operating Ra is authorised by this result."]
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"study.json",dict(schema="ipb-kg1976-study-v1",cases=list(rows.values()),comparisons=comparisons,validation_gate=gate,reference=REFERENCE))
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("run","summarize"));p.add_argument("--case",choices=CASES)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.task=="run":run(a.root,a.out,a.case)
    else:summary(a.root,a.out)
