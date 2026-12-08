#!/usr/bin/env python3
"""Pressure/mass sensitivity independent of the measured wall heat flux."""
import argparse
import math
import os
from pathlib import Path
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart

SOURCE_RUN=48092636028
SOURCE_SHA="44efa5e1513b344fdfcbf4059787f27e03ce73c8"
TARGET_RA=95600.
RA_TOL=.01

def pressure_for_target(initial_pressure,actual_ra,target_ra=TARGET_RA):
    if not all(math.isfinite(x) and x>0 for x in (initial_pressure,actual_ra,target_ra)):
        raise ValueError("Positive finite pressure and Rayleigh numbers required")
    return initial_pressure*math.sqrt(target_ra/actual_ra)

def run(raw,root,out,name):
    assert name in restart.CASES and os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    source=gs.read(raw/"result.json")
    assert source["schema"]=="ipb-kg-corrected-dimensional-case-v1"
    assert source["job"]["case"]==name and source["job"]["conditions"]==prop.conditions("air-95600")
    assert source["checks"]["accepted"] and source["native_wall_gradient"]["passed"]
    baseline=source["snapshots"][-1]
    pressure=pressure_for_target(prop.P0,baseline["Ra_based_on_mean_pressure"])
    j=prop.physical_setup(root,name,initial_pressure_Pa=pressure)
    assert j["conditions"]==source["job"]["conditions"]
    assert j["transport"]==source["job"]["transport"]
    assert math.isclose(j["initial_mass_kg_per_m"]/source["job"]["initial_mass_kg_per_m"],pressure/prop.P0,rel_tol=1e-10)
    mesh=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in mesh and "Failed" not in mesh
    stages=[];anchors=[]
    for end in (480,720,960):
        anchor=restart.control(root,j,end)
        if anchor is not None:anchors.append(anchor)
        of.command(root,[prop.SOLVER],f"solve-{end}.log")
        hist,checks,T,U,P=prop.assess_physical(root,j)
        assert math.isclose(hist[-1]["time_freefall"],end,rel_tol=1e-7,abs_tol=1e-6)
        stages.append(dict(end_freefall=end,snapshots=hist,checks=checks))
        gs.dump(root/"stage-history.json",dict(stages=stages,anchors=anchors))
        if checks["accepted"]:break
    h=hist[-1];native=prop.native_physical(root,j,h)
    ra_error=abs(h["Ra_based_on_mean_pressure"]/TARGET_RA-1)
    error=abs(h["keq_mean"]/j["conditions"]["reference"]["keq"]-1)
    result=dict(schema="ipb-kg-pressure-sensitivity-v1",source_run=SOURCE_RUN,
        job=j,baseline=baseline,target_Ra=TARGET_RA,Ra_relative_error=ra_error,
        Ra_tolerance=RA_TOL,Ra_matched=ra_error<RA_TOL,
        stages=stages,pressure_anchors=anchors,snapshots=hist,checks=checks,
        native_wall_gradient=native,comparison_error=error,
        comparison_tolerance=prop.kg.EXPERIMENT_TOL,
        comparison_passed=checks["accepted"] and native["passed"] and ra_error<RA_TOL and error<prop.kg.EXPERIMENT_TOL)
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",T_K=T,U_m_s=U,p_Pa=P)
    print(result,flush=True)

def summarize(root,out):
    lines=["# Pressure / mass sensitivity at tabulated Rayleigh number","",
        "Initial pressure selected from the preceding stationary Ra only, not wall heat flux.",
        "Same wall temperatures, mesh, transport law and numerical thresholds. Unknown experimental pressure is not inferred.",
        "", "| Case | Initial p Pa | Final p Pa | Ra | keq/k | Experimental error % | Stationary | Ra matched | Reference pass |",
        "|---|---:|---:|---:|---:|---:|---|---|---|"]
    rows={}
    for name in restart.CASES:
        r=gs.read(root/("pressure-"+name)/"result.json");h=r["snapshots"][-1]
        assert r["source_run"]==SOURCE_RUN and r["job"]["case"]==name
        assert r["target_Ra"]==TARGET_RA and r["Ra_tolerance"]==RA_TOL
        assert r["comparison_passed"]==(r["checks"]["accepted"] and r["native_wall_gradient"]["passed"] and r["Ra_matched"] and r["comparison_error"]<prop.kg.EXPERIMENT_TOL)
        lines.append(f"| {name} | {r['job']['initial_pressure_Pa']:.8g} | {h['mean_pressure_Pa']:.8g} | {h['Ra_based_on_mean_pressure']:.8g} | {h['keq_mean']:.8g} | {100*r['comparison_error']:.6g} | {r['checks']['accepted']} | {r['Ra_matched']} | {r['comparison_passed']} |")
        rows[name]=r
    lines+=["","A successful workflow is not a successful physical comparison. No transfer to IPB operating Ra is implied."]
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"study.json",dict(schema="ipb-kg-pressure-sensitivity-study-v1",cases=rows))
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--baseline",type=Path);p.add_argument("--case",choices=restart.CASES);a=p.parse_args()
    if a.task=="run":run(a.baseline,a.root,a.out,a.case)
    else:summarize(a.root,a.out)
