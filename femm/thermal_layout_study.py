#!/usr/bin/env python3
"""Extend the coupled distributed temperature field to triangular phase layouts.

Independent workflow; the verified row solver and archives are not changed.
Both metal shapes and both idealized shell-connection modes are studied.
"""
from __future__ import annotations
import argparse
import copy
import math
from pathlib import Path
import subprocess
import sys
import geometry_study as gs
import thermal_field_study as tf
import coupled_thermal_field_study as ct
import gap_radiation as rad

CASES=tuple((shape,mode) for shape in ("circular","four_angles") for mode in ("bonded","isolated"))
SETTINGS=ct.SETTINGS.copy()
ROW_RUN=47354845145
ROW_SHA="e9b3a3d0539b9bad216cee276b1a0b8e080d144d"

def key(shape,mode):return f"{shape}-triangle-{mode}"

def job_for(shape,mode,used):
    assert (shape,mode) in CASES
    job=gs.make_job(shape,"triangle",mode,2)
    job["solver"].pop("external_probe_points_mm")
    job["solver"].update(heat_field_export=True,heat_air_mesh_mm=35)
    job["materials"]["phase_temperatures_C"]=copy.deepcopy(used)
    job["require_circuit_diagnostics"]=True
    return job

def magnetic(folder,job,femm_exe):
    folder.mkdir(parents=True)
    gs.dump(folder/"job.json",job)
    subprocess.run(["node",str(gs.HERE/"run.js"),"--job",str(folder/"job.json"),
        "--outdir",str(folder),"--femm-exe",femm_exe,"--solver-timeout-minutes","30"],check=True)

def record_step(folder,job,used,previous,ray,iteration):
    data,fields=ct.heat_step(folder,job,used,"surface",ray)
    new=ct.temperatures(data["regions"])
    g=job["geometry"]
    kres=max(abs(ct.conv_k(g,new[p])/data["gap_k_W_mK_by_phase"][p]-1) for p in "ABC")
    row={"iteration":iteration,"input_temperatures_C":copy.deepcopy(used),
         "computed_temperatures_C":new,"temperature_residual_K":ct.differences(used,new),
         "loss_relative_change":ct.loss_change(previous,data["regions"]),
         "gap_k_relative_residual":kres,
         "total_loss_W_per_m":sum(r["mapped_loss_W_per_m"] for r in data["regions"]),**data}
    assert all(v["max_C"]<=200 for v in row["regions"]),"Peak temperature outside study range"
    return row,fields

def run_case(root,shape,mode,femm_exe):
    import numpy as np
    assert not root.exists(),"Use fresh run directory"
    root.mkdir(parents=True)
    used=ct.initial_temperatures();history=[];previous=None
    ray=rad.trace(job_for(shape,mode,used)["geometry"]) if shape=="four_angles" else None
    for n in range(1,SETTINGS["max_iterations"]+1):
        job=job_for(shape,mode,used)
        folder=root/"iterations"/f"{n:03d}"
        magnetic(folder,job,femm_exe)
        a,fields=record_step(folder,job,used,previous,ray,n)
        history.append(a)
        gs.dump(root/"history.json",{"schema":"ipb-triangle-thermal-history-v1","case":key(shape,mode),"history":history,"converged":ct.converged(a)})
        print(f"{key(shape,mode)} iteration {n}: dT={a['temperature_residual_K']:.6g} K, P={a['total_loss_W_per_m']:.6g} W/m, dP={a['loss_relative_change']}, dk={a['gap_k_relative_residual']:.6g}",flush=True)
        if ct.converged(a):
            out=root/"final";out.mkdir()
            xy,tri,grp,T,q=fields
            np.savez_compressed(out/"thermal-field.npz",xy_m=xy,triangles=tri,groups=grp,T_C=T,q_W_m3=q)
            tf.render(xy,tri,grp,T,a["regions"],out)
            result={"schema":"ipb-triangle-coupled-thermal-v1","case":key(shape,mode),"shape":shape,"layout":"triangle","mode":mode,"settings":SETTINGS,
                    "final_job":job,"history":history,"converged":True,
                    "limitations":["same cross-section and pitch as row study; four idealized connection cases",
                    "six area-mean temperatures update conductivity, not elementwise conductivity",
                    "independent external heat exchange of each enclosure; no mutual external radiation or flow",
                    "effective gap convection on circular reference and group radiosity; no CFD or local surface flux resolution"]}
            verify(result);gs.dump(out/"result.json",result)
            lines=["# Triangle phase layout: coupled temperature field",f"{result['case']}; {n} iterations; 20 kA RMS; 50 Hz.","",
                   "| Iteration | Loss W/m | Mean T residual K | Loss change | Gap k residual |","|---:|---:|---:|---:|---:|"]
            for r in history:lines.append(f"| {r['iteration']} | {r['total_loss_W_per_m']:.6g} | {r['temperature_residual_K']:.6g} | {r['loss_relative_change']} | {r['gap_k_relative_residual']:.6g} |")
            lines+=["","| Phase | Region | Mean C | Max C | Span K | Loss W/m |","|---|---|---:|---:|---:|---:|"]
            for r in a["regions"]:lines.append(f"| {r['phase']} | {r['region']} | {r['mean_C']:.6f} | {r['max_C']:.6f} | {r['span_K']:.6f} | {r['mapped_loss_W_per_m']:.6g} |")
            report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True);return
        previous=a["regions"];used=ct.next_temperatures(used,a["computed_temperatures_C"])
    raise RuntimeError("Triangle coupled thermal field did not converge")

def verify(r):
    assert r["schema"]=="ipb-triangle-coupled-thermal-v1" and r["layout"]=="triangle" and r["converged"] is True and r["settings"]==SETTINGS
    assert (r["shape"],r["mode"]) in CASES and r["case"]==key(r["shape"],r["mode"])
    hist=r["history"];assert 2<=len(hist)<=SETTINGS["max_iterations"]
    used=ct.initial_temperatures();prev=None
    for n,a in enumerate(hist,1):
        assert a["iteration"]==n and ct.differences(used,a["input_temperatures_C"])<1e-8
        assert [(v["phase"],v["region"]) for v in a["regions"]]==[(p,k) for p in "ABC" for k in ("main","shell")]
        for v in a["regions"]:
            assert 25-1e-6<=v["min_C"]<=v["mean_C"]<=v["max_C"]<=200
            assert abs(v["span_K"]-(v["max_C"]-v["min_C"]))<1e-8
            assert 0<=v["loss_mapping_relative_error"]<.001 and 0<=v["J_formula_relative_error"]<.001
        assert len(a["phase_heat_balance"])==3 and all(0<=v["relative_residual"]<1e-6 for v in a["phase_heat_balance"])
        new=ct.temperatures(a["regions"]);assert ct.differences(new,a["computed_temperatures_C"])<1e-8
        assert abs(ct.differences(used,new)-a["temperature_residual_K"])<1e-8
        d=ct.loss_change(prev,a["regions"])
        if d is None:assert a["loss_relative_change"] is None
        else:assert abs(d-a["loss_relative_change"])<1e-10
        g=job_for(r["shape"],r["mode"],used)["geometry"]
        for p in "ABC":assert abs(ct.conv_k(g,used[p])-a["gap_k_W_mK_by_phase"][p])<1e-10
        assert abs(max(abs(ct.conv_k(g,new[p])/a["gap_k_W_mK_by_phase"][p]-1) for p in "ABC")-a["gap_k_relative_residual"])<1e-9
        q=a["radiation"];ng=2 if r["shape"]=="circular" else 5
        assert q["groups_per_phase"]==ng and 0<=q["raw_reciprocity_error"]<.005 and 0<=q["max_view_factor_correction"]<.01
        for k in range(3):
            F=q["view_factors_by_phase"][k];A=q["lengths_m"][k*ng:(k+1)*ng];P=q["net_outgoing_W_per_m"][k*ng:(k+1)*ng]
            assert len(F)==ng and all(len(v)==ng and min(v)>=0 and abs(sum(v)-1)<1e-10 for v in F)
            assert max(abs(A[i]*F[i][j]-A[j]*F[j][i]) for i in range(ng) for j in range(ng))<1e-9
            assert abs(sum(P))<1e-7*max(1,sum(map(abs,P)))
        assert abs(a["total_loss_W_per_m"]-sum(v["mapped_loss_W_per_m"] for v in a["regions"]))<1e-7
        assert ct.converged(a)==(n==len(hist))
        prev=a["regions"]
        if n<len(hist):used=ct.next_temperatures(used,new)
    assert r["final_job"]==job_for(r["shape"],r["mode"],used)
    return r

def summary(root,out):
    rows=[verify(gs.read(root/key(*c)/"result.json")) for c in CASES]
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-thermal-layout-study-v1","cases":rows})
    lines=["# Triangle phase layout, coupled thermal field","",
           "Same cross-section dimensions, pitch, 20 kA, 50 Hz and surface-group heat transfer as the row study.",
           "Only electromagnetic interaction between phases is modeled; outer thermal interaction is not.","",
           "| Case | Iterations | Loss W/m | Max conductor C | Max shell C | Max shell span K | Final residual K |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        h=r["history"][-1];m=[a for a in h["regions"] if a["region"]=="main"];s=[a for a in h["regions"] if a["region"]=="shell"]
        lines.append(f"| {r['case']} | {len(r['history'])} | {h['total_loss_W_per_m']:.6g} | {max(a['max_C'] for a in m):.6f} | {max(a['max_C'] for a in s):.6f} | {max(a['span_K'] for a in s):.6f} | {h['temperature_residual_K']:.6g} |")
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("couple","summarize"));p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    p.add_argument("--shape",choices=("circular","four_angles"));p.add_argument("--mode",choices=("bonded","isolated"));p.add_argument("--femm-exe")
    a=p.parse_args()
    if a.task=="couple":run_case(a.root,a.shape,a.mode,a.femm_exe)
    else:summary(a.root,a.out)
