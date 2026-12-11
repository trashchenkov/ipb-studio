#!/usr/bin/env python3
"""Factorial air-mesh/layer diagnostic for the circular triangle, with a
separate air-mesh increment for the four-angle triangle.

All direct and reconstructed probe fields come from the same real solve.
Re-use the exact prior coarse-air runs; never infer unchanged currents
from identical input controls. Preserve force components separately.
"""
from __future__ import annotations
import argparse
import copy
from pathlib import Path
import math
import numpy as np
import geometry_study as gs
import exterior_iabc as pilot
import exterior_iabc_layers as layers
import exterior_refinement as er
import exterior_current_replay as ex

CIRCLE="circular-triangle-isolated"
ANGLES="four_angles-triangle-bonded"
CASES=((CIRCLE,5),(CIRCLE,7),(CIRCLE,9),(ANGLES,7))
NEW_CASES={f"{c}-n{n}":(c,n) for c,n in CASES}
RUN=48731763779
SHA="a0325389dad53561bab8a8e131de754661ac9954"
SUMMARY=("iabc-layers-report-1",16495695772,"a69b72ea4d1d3697a4d9cae46a3f0f6721735c1ab960a5da19f7d05309f30a5c")
OLD_PINS={
 (CIRCLE,5):("iabc-layers-raw-circular-triangle-isolated-n5-1",16495670418,"7b27619c23745be8e1854b166d31284fabdaeb8cadfdc40429a1fa015ebbd08a"),
 (CIRCLE,9):("iabc-layers-raw-circular-triangle-isolated-n9-1",16495480420,"14805439134f739fbf722c3b31b92290a3db26004a838562de7560cc6c37bae2"),
}
AIR=(62.5,31.25)


def job_for(case,order,air):
    assert (case,order) in CASES and air in AIR
    job=layers.job_for(case,order)
    job["solver"]["external_air_mesh_mm"]=air
    return job


def analyze(root,case,order,air,*,job=None):
    job=job_for(case,order,air) if job is None else job
    result=er.validate_raw(root,job);proof=pilot.verify_iabc_files(root,job)
    mode=job["electrical"]["mode"]
    xy,tri,cur,checks=ex.read_elements(root/f"force_elements_{mode}.csv",result)
    points=np.asarray(gs.points())*.001
    direct=ex.read_direct(root/f"external_{mode}.csv",gs.points())
    qxy=((2/3)*tri+(tri.sum(axis=1)[:,None,:]-tri)/6).reshape(-1,2)
    qcur=np.repeat(cur/3,3)
    free=np.asarray([ex.field_from_currents(p,qxy,qcur) for p in points])
    _,mesh=gs.raw_probes(root,job)
    def pair(z):return [[float(x.real),float(x.imag)] for x in z]
    # Retain the actual FEMM block integrals, including WST where the
    # generator provides it. Do not average two force methods.
    forces=result["forces"]
    assert len(forces)==6 and len(ex.row_vectors(forces))==6
    wst_keys=("Fx_wst_dc_N_per_m","Fy_wst_dc_N_per_m","Fx_wst_2f_re_N_per_m","Fx_wst_2f_im_N_per_m","Fy_wst_2f_re_N_per_m","Fy_wst_2f_im_N_per_m")
    lorentz_keys=("Fx_dc_N_per_m","Fy_dc_N_per_m","Fx_2f_re_N_per_m","Fx_2f_im_N_per_m","Fy_2f_re_N_per_m","Fy_2f_im_N_per_m")
    wst=[]
    if all(all(k in r for k in wst_keys) for r in forces):
        wst=[dict(phase=r["phase"],region=r["region"],**{k:r[v] for k,v in zip(lorentz_keys,wst_keys)}) for r in forces]
    else:assert all(not any(k in r for k in wst_keys) for r in forces)
    rings=[]
    for i,r in enumerate(gs.RADII):
        sl=slice(i*gs.ANGLES,(i+1)*gs.ANGLES)
        rings.append(dict(radius_m=r/1000,free_vs_direct=ex.compare(free[sl],direct[sl])))
    regions=er.source_rows(result)
    return dict(case=case,layers=order,air_mesh_mm=air,job=job,mesh=mesh,proof=proof,
        current_checks=checks,regions=regions,total_loss_W_per_m=sum(r["loss_W_per_m"] for r in regions),
        free_vs_direct=ex.compare(free,direct),rings=rings,forces_lorentz=forces,forces_wst=wst,
        samples=[dict(x_mm=float(p[0]*1000),y_mm=float(p[1]*1000),
             direct_peak_T=pair(d),open_frozen_peak_T=pair(f)) for p,d,f in zip(points,direct,free)])


def compare(a,b,variable):
    assert a["case"]==b["case"] and variable in ("iabc_layers","external_air_mesh_mm","mesh_mm","outer_radius_mm")
    x,y=copy.deepcopy(a["job"]),copy.deepcopy(b["job"])
    assert x["solver"][variable]!=y["solver"][variable]
    x["solver"][variable]=y["solver"][variable]
    assert x==y,"More than one controlled input changed"
    label=f"{a['case']} {variable}: {a['job']['solver'][variable]} -> {b['job']['solver'][variable]}"
    c=pilot.compare(a,b,label)
    c.update(variable=variable,
        max_ring_direct_percent=max(r["direct_peak_T"]["vector_delta_percent"] for r in c["rings"]),
        max_ring_free_percent=max(r["open_frozen_peak_T"]["vector_delta_percent"] for r in c["rings"]),
        max_region_loss_percent=max(100*abs(r["loss_delta_W_per_m"])/max(1e-12,r["reference_loss_W_per_m"]) for r in c["regions"]),
        max_current_change_A_rms=max(r["current_delta_A_rms"] for r in c["regions"]),
        lorentz_force_changes=ex.force_change(ex.row_vectors(a["forces_lorentz"]),ex.row_vectors(b["forces_lorentz"])))
    assert bool(a["forces_wst"])==bool(b["forces_wst"])
    c["wst_force_changes"]=ex.force_change(ex.row_vectors(a["forces_wst"]),ex.row_vectors(b["forces_wst"])) if a["forces_wst"] else []
    c["field_loss_diagnostic_passed"]=max(c["max_ring_direct_percent"],c["max_ring_free_percent"],c["max_region_loss_percent"])<=1.
    # Near-cancelled group resultants are reported with absolute N/m, not
    # a misleading large relative-error rejection. No force acceptance.
    return c


def summary(repo,root,out):
    receipts=[er.pinned(repo,RUN,SHA,SUMMARY,root/"old-summary")]
    old=gs.read(root/"old-summary/result.json")
    assert old["schema"]=="ipb-iabc-layer-sensitivity-v1" and not old["full_validation_passed"]
    results={}
    for case,n in CASES:
        key=f"{case}-n{n}"
        if n==7:
            pin=layers.PINS[case];rid,sha=layers.SOURCE_RUN,layers.SOURCE_SHA
        else:pin=OLD_PINS[(case,n)];rid,sha=RUN,SHA
        folder=root/("old-"+key)
        receipts.append(er.pinned(repo,rid,sha,pin,folder))
        a=analyze(folder,case,n,AIR[0])
        saved,=[r for r in old["cases"] if r["case"]==case and r["layers"]==n]
        assert saved["job"]==a["job"] and saved["proof"]==a["proof"]
        for k in ("direct_peak_T","open_frozen_peak_T"):
            np.testing.assert_allclose(er.samples(saved,k),er.samples(a,k),rtol=1e-10,atol=1e-14)
        results[case,n,AIR[0]]=a
        results[case,n,AIR[1]]=analyze(root/key,case,n,AIR[1])
    compares=[compare(results[c,n,AIR[0]],results[c,n,AIR[1]],"external_air_mesh_mm") for c,n in CASES]
    for air in AIR:
        compares.extend(compare(results[CIRCLE,a,air],results[CIRCLE,b,air],"iabc_layers") for a,b in ((5,7),(7,9)))
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-iabc-air-layer-diagnostic-v1",source_artifacts=receipts,
        cases=list(results.values()),comparisons=compares,new_real_solves=len(CASES),full_validation_passed=False,
        limitations=["Factorial circle-triangle-isolated only; angles-triangle-bonded n7 air increment only",
            "One metal mesh control and one radius; actual FEMM meshes can differ",
            "Same-solution current reconstruction, discrete ring samples, no continuous maximum",
            "Force changes preserved separately by method; no structural or force acceptance"]))
    lines=["# IABC air mesh and layer order diagnostic","",
        "| Comparison | Controlled input | Max ring direct % | Max ring free % | Max region loss % | Screen |",
        "|---|---|---:|---:|---:|---|"]
    for c in compares:
        lines.append(f"| {c['comparison']} | {c['variable']} | {c['max_ring_direct_percent']:.6g} | {c['max_ring_free_percent']:.6g} | {c['max_region_loss_percent']:.6g} | {c['field_loss_diagnostic_passed']} |")
    lines+=["","Force changes by method and absolute N/m are in result.json. No complete validation or user-mode change."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","summarize"));p.add_argument("--case",choices=NEW_CASES)
    p.add_argument("--repo");p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":
        if not a.case:p.error("case required")
        a.root.mkdir(parents=True,exist_ok=False);gs.dump(a.root/"job.json",job_for(*NEW_CASES[a.case],AIR[1]))
    else:
        if not a.repo or not a.out:p.error("repo and out required")
        summary(a.repo,a.root,a.out)
