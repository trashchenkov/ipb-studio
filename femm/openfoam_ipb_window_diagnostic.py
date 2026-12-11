#!/usr/bin/env python3
"""Bounded, fixed-wall IPB gap-flow continuation to t*=30.

The actual four checkpoints at t*=3 are immutable. Extend their branches
without changing wall temperatures, geometry, gravity, material properties or
time-step limits. Assess finite-window heat and flow statistics, NOT a proven
stationary coefficient, grid convergence or high-Rayleigh physical validity.
"""
from __future__ import annotations
import argparse
import math
import os
from pathlib import Path
import re
import shutil

import numpy as np
import geometry_study as gs
import cfd_wall_transfer as transfer
import cfd_feedback_cycle as feedback
import openfoam_ipb_dimensional_startup as start
import openfoam_ipb_dimensional_continuation as cont
import openfoam_gap_study as of
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_time_check as timecheck
import openfoam_kg_stationary_time as temporal

SOURCE_RUN=48625623913
SOURCE_SHA="f6b0798b9875126ac331b8dfec0ea6e37b8e0693"
PINS={
    "circular-bridge":(
        ("ipb-continuation-raw-circular-bridge-1",16444617831,"8e306ffe89d3bcec2d168a60fc3b9dc231c5ef58f20072f65f338bd14568f048"),
        ("ipb-continuation-report-circular-bridge-1",16443958027,"892361d8ec9152f881d3e4340af2217091ad424013d4424f5b7014eddc04e8d6")),
    "circular-physical":transfer.PINS["circular"][:2],
    "angles-bridge":(
        ("ipb-continuation-raw-angles-bridge-1",16443148856,"482204082edb6a7eb6ab605a52f04520166b039f0353ab2cb66c70c4819c533e"),
        ("ipb-continuation-report-angles-bridge-1",16442664634,"c05835891e9ec75da3e097887b5e1da8fcc34d70b5228a69d8faea28277ac01d")),
    "angles-physical":transfer.PINS["four_angles"][:2],
}
START=3.
ENDPOINTS=(10.,20.,30.)
INTERVAL=.5
WINDOWS=((15.,20.),(20.,25.),(25.,30.))
# Predeclared diagnostic tolerances, not certification tolerances.
TOL=dict(wall_mean_balance=.01,energy_residual=.01,heat_mean_drift=.01,
         temperature_drift_over_deltaT=.005,velocity_rms_drift=.02,
         mass=.001,low_mach=.01,native_owner_flux=1e-5)
require=feedback.require


def replay(repo,case,root):
    raw=root/"source";report=root/"source-report"
    a,b=PINS[case]
    receipts=[transfer.pinned(repo,SOURCE_RUN,SOURCE_SHA,"IPB bounded dimensional gap continuation",a,raw),
              transfer.pinned(repo,SOURCE_RUN,SOURCE_SHA,"IPB bounded dimensional gap continuation",b,report)]
    job=gs.read(raw/"job.json");data=gs.read(report/"result.json")
    require(job==data["job"] and job["case"]==case and data["schema"]=="ipb-dimensional-gap-continuation-v1",
            "Wrong source checkpoint")
    require(data["transient_screen_passed"] and not data["stationary_confirmed"] and not data["coefficient_accepted"],
            "Unexpected source diagnostic status")
    require(job["openfoam_version"]=="2512" and job["transport"]=="sutherland","Wrong solver model")
    for key,value in start.parameters(case).items():cont.close(job[key],value)
    require(start.static_hashes(raw)==data["static_sha256"] and
            start.all_saved_hashes(raw)==data["saved_sha256"],"Source manifest mismatch")
    t,folder=cont.at(raw,job,START)
    h,fields=start.snapshot(raw,job,t,folder)
    for k,v in h.items():cont.close(v,data["snapshots"][-1][k])
    with np.load(report/"field.npz",allow_pickle=False) as saved:
        require(set(saved.files)==set(fields),"Source field keys")
        for k,v in fields.items():np.testing.assert_array_equal(saved[k],v)
    wall=gs.read(report/"wall-flux.json")
    require(wall["case"]==case and wall["time_freefall"]==START and not wall["coefficient_accepted"],"Wrong wall export")
    cont.close(cont.face_rows(raw,job,folder),wall["faces"])
    return raw,job,folder,fields,data,receipts


def configure(root,job,end):
    require(end in ENDPOINTS,"Unknown end time")
    path=root/"system/controlDict";text=path.read_text()
    unit=job["conditions"]["freefall_time_s"]
    for key,val in (("endTime",end*unit),("writeInterval",INTERVAL*unit)):
        text,n=re.subn(r"(?m)^(\s*"+key+r"\s+)[^;]+;",lambda m:m[1]+of.number(val)+";",text)
        require(n==1,"Ambiguous time control: "+key)
    of.put(path,text)
    return restart.preserve_pressure(root,job)


def stats_row(root,job,t,folder,area,centers):
    h,fields=start.snapshot(root,job,t,folder)
    rho=fields["p_Pa"]/(prop.R*fields["T_K"])
    mass=float(np.dot(area,rho))
    velocity_rms=math.sqrt(float(np.dot(area*rho,np.sum(fields["U_m_s"]**2,axis=1))/mass))
    h.update(cont.gas_energy(area,centers,fields,job["g_m_s2"]))
    h["mass_weighted_mean_temperature_K"]=float(np.dot(area*rho,fields["T_K"])/mass)
    h["mass_weighted_velocity_rms_m_s"]=velocity_rms
    return h,fields


def window(rows,lo,hi,deltaT):
    selected=[r for r in rows if lo-1e-7<=r["time_freefall"]<=hi+1e-7]
    require(len(selected)==round((hi-lo)/INTERVAL)+1,"Incomplete averaging window")
    t=np.array([r["time_freefall"] for r in selected])
    require(np.all(np.diff(t)>0) and abs(t[0]-lo)<1e-7 and abs(t[-1]-hi)<1e-7,"Wrong averaging times")
    length=t[-1]-t[0]
    def mean(values):return float(np.trapezoid(values,t)/length)
    fields={}
    for key in ("hot_W_per_m","cold_W_per_m","mass_weighted_mean_temperature_K","mass_weighted_velocity_rms_m_s"):
        v=np.array([r[key] for r in selected]);m=mean(v)
        fields[key]=dict(mean=m,std=math.sqrt(max(0.,mean((v-m)**2))),min=float(v.min()),max=float(v.max()))
    hot,cold=(fields[k]["mean"] for k in ("hot_W_per_m","cold_W_per_m"))
    imbalance=abs(hot-cold)/max(abs(hot),abs(cold),1e-12)
    energy=cont.energy_balance(selected)
    return dict(start_freefall=lo,end_freefall=hi,samples=len(selected),statistics=fields,
                mean_wall_imbalance_relative=imbalance,energy_balance=energy,
                within_window_temperature_span_over_deltaT=(
                    fields["mass_weighted_mean_temperature_K"]["max"]-
                    fields["mass_weighted_mean_temperature_K"]["min"])/deltaT)


def screen(rows,job,native):
    c=job["conditions"];dt=c["delta_T_K"]
    windows=[window(rows,a,b,dt) for a,b in WINDOWS]
    drifts=[]
    for a,b in zip(windows,windows[1:]):
        p,q=a["statistics"],b["statistics"]
        def rel(key):return abs(q[key]["mean"]-p[key]["mean"])/max(abs(q[key]["mean"]),abs(p[key]["mean"]),1e-12)
        drifts.append(dict(from_end=a["end_freefall"],to_end=b["end_freefall"],
            hot_relative=rel("hot_W_per_m"),cold_relative=rel("cold_W_per_m"),
            temperature_over_deltaT=abs(q["mass_weighted_mean_temperature_K"]["mean"]-p["mass_weighted_mean_temperature_K"]["mean"])/dt,
            velocity_rms_relative=rel("mass_weighted_velocity_rms_m_s")))
    checks=dict(
        mean_wall_balance=all(w["mean_wall_imbalance_relative"]<TOL["wall_mean_balance"] for w in windows),
        sampled_energy_balance=all(w["energy_balance"]["relative_to_throughput"]<TOL["energy_residual"] and
            w["energy_balance"]["coarse_quadrature_relative_to_throughput"]<TOL["energy_residual"] for w in windows),
        heat_mean_drift=all(max(v["hot_relative"],v["cold_relative"])<TOL["heat_mean_drift"] for v in drifts),
        temperature_mean_drift=all(v["temperature_over_deltaT"]<TOL["temperature_drift_over_deltaT"] for v in drifts),
        velocity_mean_drift=all(v["velocity_rms_relative"]<TOL["velocity_rms_drift"] for v in drifts),
        mass=max(r["mass_relative_error"] for r in rows)<TOL["mass"],
        low_Mach=max(r["max_Mach"] for r in rows)<TOL["low_mach"],
        bounded_temperature=all(c["Tcold_K"]-.005*dt<=r["temperature_min_K"]<=r["temperature_max_K"]<=c["Thot_K"]+.005*dt for r in rows),
        native_gradient=all(v["passed"] for v in native))
    return dict(windows=windows,window_mean_drifts=drifts,tolerances=TOL,checks=checks,
                finite_window_screen_passed=all(checks.values()),stationary_confirmed=False,
                coefficient_accepted=False)


def run(repo,case,root,out):
    require(os.environ.get("IPB_OPENFOAM_VERSION")=="2512","Wrong runtime")
    root.mkdir(parents=True,exist_ok=False)
    raw,job,folder,source_fields,data,receipts=replay(repo,case,root)
    dest=root/"case"
    restart.copy_case(raw,folder,dest);shutil.copytree(raw/"0",dest/"0")
    first,checkpoint=feedback.canonical_restart_folder(dest,job)
    static=start.static_hashes(dest)
    saved=start.all_saved_hashes(dest)
    require(static==data["static_sha256"],"Static copy changed")
    with np.load(dest/"mesh.npz",allow_pickle=False) as m:
        area,centers=m["cell_area"].copy(),m["cell_centers"].copy()
    old,fields=stats_row(dest,job,float(first.name),first,area,centers)
    for key,v in fields.items():np.testing.assert_array_equal(v,source_fields[key])
    stages=[]
    for end in ENDPOINTS:
        anchor=configure(dest,job,end)
        require(anchor is not None,"Missing pressure anchor")
        of.command(dest,[prop.SOLVER],f"solve-{end:g}.log")
        require(start.static_hashes(dest)==static,"Static fields changed")
        require(all(temporal.file_hash(dest/p)==v for p,v in saved.items()),"Previous checkpoint changed")
        times=of.time_dirs(dest)
        unit=job["conditions"]["freefall_time_s"]
        expected=[START+i*INTERVAL for i in range(round((end-START)/INTERVAL)+1)]
        require(len(times)==len(expected),"Unexpected number of saved times")
        for (t,p),star in zip(times,expected):
            require(math.isclose(t/unit,star,abs_tol=1e-6) and (p/"uniform/time").is_file(),"Missing expected time")
        h,fields=stats_row(dest,job,*times[-1],area,centers)
        native=prop.native_physical(dest,job,h)
        stages.append(dict(end_freefall=end,pressure_anchor=anchor,last_snapshot=h,native_wall_gradient=native,
            actual_steps=timecheck.read_steps(dest,window=(end-START)*unit)))
        saved=start.all_saved_hashes(dest)
        print(f"{case} t*={end:g}: hot {h['hot_W_per_m']:.8g}, cold {h['cold_W_per_m']:.8g} W/m; native {native['passed']}",flush=True)
    rows=[stats_row(dest,job,t,p,area,centers)[0] for t,p in of.time_dirs(dest)]
    diagnostics=screen(rows,job,[s["native_wall_gradient"] for s in stages])
    require(start.all_saved_hashes(raw)==data["saved_sha256"] and start.static_hashes(raw)==data["static_sha256"],
            "Immutable source changed")
    out.mkdir(parents=True,exist_ok=False)
    result=dict(schema="ipb-fixed-wall-window-diagnostic-v1",case=case,job=job,source_artifacts=receipts,
                copied_checkpoint=checkpoint,stages=stages,snapshots=rows,
                diagnostics=diagnostics,static_sha256=static,saved_sha256=saved,
                stationary_confirmed=False,coefficient_accepted=False,
                limitations=["Bounded 2D laminar fixed-temperature calculation, one mesh per geometry",
                    "Window statistics use sampled trapezoidal integration, not every solver step",
                    "Three five-freefall windows do not prove long-time stationarity or independence of initial state",
                    "No grid/time refinement or 3D/turbulence validity at working Rayleigh numbers",
                    "No feedback to metals or FEMM in this experiment"])
    gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",**fields)
    print(f"{case} finite-window diagnostic: {diagnostics['checks']}; stationary not accepted",flush=True)


def summarize(root,out):
    results=[]
    for case in PINS:
        r=gs.read(root/case/"result.json")
        require(r["case"]==case and not r["stationary_confirmed"] and not r["coefficient_accepted"],"Wrong result")
        cont.close(screen(r["snapshots"],r["job"],[s["native_wall_gradient"] for s in r["stages"]]),r["diagnostics"])
        results.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-fixed-wall-window-summary-v1",cases=results,
                                  stationary_confirmed=False,coefficient_accepted=False))
    lines=["# Fixed-wall IPB continuation to t*=30: bounded window diagnostics","",
           "| Case | Mean hot (25–30) W/m | Mean cold W/m | Mean imbalance % | Mean velocity RMS m/s | Finite-window screen |",
           "|---|---:|---:|---:|---:|---|"]
    for r in results:
        d=r["diagnostics"];w=d["windows"][-1];s=w["statistics"]
        lines.append(f"| {r['case']} | {s['hot_W_per_m']['mean']:.7g} | {s['cold_W_per_m']['mean']:.7g} | {100*w['mean_wall_imbalance_relative']:.6g} | {s['mass_weighted_velocity_rms_m_s']['mean']:.7g} | {d['finite_window_screen_passed']} |")
    lines+=["","A passed bounded screen is not proof of stationary heat transfer or accepted coefficients. Check all windows, energy integration, drift and native-gradient diagnostics."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--repo")
    p.add_argument("--case",choices=PINS)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.case:p.error("repo and case required")
        run(a.repo,a.case,a.root,a.out)
    else:summarize(a.root,a.out)
