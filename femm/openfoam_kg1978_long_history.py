#!/usr/bin/env python3
"""Continue successful, pinned KG1978 trajectories and isolate a time-step change."""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
import re
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg1978_similarity as kg
import openfoam_kg1978_recovery as recovery
import openfoam_topology_study as topo
import openfoam_kg_time_check as steps
import openfoam_kg_stationary_time as temporal
import openfoam_ipb_dimensional_continuation as cont
from cfd_wall_transfer import pinned

RUN=48748138345
SHA="2245338fc7a4456fb037521caf502ddddc6cec8e"
WORKFLOW="IPB KG1978 checkpoint recovery and longer medium history"
PINS={
 "medium":(
    ("kg1978-recovery-raw-medium-1",16502321889,"f35f36f4998db5fc46dd5fe8b8bc63c712f8b31cddd4da020f17a92c118f2eab"),
    ("kg1978-recovery-report-medium-1",16502226918,"7c5a5874d12f11e598968b6b88b03bd61596ef9c7ece7875e4fc4399015e35d5")),
 "fine":(
    ("kg1978-recovery-raw-fine-1",16502068143,"567afa66b6fd1e7075b46ea130bb6c3d932316c255065391d00326644bae7637"),
    ("kg1978-recovery-report-fine-1",16501573955,"3e46bfc78f1e89e088d4036ad5e21505610c6e5515bfaa23dab81914dae46f57")),
}
CASES={
 "medium":("medium",120.,(140.,160.,180.,200.,220.,240.),1.),
 "fine":("fine",60.,(80.,100.,120.),1.),
 "medium-half-step":("medium",120.,(140.,),.5),
}
require=recovery.require


def mesh_replay(saved,regenerated):
    require(saved.shape==regenerated.shape and saved.dtype==regenerated.dtype,"Mesh array shape/type mismatch")
    if saved.dtype.kind=="f":
        require(np.isfinite(saved).all() and np.isfinite(regenerated).all(),"Non-finite mesh")
        np.testing.assert_allclose(saved,regenerated,rtol=1e-13,atol=1e-14)
        return float(np.max(np.abs(saved-regenerated))) if saved.size else 0.
    np.testing.assert_array_equal(saved,regenerated)
    return 0.


def verify_source(raw,report,reference,case,end):
    # The source mesh bytes must still match the pinned report manifest.
    # Only independently regenerated floating point arrays may differ by
    # roundoff on a different CPU; connectivity and all other files are exact.
    expected=kg.setup(reference,case)
    j=gs.read(raw/"job.json")
    require(j==expected,"Archived job differs from original preparation")
    static,rebuilt=kg.hashes(raw,True),kg.hashes(reference,True)
    require(set(static)==set(rebuilt),"Static file set mismatch")
    require(all(static[k]==rebuilt[k] for k in static if k!="mesh.npz"),"Regenerated static file mismatch")
    with np.load(raw/"mesh.npz",allow_pickle=False) as a,np.load(reference/"mesh.npz",allow_pickle=False) as b:
        require(set(a.files)==set(b.files),"Mesh arrays mismatch")
        errors={k:mesh_replay(a[k],b[k]) for k in a.files}
    print("Independent mesh replay max absolute differences",errors,flush=True)
    r=gs.read(report/"result.json")
    require(r["schema"]=="ipb-kg1978-recovered-history-v1" and r["case"]==case
        and r["job"]==j and r["stationary_confirmed"] is r["validation_passed"] is False,
        "Wrong previous diagnostic")
    require(r["static_sha256"]==static and r["saved_sha256"]==kg.hashes(raw),
            "Previous manifest mismatch")
    times=recovery.complete_times(raw,end)
    require(len(times)==len(of.time_dirs(raw))==len(r["snapshots"]),"Incomplete trajectory")
    rows=[]
    for (t,p),old in zip(times,r["snapshots"]):
        h,T,U=kg.sample(raw,j,t,p);cont.close(h,old);rows.append(h)
        require(np.isfinite(of.parse_value(of.strip((p/"p_rgh").read_text()),"internalField",j["cells"],1)).all(),
                "Invalid saved pressure")
        if t%20==0:
            require(re.search(r"(?m)^End\s*$",(raw/f"solve-{t:g}.log").read_text()) is not None,
                    "Incomplete previous stage")
            recovery.saved_native(raw,j,t,p,h)
    with np.load(report/"field.npz",allow_pickle=False) as f:
        np.testing.assert_array_equal(T,f["theta"]);np.testing.assert_array_equal(U,f["U"])
    for w in [r["common_window"],*r["last_windows"]]:
        cont.close(recovery.window(raw,j,rows,w["start"],w["end"]),w)
    return j,static,r,errors


def control(root,end,j,factor):
    require(factor in (1.,.5),"Unexpected time-step factor")
    recovery.control(root,end,j["max_delta_t"]*factor)
    p=root/"system/controlDict";s=p.read_text()
    if factor==.5:
        require(s.count("maxCo 0.125;")==1,"Unexpected original Courant limit")
        of.put(p,s.replace("maxCo 0.125;","maxCo 0.0625;"))
    return dict(max_delta_t=j["max_delta_t"]*factor,max_Courant=.125*factor)


def drift(a,b):
    x,y=a["values"],b["values"]
    return {k:abs(x[k]["mean"]-y[k]["mean"])/max(abs(x[k]["mean"]),abs(y[k]["mean"]),1e-12)
            for k in ("keq_hot","keq_cold","velocity_rms")}|{
       "mean_theta_absolute":abs(x["mean_theta"]["mean"]-y["mean_theta"]["mean"])}


def diagnostic(rows,windows,native):
    require(len(windows)>=2,"Need consecutive windows")
    deltas=[drift(a,b) for a,b in zip(windows,windows[1:])]
    checks=dict(wall_balance=all(w["balance_relative"]<.01 for w in windows),
        heat_drift=all(max(d["keq_hot"],d["keq_cold"])<.01 for d in deltas),
        velocity_drift=all(d["velocity_rms"]<.02 for d in deltas),
        temperature_drift=all(d["mean_theta_absolute"]<.005 for d in deltas),
        bounded_temperature=all(-.005<=r["temperature_min"]<=r["temperature_max"]<=1.005 for r in rows),
        native_gradient=all(native),
        sampled_energy=all(w["sampled_energy"]["residual_relative_to_throughput"]<.01 for w in windows))
    return dict(checks=checks,drifts=deltas,finite_window_screen_passed=all(checks.values()),
                stationary_confirmed=False,validation_passed=False)


def run(repo,case,root,out):
    require(os.environ.get("IPB_OPENFOAM_VERSION")=="2512","Wrong runtime")
    shape,start,endpoints,factor=CASES[case]
    root.mkdir(parents=True,exist_ok=False)
    raw,report=root/"source",root/"source-report"
    receipts=[pinned(repo,RUN,SHA,WORKFLOW,pin,dest) for pin,dest in zip(PINS[shape],(raw,report))]
    j,static,old,mesh_errors=verify_source(raw,report,root/"reference",shape,start)
    before=kg.hashes(raw)
    dest=root/"case";saved=recovery.copy_completed(raw,dest,start)
    stages=[]
    for end in endpoints:
        controls=control(dest,end,j,factor)
        of.command(dest,[of.SOLVER],f"solve-{end:g}.log")
        require(static==kg.hashes(dest,True) and all(temporal.file_hash(dest/p)==v for p,v in saved.items()),
                "Prior field or static input changed")
        times=recovery.complete_times(dest,end)
        require(len(times)==len(of.time_dirs(dest)),"Unexpected time directories")
        h,T,U=kg.sample(dest,j,*times[-1])
        native=topo.native_check(dest,j,h)
        require(native["passed"],"Native gradient mismatch")
        actual=steps.read_steps(dest,window=20.)
        require(math.isclose(actual["end_time"],end,abs_tol=1e-7),"Wrong solver end time")
        require(actual["max_dt"]<=controls["max_delta_t"]*(1+1e-6),"Actual step exceeds cap")
        stages.append(dict(end_freefall=end,controls=controls,snapshot=h,native_gradient=native,actual_steps=actual))
        saved=kg.hashes(dest)
        print(case,end,h["keq_hot"],h["keq_cold"],actual["median_dt"],flush=True)
    rows=[kg.sample(dest,j,t,p)[0] for t,p in of.time_dirs(dest)]
    end=endpoints[-1]
    common=[recovery.window(dest,j,rows,lo,lo+10) for lo in (110.,120.,130.) if lo+10<=end]
    final=[recovery.window(dest,j,rows,lo,lo+10) for lo in (end-20,end-10)]
    screen=diagnostic(rows,final,[s["native_gradient"]["passed"] for s in stages])
    require(before==kg.hashes(raw) and static==kg.hashes(raw,True),"Source archive changed")
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-kg1978-long-history-v1",case=case,job=j,source_artifacts=receipts,
        source_end=start,source_checkpoint_hashes=before,independent_mesh_replay_max_abs=mesh_errors,step_factor=factor,stages=stages,
        snapshots=rows,common_windows=common,final_windows=final,diagnostic=screen,
        static_sha256=static,saved_sha256=saved,stationary_confirmed=False,validation_passed=False))
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    print(case,"final",[(w["start"],w["end"],w["balance_relative"]) for w in final],screen,flush=True)


def summary(root,out):
    cases={case:gs.read(root/case/"result.json") for case in CASES}
    require(all(r["schema"]=="ipb-kg1978-long-history-v1" and r["case"]==case and
                r["stationary_confirmed"] is r["validation_passed"] is False
                for case,r in cases.items()),"Unexpected diagnostic")
    def stage(case,t):
        return next(s for s in cases[case]["stages"] if s["end_freefall"]==t)
    def win(case,lo):
        return next(w for w in cases[case]["common_windows"] if w["start"]==lo)
    a,b=cases["medium"],cases["medium-half-step"]
    require(a["source_checkpoint_hashes"]==b["source_checkpoint_hashes"] and a["job"]==b["job"],"Different time-control start")
    normal,half=stage("medium",140.)["actual_steps"],stage("medium-half-step",140.)["actual_steps"]
    ratio=half["median_dt"]/normal["median_dt"]
    time=dict(median_step_ratio=ratio,actual_step_reduced=ratio<.75,
              window_changes=drift(win("medium",130.),win("medium-half-step",130.)))
    # Both meshes have different temporal controls; not an isolated spatial
    # order estimate. The extra medium half-step branch is an independent
    # local-in-time control, not proof of temporal convergence.
    space=drift(win("medium",110.),win("fine",110.))
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-kg1978-long-history-summary-v1",cases=cases,
        common_110_120_changes=space,medium_time_control_130_140=time,
        stationary_confirmed=False,validation_passed=False))
    lines=["# KG1978 extended fixed-wall diagnostics","",
           "| Case | Window | Mean hot | Mean cold | Balance % | Sampled energy % |",
           "|---|---|---:|---:|---:|---:|"]
    for name,r in cases.items():
        for w in r["common_windows"]+r["final_windows"]:
            lines.append(f"| {name} | {w['start']:g}–{w['end']:g} | {w['values']['keq_hot']['mean']:.7g} | {w['values']['keq_cold']['mean']:.7g} | {100*w['balance_relative']:.6g} | {100*w['sampled_energy']['residual_relative_to_throughput']:.6g} |")
    lines+=["",f"Medium actual median step ratio: {ratio:.6g}; reduced: {time['actual_step_reduced']}",
             f"Time-control window changes: {time['window_changes']}",
             f"Combined space/time changes at 110–120: {space}",
             "Bounded 2D similarity diagnostics only; no coefficient or experimental validation accepted."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summary"))
    p.add_argument("--repo");p.add_argument("--case",choices=CASES)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.case:p.error("repo and case required")
        run(a.repo,a.case,a.root,a.out)
    else:summary(a.root,a.out)
