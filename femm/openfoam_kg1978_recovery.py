#!/usr/bin/env python3
"""Recover explicitly pinned KG1978 checkpoints from a cancelled attempt.

The exception is confined to these research inputs. The normal successful
publication/attempt guards are not changed. Fine restarts at the last
completed, native-gradient-checked stage (40), never at a partial write.
Medium extends its successful case from 60 to 120. Retain common 50–60
comparison and sample-based energy/heat-flow diagnostics; no acceptance.
"""
from __future__ import annotations
import argparse
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg1978_similarity as kg
import openfoam_topology_study as topo
import openfoam_kg_time_check as steps
import openfoam_kg_stationary_time as temporal
import workflow_artifacts as wa

REPO="trashchenkov/ipb-studio"
RUN=48731010084
ATTEMPT=1
SHA="a0e7105a5d243ddf118ec26f84ea19f87e5f8d13"
WORKFLOW="IPB KG1978 high-Rayleigh similarity pilot"
PINS={
 "fine":("kg1978-raw-fine-1",16497112992,"sha256:f2c733c61ca2777e6368bfedde4d857cceea96ba336e7b2495863c0ea1d724e4"),
 "medium":("kg1978-raw-medium-1",16494193553,"sha256:ed409449762159407a76eeba0b7d448e2f14d08a68b5cbccc406c1c7e0cfbebe"),
 "medium-report":("kg1978-report-medium-1",16493409731,"sha256:3b3acb470902cf31a137f30f9927e221984ec4c4eec58ccc37ef6ddf2512d66f"),
}
CASES={"fine":(40.,(60.,),149800213191,"cancelled"),
       "medium":(60.,(80.,100.,120.),149800213208,"success")}
FINE_LOGGED={20.:(6.859621742961202,7.947232544022608),
             40.:(6.82726023107005,8.748290094181236)}


def require(condition,message):
    if not condition:raise ValueError(message)


def exact_source(repo,case):
    require(repo==REPO and case in CASES,"Wrong research source")
    source=wa.fetch_run(repo,RUN,ATTEMPT)
    current=wa.fetch_run(repo,RUN)
    for r in (source,current):
        require(r["id"]==RUN and r["run_attempt"]==ATTEMPT and r["head_sha"]==SHA
            and r["name"]==WORKFLOW and r["path"]==".github/workflows/kg1978-similarity.yml"
            and r["head_branch"]=="main" and r["head_repository"]["full_name"]==repo
            and r["status"]=="completed" and r["conclusion"]=="cancelled" and r["event"]=="push",
            "Source cancellation/identity no longer matches pinned attempt")
    expected=CASES[case]
    jobs=wa.api_json(repo,f"actions/runs/{RUN}/attempts/{ATTEMPT}/jobs?per_page=100")["jobs"]
    matches=[j for j in jobs if j["id"]==expected[2] and j["name"]==f"solve ({case})"]
    require(len(matches)==1 and matches[0]["status"]=="completed" and matches[0]["conclusion"]==expected[3],
            "Unexpected producer job outcome")
    job=matches[0]
    require(any(s["name"]=="Run actions/upload-artifact@v4" and s["conclusion"]=="success" for s in job["steps"]),
            "Producer did not finish upload")
    return source,job


def retrieve(repo,source,pin,dest):
    name,aid,digest=pin
    found=[a for a in wa.list_artifacts(repo,RUN) if a["id"]==aid or a["name"]==name]
    require(len(found)==1,"Ambiguous research checkpoint")
    a=found[0];r=a["workflow_run"]
    require(a["id"]==aid and a["name"]==name and a["digest"]==digest and a["expired"] is False
        and r["id"]==RUN and r["head_sha"]==SHA and r["head_branch"]=="main"
        and r["head_repository_id"]==source["head_repository"]["id"],"Immutable checkpoint mismatch")
    require(wa.timestamp(source["run_started_at"])<wa.timestamp(a["created_at"])<=wa.timestamp(source["updated_at"]),
            "Checkpoint outside exact attempt window")
    with tempfile.TemporaryDirectory() as d:
        archive=Path(d)/"artifact.zip"
        with archive.open("wb") as f:
            subprocess.run(["gh","api",f"repos/{repo}/actions/artifacts/{aid}/zip"],check=True,stdout=f)
        wa.extract_checked(archive,dest,digest)
    return dict(id=aid,name=name,digest=digest,run_id=RUN,run_attempt=ATTEMPT,source_commit_sha=SHA,
                source_conclusion="cancelled",created_at=a["created_at"])


def verify_static(raw,reference,case):
    # Generate an independent setup with the original model and exact
    # solver controls; never initialize a recovered flow with these fields.
    expected=kg.setup(reference,case)
    job=gs.read(raw/"job.json")
    require(job==expected,"Archived job differs from original preparation")
    a,b=kg.hashes(raw,True),kg.hashes(reference,True)
    require(set(a)==set(b),"Static file set mismatch")
    for p in a:
        if p!="mesh.npz":require(a[p]==b[p],"Static input mismatch: "+p)
    with np.load(raw/"mesh.npz",allow_pickle=False) as x,np.load(reference/"mesh.npz",allow_pickle=False) as y:
        require(set(x.files)==set(y.files),"Mesh arrays mismatch")
        for key in x.files:np.testing.assert_array_equal(x[key],y[key])
    return job,a


def complete_times(raw,end):
    times=[(t,p) for t,p in of.time_dirs(raw) if t<=end+1e-8]
    require(len(times)==round(end/kg.INTERVAL),"Incomplete pre-cancellation trajectory")
    for i,(t,p) in enumerate(times,1):
        require(math.isclose(t,i*kg.INTERVAL,abs_tol=1e-8) and p.name==format(t,"g"),
                "Unexpected or noncanonical saved time")
        require(all((p/name).is_file() for name in ("T","U","p_rgh","uniform/time")),
                "Incomplete saved field at "+p.name)
    return times


def saved_native(root,j,t,folder,h):
    p=folder/"grad(T)"
    require(p.is_file(),"Completed stage lacks native gradient")
    flux=topo.native_flux_from_gradient(root,j,of.strip(p.read_text()))
    residual=max(abs(flux[k]-h[k+"_flux"])/max(abs(h[k+"_flux"]),1e-12) for k in ("hot","cold"))
    require(residual<1e-5,"Native gradient replay mismatch")
    return dict(time_freefall=t,flux=flux,max_relative_difference=residual,passed=True)


def verify_history(raw,j,end,case,report=None):
    rows=[];native=[];last=None
    for t,p in complete_times(raw,end):
        h,T,U=kg.sample(raw,j,t,p)
        # Gauge pressure, not ideal-gas absolute pressure.
        of.parse_value(of.strip((p/"p_rgh").read_text()),"internalField",j["cells"],1)
        require(-.005<=h["temperature_min"]<=h["temperature_max"]<=1.005,"Unbounded checkpoint")
        rows.append(h);last=(T,U)
        if t%20==0:
            log=raw/f"solve-{t:g}.log"
            require(log.is_file() and re.search(r"(?m)^End\s*$",log.read_text()),"Source stage did not finish")
            native.append(saved_native(raw,j,t,p,h))
            if case=="fine":
                np.testing.assert_allclose([h["keq_hot"],h["keq_cold"]],FINE_LOGGED[t],rtol=1e-10,atol=1e-10)
    if report is not None:
        r=gs.read(report/"result.json")
        require(r["job"]==j and r["schema"]=="ipb-kg1978-similarity-diagnostic-v1"
                and r["stationary_confirmed"] is r["validation_passed"] is False,"Wrong medium report")
        require(r["static_sha256"]==kg.hashes(raw,True) and r["saved_sha256"]==kg.hashes(raw),"Medium manifest")
        require(len(r["snapshots"])==len(rows),"Medium history length")
        for a,b in zip(r["snapshots"],rows):
            require(set(a)==set(b),"Medium snapshot keys")
            for key in a:require(math.isclose(a[key],b[key],rel_tol=1e-11,abs_tol=1e-10),"Medium snapshot value")
        with np.load(report/"field.npz",allow_pickle=False) as f:
            np.testing.assert_array_equal(last[0],f["theta"])
            np.testing.assert_array_equal(last[1],f["U"])
    return rows,native


def copy_completed(raw,dest,end):
    dest.mkdir(parents=True,exist_ok=False)
    for d in ("constant","system","0"):shutil.copytree(raw/d,dest/d)
    for name in ("job.json","mesh.npz"):shutil.copyfile(raw/name,dest/name)
    for t,p in complete_times(raw,end):shutil.copytree(p,dest/p.name)
    for t in range(20,round(end)+1,20):
        p=raw/f"solve-{t}.log";shutil.copyfile(p,dest/p.name)
    require(kg.hashes(dest,True)==kg.hashes(raw,True),"Static copy changed")
    copied=kg.hashes(dest)
    original={k:v for k,v in kg.hashes(raw).items() if float(k.split("/",1)[0])<=end+1e-8}
    require(copied==original,"Completed field bytes changed")
    return copied


def control(root,end,dt):
    # Exact original time settings, except for the new end time.
    kg.control(root,60.,dt)
    p=root/"system/controlDict";s=p.read_text()
    s,n=re.subn(r"(?m)^endTime\s+[^;]+;",f"endTime {end:g};",s)
    require(n==1,"Ambiguous end time")
    of.put(p,s)


def window(root,j,rows,lo,hi):
    selected=[r for r in rows if lo-1e-8<=r["time_freefall"]<=hi+1e-8]
    t=np.array([r["time_freefall"] for r in selected])
    require(len(t)==round((hi-lo)/kg.INTERVAL)+1 and abs(t[0]-lo)<1e-8 and abs(t[-1]-hi)<1e-8,
            "Incomplete window")
    def mean(v):return float(np.trapezoid(v,t)/(hi-lo))
    values={}
    for key in ("keq_hot","keq_cold","mean_theta","velocity_rms"):
        v=np.array([r[key] for r in selected]);m=mean(v)
        values[key]=dict(mean=m,std=math.sqrt(max(0.,mean((v-m)**2))),min=float(v.min()),max=float(v.max()))
    # In the constant-property Boussinesq temperature equation, advection
    # has no net boundary contribution. Integrate the sampled diffusive
    # wall gradients and compare to the change in integral(theta dA).
    q=np.array([r["hot_flux"]-r["cold_flux"] for r in selected])
    through=np.array([abs(r["hot_flux"])+abs(r["cold_flux"]) for r in selected])
    alpha=j["alpha_virtual_m2_s"]
    storage=selected[-1]["temperature_integral"]-selected[0]["temperature_integral"]
    integral=alpha*float(np.trapezoid(q,t));scale=alpha*float(np.trapezoid(through,t))
    require(scale>0,"Zero thermal throughput")
    hot,cold=values["keq_hot"]["mean"],values["keq_cold"]["mean"]
    # Actual per-snapshot local profiles, then temporal trapezoidal mean.
    profiles={}
    available=dict(of.time_dirs(root))
    for patch in ("hot","cold"):
        p=[]
        for tt in t:
            _,T,_=kg.sample(root,j,float(tt),available[float(tt)])
            p.append(kg.local_profiles(root,j,T)[patch]["mirror_mean_keq"])
        profiles[patch]=(np.trapezoid(np.asarray(p),t,axis=0)/(hi-lo)).tolist()
    return dict(start=lo,end=hi,values=values,balance_relative=abs(hot-cold)/max(hot,cold),
                sampled_energy=dict(storage_theta_area=storage,integrated_boundary_theta_area=integral,
                    residual_relative_to_throughput=abs(storage-integral)/scale,
                    throughput_theta_area=scale),
                angle_deg=list(range(0,181,10)),mean_local_keq=profiles)


def run(repo,case,root,out):
    require(os.environ.get("IPB_OPENFOAM_VERSION")=="2512","Wrong runtime")
    root.mkdir(parents=True,exist_ok=False)
    source,producer=exact_source(repo,case)
    end0,endpoints,_,_=CASES[case]
    raw=root/"source";receipts=[retrieve(repo,source,PINS[case],raw)]
    report=None
    if case=="medium":
        report=root/"source-report";receipts.append(retrieve(repo,source,PINS["medium-report"],report))
    j,static=verify_static(raw,root/"reference",case)
    initial_hash=kg.hashes(raw)
    old,native=verify_history(raw,j,end0,case,report)
    dest=root/"case";saved=copy_completed(raw,dest,end0)
    print(case,"recovered",end0,"discarded post-stage times",[t for t,_ in of.time_dirs(raw) if t>end0],flush=True)
    stages=[]
    for end in endpoints:
        control(dest,end,j["max_delta_t"])
        of.command(dest,[of.SOLVER],f"solve-{end:g}.log")
        require(static==kg.hashes(dest,True) and all(temporal.file_hash(dest/p)==v for p,v in saved.items()),
                "Previous checkpoint changed")
        times=complete_times(dest,end)
        require(len(times)==len(of.time_dirs(dest)),"Unexpected solver time")
        h,T,U=kg.sample(dest,j,*times[-1])
        n=topo.native_check(dest,j,h);require(n["passed"],"Native gradient did not agree")
        actual=steps.read_steps(dest,window=20.)
        require(math.isclose(actual["end_time"],end,abs_tol=1e-7),"Wrong actual end time")
        stages.append(dict(end_freefall=end,snapshot=h,native_gradient=n,actual_steps=actual))
        saved=kg.hashes(dest)
        print(case,end,h["keq_hot"],h["keq_cold"],flush=True)
    rows=[kg.sample(dest,j,t,p)[0] for t,p in of.time_dirs(dest)]
    common=window(dest,j,rows,50.,60.)
    last_end=endpoints[-1]
    last=[window(dest,j,rows,last_end-20,last_end-10),window(dest,j,rows,last_end-10,last_end)]
    # Preserve the original diagnostic window criteria, independently of
    # the new sampled energy residual. No claim of stationary validation.
    a,b=[v["values"] for v in last]
    drift={key:abs(a[key]["mean"]-b[key]["mean"])/max(abs(a[key]["mean"]),abs(b[key]["mean"]),1e-12)
           for key in ("keq_hot","keq_cold","velocity_rms")}
    drift["mean_theta_absolute"]=abs(a["mean_theta"]["mean"]-b["mean_theta"]["mean"])
    checks=dict(wall_balance=all(w["balance_relative"]<.01 for w in last),
        heat_drift=max(drift["keq_hot"],drift["keq_cold"])<.01,
        velocity_drift=drift["velocity_rms"]<.02,temperature_drift=drift["mean_theta_absolute"]<.005,
        bounded_temperature=all(-.005<=r["temperature_min"]<=r["temperature_max"]<=1.005 for r in rows),
        native_gradient=all(s["native_gradient"]["passed"] for s in stages),
        sampled_energy=all(w["sampled_energy"]["residual_relative_to_throughput"]<.01 for w in last))
    require(initial_hash==kg.hashes(raw) and static==kg.hashes(raw,True),"Original archive changed")
    exact_source(repo,case)
    out.mkdir(parents=True,exist_ok=False)
    result=dict(schema="ipb-kg1978-recovered-history-v1",case=case,job=j,source_artifacts=receipts,
        producer_job_id=producer["id"],producer_conclusion=producer["conclusion"],recovered_end=end0,
        discarded_later_times=[t for t,_ in of.time_dirs(raw) if t>end0],source_native=native,stages=stages,
        snapshots=rows,common_window=common,last_windows=last,drift=drift,checks=checks,
        finite_window_screen_passed=all(checks.values()),static_sha256=static,saved_sha256=saved,
        stationary_confirmed=False,validation_passed=False)
    gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    print(case,"window",last[-1]["values"],"balance",last[-1]["balance_relative"],"checks",checks,flush=True)


def summary(root,out):
    results=[gs.read(root/case/"result.json") for case in CASES]
    require(all(r["schema"]=="ipb-kg1978-recovered-history-v1" and r["stationary_confirmed"] is r["validation_passed"] is False for r in results),"Wrong reports")
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",dict(schema="ipb-kg1978-recovered-summary-v1",cases=results,
        comparison_kind="combined space/time sensitivity in common 50–60 window",stationary_confirmed=False,validation_passed=False))
    lines=["# KG1978: recovered checkpoints and extended history","",
           "| Grid | Window | Mean hot keq | Mean cold keq | Balance % | Sampled energy residual % |",
           "|---|---|---:|---:|---:|---:|"]
    for r in results:
        for w in (r["common_window"],r["last_windows"][-1]):
            lines.append(f"| {r['case']} | {w['start']:g}–{w['end']:g} | {w['values']['keq_hot']['mean']:.7g} | {w['values']['keq_cold']['mean']:.7g} | {100*w['balance_relative']:.6g} | {100*w['sampled_energy']['residual_relative_to_throughput']:.6g} |")
    lines+=["","Only completed original stages are reused. No stationary or experimental acceptance."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summary"));p.add_argument("--repo");p.add_argument("--case",choices=CASES)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.case:p.error("repo and case required")
        run(a.repo,a.case,a.root,a.out)
    else:summary(a.root,a.out)
