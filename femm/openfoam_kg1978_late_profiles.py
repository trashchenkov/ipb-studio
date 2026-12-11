#!/usr/bin/env python3
"""Compare late-window wall profiles, separately from mean heat transfer.

Report-only diagnostic: graphical reference bands are not experimental
uncertainties or acceptance criteria. No new OpenFOAM solve.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import numpy as np
import geometry_study as gs
import openfoam_kg1978_pinned_summary as pins
from cfd_wall_transfer import pinned

RUN=48776979419
SHA="54bbf0be2f427d49e4658c23366f96e13e517412"
WORKFLOW="IPB KG1978 fine continuation to 240"
PIN=("kg1978-fine-extension-report-1",16522639653,
     "8197c326e1918c81257c1c4db44b5f9d6c084ded31001b6ce35059efedc255df")
WINDOWS=((220.,230.),(230.,240.))
ANGLES=list(range(0,181,10))

def require(v,msg):
    if not v:raise ValueError(msg)

def profiles(w):
    require(w["angle_deg"]==ANGLES,"Unexpected angular samples")
    a={k:np.asarray(w["mean_local_keq"][k],dtype=float) for k in ("hot","cold")}
    require(all(v.shape==(19,) and np.isfinite(v).all() for v in a.values()),"Invalid wall profiles")
    return a

def profile_delta(a,b):
    require(a.shape==b.shape==(19,) and np.isfinite(a).all() and np.isfinite(b).all(),"Invalid profile")
    scale=float(np.linalg.norm(a))
    return dict(max_absolute=float(np.max(np.abs(a-b))),
                relative_l2_percent=100*float(np.linalg.norm(a-b))/scale if scale>0 else None)

def analyze(medium,fine,reference):
    require(medium["schema"]=="ipb-kg1978-long-history-v1" and medium["case"]=="medium"
        and fine["schema"]=="ipb-kg1978-fine-extension-v1","Wrong reports")
    for result in (medium,fine):
        require(result["stationary_confirmed"] is result["validation_passed"] is False
            and result["diagnostic"]["finite_window_screen_passed"] is True,"Unexpected diagnostic status")
        require(tuple((w["start"],w["end"]) for w in result["final_windows"])==WINDOWS,"Wrong windows")
    require(fine["medium_final_windows"]==medium["final_windows"],"Medium comparison source differs")
    bands=reference["visual_bands"];rows=[]
    for m,f in zip(medium["final_windows"],fine["final_windows"]):
        pm,pf=profiles(m),profiles(f)
        differences={k:profile_delta(pm[k],pf[k]) for k in pm}
        visual={}
        for name,w,p in (("medium",m,pm),("fine",f,pf)):
            values=dict(mean_keq=(w["values"]["keq_hot"]["mean"]+w["values"]["keq_cold"]["mean"])/2,
                        hot_top_keq=float(p["hot"][0]),hot_bottom_keq=float(p["hot"][-1]),
                        cold_top_keq=float(p["cold"][0]),cold_bottom_keq=float(p["cold"][-1]))
            visual[name]={k:dict(value=v,band=bands[k],inside=bands[k][0]<=v<=bands[k][1]) for k,v in values.items()}
        rows.append(dict(start=m["start"],end=m["end"],profile_differences=differences,visual=visual,
            profiles={"medium":{k:v.tolist() for k,v in pm.items()},"fine":{k:v.tolist() for k,v in pf.items()}}))
    return dict(schema="ipb-kg1978-late-wall-profile-diagnostic-v1",angle_deg=ANGLES,windows=rows,
        profile_drift={name:{k:profile_delta(profiles(r["final_windows"][0])[k],profiles(r["final_windows"][1])[k])
                           for k in ("hot","cold")} for name,r in (("medium",medium),("fine",fine))},
        reference_status=bands["status"],physical_validation_passed=False,raw_replay_performed=False)

def run(repo,root,out):
    root.mkdir(parents=True,exist_ok=False)
    receipts=[pins.retrieve(repo,"medium",root/"medium"),pinned(repo,RUN,SHA,WORKFLOW,PIN,root/"fine")]
    result=analyze(gs.read(root/"medium/result.json"),gs.read(root/"fine/result.json"),
                   gs.read(gs.HERE/"kg1978_secondary_reference.json"))
    result["source_artifacts"]=receipts
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    lines=["# KG1978 late wall profiles","","| Window | Wall | Relative L2 change % | Max absolute change |","|---|---|---:|---:|"]
    for w in result["windows"]:
        for k,d in w["profile_differences"].items():
            lines.append(f"| {w['start']:g}–{w['end']:g} | {k} | {d['relative_l2_percent']} | {d['max_absolute']:.6g} |")
    lines+=["","| Window | Mesh | Quantity | Value | Approximate visual band | Inside |","|---|---|---|---:|---|---|"]
    for w in result["windows"]:
        for name,values in w["visual"].items():
            for k,v in values.items():
                lines.append(f"| {w['start']:g}–{w['end']:g} | {name} | {k} | {v['value']:.7g} | {v['band']} | {v['inside']} |")
    lines+=["","Graphical bands are approximate readings, not uncertainties. Profiles are mirror-averaged at 19 angles. No physical acceptance or independent RAW replay."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--repo",required=True)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();run(a.repo,a.root,a.out)
