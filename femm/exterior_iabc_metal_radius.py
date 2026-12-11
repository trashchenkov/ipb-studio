#!/usr/bin/env python3
"""Research-only metal and exterior-radius increments on two pinned IABC cases."""
from __future__ import annotations
import argparse
from pathlib import Path
import numpy as np
import geometry_study as gs
import exterior_iabc_air_layers as air
import exterior_iabc_force_audit as audit
import exterior_refinement as er
import exterior_current_replay as ex
import force_study as fs
from cfd_wall_transfer import pinned

CASES={f"{shape}-{axis}":(shape,axis) for shape in ("circle","angles") for axis in ("metal","radius")}
CONTROLS={"metal":("mesh_mm",1),"radius":("outer_radius_mm",24000)}

def job_for(state):
    shape,axis=CASES[state]
    case=audit.PINS[shape+"-fine"][0]
    job=air.job_for(case,7,31.25)
    key,value=CONTROLS[axis]
    job["solver"][key]=value
    return job

def analyze(root,shape,job,out):
    case=audit.PINS[shape+"-fine"][0]
    before={p.relative_to(root).as_posix():ex.sha256(p) for p in root.rglob("*") if p.is_file()}
    result=air.analyze(root,case,7,31.25,job=job)
    fs.process(root,out)
    force=gs.read(out/"force-study.json")
    assert force["job"]==job and len(force["regions"])==6
    assert len(force["profiles"])==(12 if shape=="angles" else 0)
    assert all(set(r["validation"])==set(audit.KEYS) and
        all(0<=v["absolute_error_N_per_m"]<=v["tolerance_N_per_m"] for v in r["validation"].values())
        for r in force["regions"]+force["profiles"])
    assert before=={p.relative_to(root).as_posix():ex.sha256(p) for p in root.rglob("*") if p.is_file()}
    return result,force

def summary(repo,root,out):
    out.mkdir(parents=True,exist_ok=False)
    receipt=pinned(repo,audit.RUN,audit.SHA,audit.WORKFLOW,audit.SUMMARY,root/"reference")
    ref=gs.read(root/"reference/result.json")
    assert ref["schema"]=="ipb-iabc-air-layer-diagnostic-v1" and not ref["full_validation_passed"]
    receipts=[receipt];baselines={};comparisons=[];cases={}
    for shape in ("circle","angles"):
        case,h,run,sha,workflow,pin=audit.PINS[shape+"-fine"]
        folder=root/(shape+"-base")
        receipts.append(pinned(repo,run,sha,workflow,pin,folder))
        job=air.job_for(case,7,h)
        a,f=analyze(folder,shape,job,out/(shape+"-base"))
        saved,=[r for r in ref["cases"] if r["case"]==case and r["layers"]==7 and r["air_mesh_mm"]==h]
        assert saved["job"]==a["job"] and saved["proof"]==a["proof"]
        for k in ("direct_peak_T","open_frozen_peak_T"):
            np.testing.assert_allclose(er.samples(saved,k),er.samples(a,k),rtol=1e-10,atol=1e-14)
        baselines[shape]=a
        for axis in ("metal","radius"):
            state=shape+"-"+axis
            b,g=analyze(root/state,shape,job_for(state),out/state)
            cases[state]=b
            c=air.compare(a,b,CONTROLS[axis][0])
            sections=audit.sector_change(f,g)
            profiles=ex.force_change(ex.row_vectors(f["profiles"]),ex.row_vectors(g["profiles"]))
            sp=[v["relative_percent"] for v in sections if v["relative_percent"] is not None]
            pp=[v["relative_percent"] for v in profiles if v["relative_percent"] is not None]
            c.update(state=state,sectors=sections,profiles=profiles,max_sector_percent=max(sp),
                max_profile_percent=max(pp) if pp else None,
                sector_diagnostic_5pct=all(v<=5 for v in sp),
                profile_diagnostic_5pct=all(v<=5 for v in pp) if profiles else None)
            comparisons.append(c)
    gs.dump(out/"result.json",dict(schema="ipb-iabc-metal-radius-v1",source_artifacts=receipts,
        baselines=baselines,cases=cases,comparisons=comparisons,new_real_solves=4,
        full_validation_passed=False,mechanical_validation_passed=False))
    lines=["# IABC metal and radius increments","",
        "| Case | Direct ring % | Reconstructed ring % | Loss % | Sector % | Profile % | Field/loss 1% |",
        "|---|---:|---:|---:|---:|---:|---|"]
    for c in comparisons:
        lines.append(f"| {c['state']} | {c['max_ring_direct_percent']:.6g} | {c['max_ring_free_percent']:.6g} | {c['max_region_loss_percent']:.6g} | {c['max_sector_percent']:.6g} | {c['max_profile_percent']} | {c['field_loss_diagnostic_passed']} |")
    lines+=["","Separate one-input increments from h2/R12 m; air=31.25 mm, n=7. Actual meshes may change. No GCI, mechanical acceptance or user-mode change. Absolute force changes and WST remain separate in JSON."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--case",choices=CASES);p.add_argument("--repo")
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":
        if not a.case:p.error("case required")
        a.root.mkdir(parents=True,exist_ok=False);gs.dump(a.root/"job.json",job_for(a.case))
    else:
        if not a.repo or not a.out:p.error("repo and out required")
        summary(a.repo,a.root,a.out)
