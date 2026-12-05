#!/usr/bin/env python3
"""Independent temporal-discretization control after the KG validation run.
The adaptive time-step cap alone may not bind: reduce maxCo as well and
require an observed reduction in the actual step sizes from solver logs.
"""
import argparse
import math
import os
from pathlib import Path
import re
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_validation as kg
import openfoam_topology_study as topology

CASE="air-47000-fine"
LIMIT_CO=.125
LIMIT_DT=.025

def read_steps(root,window=20.):
    rows=[]
    paths=sorted(root.glob("solve-*.log"),key=lambda p:float(p.stem.split("-")[-1]))
    assert paths,"No actual time-step logs"
    # Parse ordered pairs of adaptive step and new time, not the value
    # from controlDict. Each solve restarts from the previous saved time.
    for path in paths:
        dt=None
        with path.open(errors="replace") as f:
            for line in f:
                a=re.fullmatch(r"\s*deltaT\s*=\s*([0-9.eE+-]+)\s*",line)
                if a:dt=float(a[1]);continue
                b=re.fullmatch(r"\s*Time\s*=\s*([0-9.eE+-]+)\s*",line)
                if b and dt is not None:
                    rows.append((float(b[1]),dt));dt=None
    assert rows and all(math.isfinite(t) and math.isfinite(d) and d>0 for t,d in rows)
    end=max(t for t,d in rows)
    selected=np.array([d for t,d in rows if end-window<t<=end])
    assert len(selected)>=10
    return dict(end_time=end,window=window,samples=len(selected),median_dt=float(np.median(selected)),
                max_dt=float(selected.max()),min_dt=float(selected.min()))

def run(root,out,baseline,raw,source_run):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    a=gs.read(baseline);j0=a["job"]
    assert a["schema"]=="ipb-kg1976-case-v1" and j0["case"]==CASE and j0["reference"]==kg.REF["air-47000"]
    assert j0["openfoam_version"]=="2512" and j0["max_delta_t"]==.05
    before=read_steps(raw)
    assert math.isclose(before["end_time"],a["snapshots"][-1]["time_freefall"],abs_tol=1e-6)
    j=kg.setup(root,CASE)
    # Geometry and all solver settings apart from time controls are unchanged.
    for key in ("cells","Ra","Pr","normalized_radii","angular_intervals","radial_intervals","scheme","reference"):
        assert j[key]==j0[key]
    j["max_delta_t"]=LIMIT_DT;j["max_Courant"]=LIMIT_CO;gs.dump(root/"job.json",j)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (120,240,360,480):
        of.control(root,end,LIMIT_DT)
        p=root/"system/controlDict";s=p.read_text();assert s.count("maxCo 0.25;")==1
        of.put(p,s.replace("maxCo 0.25;","maxCo 0.125;"))
        of.command(root,[of.SOLVER],f"solve-{end}.log")
        ts=of.time_dirs(root);assert ts and abs(ts[-1][0]-end)<1e-6
        hist,checks,T,U=kg.assess(root,j)
        if checks["kg_steady_screen_passed"]:break
    after=read_steps(root)
    assert math.isclose(after["end_time"],hist[-1]["time_freefall"],abs_tol=1e-6)
    native=topology.native_check(root,j,hist[-1])
    hot=hist[-1]["hot_flux"]/kg.CONDUCTION;cold=hist[-1]["cold_flux"]/kg.CONDUCTION
    change=abs((hot+cold)/2/a["keq_mean"]-1)
    step_ratio=after["median_dt"]/before["median_dt"]
    ref_error=kg.reference_error(j["reference"],hot,cold)
    reference_passed=checks["kg_steady_screen_passed"] and native["passed"] and ref_error<kg.EXPERIMENT_TOL
    passed=bool(a["reference_passed"] and reference_passed and step_ratio<=.8 and change<kg.TIME_TOL)
    result=dict(schema="ipb-kg1976-time-check-v1",baseline_run_id=source_run,baseline_case=CASE,
        baseline_steps=before,refined_steps=after,median_step_ratio=step_ratio,relative_heat_transfer_change=change,
        reference_relative_error=ref_error,reference_passed=reference_passed,passed=passed,
        job=j,snapshots=hist,checks=checks,native_wall_gradient=native,keq_hot=hot,keq_cold=cold)
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    lines=["# Actual time-step refinement for KG 1976 Ra=47000","",
           f"Baseline run {source_run}; maxCo 0.25 → 0.125, maxDeltaT 0.05 → 0.025.",
           f"Actual median dt, last 20 free-fall units: {before['median_dt']:.8g} → {after['median_dt']:.8g}. Ratio {step_ratio:.6g}.",
           f"Mean heat-transfer ratio: {a['keq_mean']:.8g} → {(hot+cold)/2:.8g}. Relative change {100*change:.6g}%.",
           f"Reference error {100*ref_error:.6g}%. Pass: {passed}.",
           "The pass requires actual median step reduction by at least 20%, agreement within 1%, and both reference screens.",
           "A successful cap-only comparison from the first series is not sufficient evidence of temporal refinement."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--baseline",type=Path,required=True);p.add_argument("--raw",type=Path,required=True);p.add_argument("--source-run",type=int,required=True);a=p.parse_args()
    run(a.root,a.out,a.baseline,a.raw,a.source_run)
