#!/usr/bin/env python3
"""Pressure-preserving restart control for the dimensional KG air model.

The original calculation and its archive remain immutable. A physical
reference pressure is not an arbitrary gauge in a closed ideal-gas domain.
At each positive-time restart, preserve p at the configured reference cell
rather than reset it to the initial nominal pressure.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_properties as prop

SOURCE_RUN=47668754655
SOURCE_SHA="f923482f2b4b1ce9413a725ff634a1ebea92f965"
DIAGNOSTIC_RUN=47775456847
CASES=("air-95600-constant","air-95600-variable")
CONTROL_CASE="air-95600-variable"
# Predeclared restart equivalence criteria; these are not the experimental
# tolerances or a relaxed stationary-flow acceptance criterion.
U_TOL=.002
T_TOL=.0002
P_TOL=1e-5
Q_TOL=.001

def preserve_pressure(root,j):
    times=of.time_dirs(root)
    if not times:return None
    t,folder=times[-1]
    f=root/"system/fvSolution";s=f.read_text(encoding="utf-8")
    cells=re.findall(r"\bpRefCell\s+(\d+)\s*;",s)
    refs=re.findall(r"\bpRefValue\s+([+\-0-9.eE]+)\s*;",s)
    assert len(cells)==len(refs)==1,"Ambiguous pressure reference"
    cell=int(cells[0]);n=j["cells"]
    assert 0<=cell<n
    p=of.parse_value(of.strip((folder/"p").read_text()),"internalField",n,1)[:,0]
    assert np.all(np.isfinite(p)) and np.all(p>0)
    anchor=float(p[cell])
    new,count=re.subn(r"(\bpRefValue\s+)[+\-0-9.eE]+\s*;",
                    lambda m:m[1]+format(anchor,".17g")+";",s)
    assert count==1
    of.put(f,new)
    record=dict(time_s=t,cell=cell,previous_reference_Pa=float(refs[0]),
                saved_cell_pressure_Pa=anchor,new_reference_Pa=anchor)
    print("Pressure-preserving restart",record,flush=True)
    return record

def control(root,j,end,interval=10,purge=5):
    prop.physical_control(root,j,end)
    p=root/"system/controlDict";s=p.read_text()
    unit=prop.L/j["conditions"]["freefall_m_s"]
    for key,v in (("writeInterval",interval*unit),("purgeWrite",purge)):
        s,n=re.subn(r"(?m)^(\s*"+key+r"\s+)[^;]+;",
                    lambda m:m[1]+format(v,".17g")+";",s)
        assert n==1,key
    of.put(p,s)
    # OpenFOAM reads the saved time directory and adaptive-step metadata.
    # Do not recreate or overwrite the saved p, p_rgh, T, U, phi or time.
    return preserve_pressure(root,j)

def norm(area,field):
    v=np.asarray(field)
    if v.ndim==2:v=np.sum(v*v,axis=1)
    else:v=v*v
    return math.sqrt(float(np.dot(area,v))/float(area.sum()))

def compare(a,b,j,tstar):
    scale=prop.L/j["conditions"]["freefall_m_s"]
    def at(root):
        t,p=min(of.time_dirs(root),key=lambda x:abs(x[0]-tstar*scale))
        assert abs(t/scale-tstar)<1e-6
        return prop.physical_snapshot(root,j,t,p)
    ha,Ta,Ua,Pa=at(a);hb,Tb,Ub,Pb=at(b)
    with np.load(a/"mesh.npz",allow_pickle=False) as d:area=d["cell_area"]
    u=norm(area,Ua-Ub)/max(norm(area,Ua),1e-12)
    temp=norm(area,Ta-Tb)/j["conditions"]["delta_T_K"]
    p=norm(area,Pa-Pb)/max(norm(area,Pa),1.)
    q=max(abs(hb[k]/ha[k]-1) for k in ("hot_W_per_m","cold_W_per_m"))
    return dict(time_freefall=tstar,relative_velocity_L2=u,
        temperature_RMS_over_deltaT=temp,relative_pressure_L2=p,relative_wall_flux=q,
        passed=u<U_TOL and temp<T_TOL and p<P_TOL and q<Q_TOL)

def validate_baseline(raw,final):
    r=gs.read(final/"result.json");j=r["job"]
    assert r["schema"]=="ipb-kg-dimensional-case-v1" and j["case"]==CONTROL_CASE
    assert gs.read(raw/"job.json")==j and j["openfoam_version"]=="2512"
    assert j["conditions"]==prop.conditions("air-95600")
    t,folder=of.time_dirs(raw)[-1]
    assert math.isclose(t* j["conditions"]["freefall_m_s"]/prop.L,480.,abs_tol=1e-6)
    h,T,U,P=prop.physical_snapshot(raw,j,t,folder)
    with np.load(final/"field.npz",allow_pickle=False) as f:
        np.testing.assert_allclose(T,f["T_K"],rtol=0,atol=1e-9)
        np.testing.assert_allclose(U,f["U_m_s"],rtol=0,atol=1e-9)
        np.testing.assert_allclose(P,f["p_Pa"],rtol=0,atol=1e-7)
    return j,folder

def copy_case(raw,folder,dest):
    dest.mkdir(parents=True,exist_ok=False)
    for name in ("constant","system"):shutil.copytree(raw/name,dest/name)
    shutil.copytree(folder,dest/folder.name)
    for name in ("job.json","mesh.npz"):shutil.copy2(raw/name,dest/name)

def run_control(raw,final,root,out):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j,folder=validate_baseline(raw,final)
    a,b=root/"continuous",root/"split"
    copy_case(raw,folder,a);copy_case(raw,folder,b)
    anchors=[]
    for dest,end in ((a,500),(b,490),(b,500)):
        rec=control(dest,j,end,interval=2,purge=0)
        assert rec is not None
        anchors.append(dict(branch=dest.name,end_freefall=end,**rec))
        of.command(dest,[prop.SOLVER],f"solve-{end}.log")
    rows=[compare(a,b,j,t) for t in (480,482,484,486,488,490,492,494,496,498,500)]
    result=dict(schema="ipb-kg-restart-control-v1",baseline_run_id=SOURCE_RUN,
        diagnostic_run_id=DIAGNOSTIC_RUN,case=CONTROL_CASE,anchors=anchors,comparisons=rows,
        tolerances=dict(velocity_L2=U_TOL,temperature_RMS_over_deltaT=T_TOL,
                        pressure_L2=P_TOL,wall_flux=Q_TOL),
        passed=all(x["passed"] for x in rows))
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    lines=["# Pressure-preserving restart: continuous vs split","",
           "Same saved initial fields at t*=480; branch A to 500; branch B restart at 490.",
           "Both branches preserve reference-cell pressure at each positive-time start.",
           "| t* | Velocity difference % | T RMS / deltaT % | Pressure difference % | Wall-flux difference % | Pass |",
           "|---:|---:|---:|---:|---:|---|"]
    for x in rows:lines.append(f"| {x['time_freefall']} | {100*x['relative_velocity_L2']:.6g} | {100*x['temperature_RMS_over_deltaT']:.6g} | {100*x['relative_pressure_L2']:.6g} | {100*x['relative_wall_flux']:.6g} | {x['passed']} |")
    lines+=["",f"Restart equivalence: {result['passed']}. This is not a stationary-flow or experimental validation."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)
    assert result["passed"],"Restart equivalence failed"

def run_corrected(root,out,name):
    assert name in CASES and os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=prop.physical_setup(root,name)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    stages=[];anchors=[]
    # Fresh initial state: no dependency on the disturbed trajectory of the
    # historical run. Start with one uninterrupted 0 -> 480 integration.
    # If non-stationary, extend the same solution with preserved pressure.
    for end in (480,720,960):
        anchor=control(root,j,end)
        if anchor is not None:anchors.append(anchor)
        of.command(root,[prop.SOLVER],f"solve-{end}.log")
        hist,checks,T,U,P=prop.assess_physical(root,j)
        assert math.isclose(hist[-1]["time_freefall"],end,rel_tol=1e-7,abs_tol=1e-6)
        stages.append(dict(end_freefall=end,snapshots=hist,checks=checks))
        gs.dump(root/"stage-history.json",dict(stages=stages,anchors=anchors))
        print("Screen",checks,flush=True)
        if checks["accepted"]:break
    h=hist[-1];native=prop.native_physical(root,j,h)
    err=abs(h["keq_mean"]/j["conditions"]["reference"]["keq"]-1)
    tol=prop.kg.EXPERIMENT_TOL
    result=dict(schema="ipb-kg-corrected-dimensional-case-v1",job=j,stages=stages,
        pressure_anchors=anchors,snapshots=hist,checks=checks,native_wall_gradient=native,
        previous_run_id=SOURCE_RUN,diagnostic_run_id=DIAGNOSTIC_RUN,
        comparison_error=err,comparison_tolerance=tol,
        comparison_passed=checks["accepted"] and native["passed"] and err<tol)
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",T_K=T,U_m_s=U,p_Pa=P)
    print(result,flush=True)

def summarize(root,out):
    rows={}
    lines=["# KG highest-Rayleigh regime: corrected pressure-preserving integration","",
        "| Case | Final t* | Mean pressure Pa | Ra estimate | keq/k | Experimental error % | Stationary checks | Reference pass |",
        "|---|---:|---:|---:|---:|---:|---|---|"]
    for name in CASES:
        r=gs.read(root/("corrected-"+name)/"result.json");j=r["job"];h=r["snapshots"][-1]
        assert r["schema"]=="ipb-kg-corrected-dimensional-case-v1" and j["case"]==name
        assert j["conditions"]==prop.conditions("air-95600") and r["previous_run_id"]==SOURCE_RUN
        assert len(r["stages"])==len(r["pressure_anchors"])+1
        assert r["comparison_passed"]==(r["checks"]["accepted"] and r["native_wall_gradient"]["passed"] and r["comparison_error"]<prop.kg.EXPERIMENT_TOL)
        lines.append(f"| {name} | {h['time_freefall']:.6g} | {h['mean_pressure_Pa']:.8g} | {h['Ra_based_on_mean_pressure']:.8g} | {h['keq_mean']:.8g} | {100*r['comparison_error']:.6g} | {r['checks']['accepted']} | {r['comparison_passed']} |")
        rows[name]=r
    lines+=["","The initial gas mass and temperatures were not adjusted to fit heat transfer. Stationary thresholds are unchanged.",
            "If stationary checks fail, no converged reference result is claimed. Next investigate time-averaged flow and physical mean-pressure matching separately."]
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"study.json",dict(schema="ipb-kg-corrected-dimensional-study-v1",cases=rows))
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("control","run","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--raw",type=Path);p.add_argument("--baseline",type=Path);p.add_argument("--case",choices=CASES);a=p.parse_args()
    if a.task=="control":run_control(a.raw,a.baseline,a.root,a.out)
    elif a.task=="run":run_corrected(a.root,a.out,a.case)
    else:summarize(a.root,a.out)
