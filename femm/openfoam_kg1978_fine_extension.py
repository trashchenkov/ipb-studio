#!/usr/bin/env python3
"""Continue the exact successful fine KG1978 trajectory to t*=240."""
from __future__ import annotations
import argparse
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import numpy as np
import geometry_study as gs
import workflow_artifacts as wa
import openfoam_kg1978_pinned_summary as pins
import openfoam_kg1978_long_history as hist
import openfoam_kg1978_similarity as kg
import openfoam_kg1978_recovery as recovery
import openfoam_gap_study as of
import openfoam_topology_study as topo
import openfoam_kg_time_check as steps
import openfoam_kg_stationary_time as temporal
import openfoam_ipb_dimensional_continuation as cont

START=120.
ENDS=(140.,160.,180.,200.,220.,240.)
RAW=("kg1978-long-history-raw-fine-1",16506014543,
     "ca54720dccd9fdb9348d4406d969bbdbb4ac396d9571cfb712f0539c1ab60ff9")
require=hist.require

def fetch_raw(repo,dest):
    source,jid,*_=pins.PINS["fine"];rid=source[0]
    run=wa.fetch_run(repo,rid,1)
    pins.check_source(run,repo,source);pins.check_source(wa.fetch_run(repo,rid),repo,source)
    pins.check_producer(wa.api_json(repo,f"actions/runs/{rid}/attempts/1/jobs?per_page=100")["jobs"],"fine",jid)
    name,aid,digest=RAW
    a=pins.check_artifact(wa.list_artifacts(repo,rid),run,name,aid,digest)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"raw.zip"
        with p.open("wb") as f:subprocess.run(["gh","api",f"repos/{repo}/actions/artifacts/{aid}/zip"],stdout=f,check=True)
        wa.extract_checked(p,dest,a["digest"])
    pins.check_source(wa.fetch_run(repo,rid),repo,source)
    return dict(run_id=rid,run_attempt=1,source_commit_sha=source[1],producer_job_id=jid,
        source_conclusion=source[4],producer_conclusion="success",id=aid,name=name,digest=a["digest"],created_at=a["created_at"])

def verify(raw,report,reference):
    r=gs.read(report/"result.json")
    j=gs.read(raw/"job.json")
    require(j==kg.setup(reference,"fine")==r["job"],"Wrong fine setup")
    require(r["case"]=="fine" and r["step_factor"]==1. and r["stationary_confirmed"] is r["validation_passed"] is False,
        "Wrong source report")
    static=kg.hashes(raw,True);saved=kg.hashes(raw);rebuilt=kg.hashes(reference,True)
    require(static==r["static_sha256"] and saved==r["saved_sha256"],"Source bytes differ")
    require(static.keys()==rebuilt.keys() and all(static[k]==rebuilt[k] for k in static if k!="mesh.npz"),"Static replay mismatch")
    with np.load(raw/"mesh.npz",allow_pickle=False) as a,np.load(reference/"mesh.npz",allow_pickle=False) as b:
        require(set(a.files)==set(b.files),"Mesh keys differ")
        errors={k:hist.mesh_replay(a[k],b[k]) for k in a.files}
    times=recovery.complete_times(raw,START)
    require(len(times)==len(of.time_dirs(raw))==len(r["snapshots"]),"Incomplete saved history")
    rows=[]
    for (t,p),old in zip(times,r["snapshots"]):
        h,T,U=kg.sample(raw,j,t,p);cont.close(h,old);rows.append(h)
        require(np.isfinite(of.parse_value(of.strip((p/"p_rgh").read_text()),"internalField",j["cells"],1)).all(),"Invalid pressure")
        if t%20==0:
            require(re.search(r"(?m)^End\s*$",(raw/f"solve-{t:g}.log").read_text()) is not None,"Incomplete stage")
            recovery.saved_native(raw,j,t,p,h)
    with np.load(report/"field.npz",allow_pickle=False) as f:
        np.testing.assert_array_equal(T,f["theta"]);np.testing.assert_array_equal(U,f["U"])
    for w in r["common_windows"]+r["final_windows"]:
        cont.close(recovery.window(raw,j,rows,w["start"],w["end"]),w)
    return j,static,saved,errors

def run(repo,root,out):
    require(os.environ.get("IPB_OPENFOAM_VERSION")=="2512","Wrong runtime")
    root.mkdir(parents=True,exist_ok=False)
    raw,report,medium=root/"source",root/"source-report",root/"medium-report"
    receipts=[pins.retrieve(repo,"fine",report),fetch_raw(repo,raw),pins.retrieve(repo,"medium",medium)]
    j,static,before,errors=verify(raw,report,root/"reference")
    dest=root/"case";saved=recovery.copy_completed(raw,dest,START);stages=[]
    for end in ENDS:
        controls=hist.control(dest,end,j,1.)
        of.command(dest,[of.SOLVER],f"solve-{end:g}.log")
        require(static==kg.hashes(dest,True) and all(temporal.file_hash(dest/p)==v for p,v in saved.items()),"Prior bytes changed")
        times=recovery.complete_times(dest,end)
        require(len(times)==len(of.time_dirs(dest)),"Unexpected time folders")
        h,T,U=kg.sample(dest,j,*times[-1])
        native=topo.native_check(dest,j,h);require(native["passed"],"Native gradient mismatch")
        actual=steps.read_steps(dest,window=20.)
        require(math.isclose(actual["end_time"],end,abs_tol=1e-7) and actual["max_dt"]<=controls["max_delta_t"]*(1+1e-6),"Time control failed")
        stages.append(dict(end_freefall=end,controls=controls,snapshot=h,native_gradient=native,actual_steps=actual))
        saved=kg.hashes(dest)
        print("fine",end,h["keq_hot"],h["keq_cold"],actual["median_dt"],flush=True)
    rows=[kg.sample(dest,j,t,p)[0] for t,p in of.time_dirs(dest)]
    windows=[recovery.window(dest,j,rows,lo,lo+10) for lo in (220.,230.)]
    screen=hist.diagnostic(rows,windows,[s["native_gradient"]["passed"] for s in stages])
    m=gs.read(medium/"result.json")
    require([(w["start"],w["end"]) for w in m["final_windows"]]==[(220.,230.),(230.,240.)],"Wrong comparison windows")
    comparisons=[dict(start=a["start"],end=a["end"],changes=hist.drift(a,b)) for a,b in zip(m["final_windows"],windows)]
    require(before==kg.hashes(raw) and static==kg.hashes(raw,True),"Source modified")
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-kg1978-fine-extension-v1",job=j,source_artifacts=receipts,
        source_end=START,source_checkpoint_hashes=before,independent_mesh_replay_max_abs=errors,step_factor=1.,
        stages=stages,snapshots=rows,final_windows=windows,diagnostic=screen,medium_final_windows=m["final_windows"],
        common_window_changes=comparisons,static_sha256=static,saved_sha256=saved,stationary_confirmed=False,validation_passed=False))
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    lines=["# KG1978 fine extension to 240","","| Mesh | Window | Hot | Cold | Balance % |","|---|---|---:|---:|---:|"]
    for name,ws in (("medium",m["final_windows"]),("fine",windows)):
        for w in ws:lines.append(f"| {name} | {w['start']:g}–{w['end']:g} | {w['values']['keq_hot']['mean']:.7g} | {w['values']['keq_cold']['mean']:.7g} | {100*w['balance_relative']:.6g} |")
    lines+=["",f"Fine diagnostic: {screen}",f"Common window changes: {comparisons}",
        "Combined space/time comparison, not GCI or physical validation. No accepted coefficient."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True);p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();run(a.repo,a.root,a.out)
