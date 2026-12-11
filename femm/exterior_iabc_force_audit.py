#!/usr/bin/env python3
"""Independent same-solve Lorentz integration on pinned IABC fields.

No new FEMM solves. Check six group integrals and twelve L-profile
integrals where present. Keep mean and complex 2f sectors separate.
Compare WST separately where available, without accepting mechanics.
"""
from __future__ import annotations
import argparse
import math
import os
from pathlib import Path
import numpy as np
import geometry_study as gs
import exterior_iabc_air_layers as air
import exterior_iabc_layers as layers
import exterior_current_replay as ex
import exterior_iabc as pilot
import force_study as fs
import openfoam_ipb_dimensional_continuation as cont
from cfd_wall_transfer import pinned

RUN=48748552093
SHA="00fc319b6e05ee85939c97b9ce7d8284073fb08e"
WORKFLOW="IPB IABC air mesh and layer factorial diagnostic"
MATRIX_WORKFLOW="IPB IABC geometry matrix"
PINS={
 "circle-coarse":(air.CIRCLE,62.5,layers.SOURCE_RUN,layers.SOURCE_SHA,MATRIX_WORKFLOW,layers.PINS[air.CIRCLE]),
 "circle-fine":(air.CIRCLE,31.25,RUN,SHA,WORKFLOW,
   ("iabc-air-layers-raw-circular-triangle-isolated-n7-1",16503320268,"e6c91e76a22f6381476776f63117e124a79a3e0b8dc4ebe771f16f2772e46219")),
 "angles-coarse":(air.ANGLES,62.5,layers.SOURCE_RUN,layers.SOURCE_SHA,MATRIX_WORKFLOW,layers.PINS[air.ANGLES]),
 "angles-fine":(air.ANGLES,31.25,RUN,SHA,WORKFLOW,
   ("iabc-air-layers-raw-four_angles-triangle-bonded-n7-1",16503955960,"234bfae25d23b77fc1d12d20e782fa9ef9b982810dfd163da2371477ce556267")),
}
SUMMARY=("iabc-air-layers-report-1",16503777226,"0dcb22adb546b8d383a72b2c962a15ff0bac3d43f723cf1c1c2cb2d911dc5bd7")
KEYS=("Fx_dc_N_per_m","Fy_dc_N_per_m","Fx_2f_re_N_per_m","Fx_2f_im_N_per_m",
      "Fy_2f_re_N_per_m","Fy_2f_im_N_per_m")


def require(v,message):
    if not v:raise ValueError(message)


def sector_change(old,new):
    """Independent denominators for mean and complex 2f, never net force."""
    a,b=({(r["phase"],r["region"]):r for r in v["regions"]} for v in (old,new))
    require(a.keys()==b.keys() and len(a)==6,"Region mismatch")
    result=[]
    for key in sorted(a):
        x,y=a[key]["sectors"],b[key]["sectors"]
        require(len(x)==len(y)==fs.N_BINS,"Sector count mismatch")
        require(all((u["start_deg"],u["end_deg"])==(v["start_deg"],v["end_deg"]) for u,v in zip(x,y)),
                "Sector alignment mismatch")
        for component in ("radial","tangential"):
            u,v=(np.asarray([r[component] for r in rows],float) for rows in (x,y))
            require(u.shape==v.shape==(fs.N_BINS,3) and np.isfinite(u).all() and np.isfinite(v).all(),"Invalid sector data")
            for name,sl in (("mean",slice(0,1)),("2f",slice(1,3))):
                reference=float(np.linalg.norm(v[:,sl],axis=1).sum())
                change=float(np.linalg.norm((u-v)[:,sl],axis=1).sum())
                result.append(dict(phase=key[0],region=key[1],component=component,part=name,
                    reference_L1_N_per_m=reference,delta_L1_N_per_m=change,
                    relative_percent=100*change/reference if reference>1e-12 else None))
    return result


def run(repo,case,root,out):
    shape,h,run_id,sha,workflow,pin=PINS[case]
    root.mkdir(parents=True,exist_ok=False)
    raw=root/"raw"
    receipt=pinned(repo,run_id,sha,workflow,pin,raw)
    summary=pinned(repo,RUN,SHA,WORKFLOW,SUMMARY,root/"reference")
    ref=gs.read(root/"reference/result.json")
    require(ref["schema"]=="ipb-iabc-air-layer-diagnostic-v1" and not ref["full_validation_passed"],"Unexpected source summary")
    old,=[x for x in ref["cases"] if x["case"]==shape and x["layers"]==7 and x["air_mesh_mm"]==h]
    job=air.job_for(shape,7,h)
    require(old["job"]==job and gs.read(raw/"job.json")==job and pilot.verify_iabc_files(raw,job)==old["proof"],"Source model mismatch")
    # The exact real field is replayed; force_study independently integrates
    # elemental J x B and checks against FEMM group and profile block values.
    before={p.relative_to(raw).as_posix():ex.sha256(p) for p in raw.rglob("*") if p.is_file()}
    fs.process(raw,out)
    require(before=={p.relative_to(raw).as_posix():ex.sha256(p) for p in raw.rglob("*") if p.is_file()},"Raw field changed")
    f=gs.read(out/"force-study.json")
    require(f["schema"]=="ipb-force-density-v1" and f["job"]==job and len(f["regions"])==6
            and len(f["profiles"])==(12 if shape==air.ANGLES else 0),"Incomplete integrated force")
    raw_result=gs.read(raw/"ipb_result.json")["result"]
    cont.close(raw_result["forces"],old["forces_lorentz"])
    for row in f["regions"]+f["profiles"]:
        require(set(row["validation"])==set(KEYS) and
                all(0<=v["absolute_error_N_per_m"]<=v["tolerance_N_per_m"] for v in row["validation"].values()),
                "Unverified integral")
    # WST is not an independent integration of J x B. Preserve the actual
    # stress-tensor block method and its difference, never average.
    lorentz=ex.row_vectors(old["forces_lorentz"]);wst=ex.row_vectors(old["forces_wst"]) if old["forces_wst"] else {}
    methods=ex.force_change(lorentz,wst) if wst else []
    worst=max(v["absolute_error_N_per_m"] for r in f["regions"]+f["profiles"] for v in r["validation"].values())
    gs.dump(out/"audit.json",dict(schema="ipb-iabc-force-audit-v1",case=case,job=job,
        source_artifacts=[receipt,summary],force=f,lorentz_vs_wst=methods,wst_available=bool(wst),
        max_integration_absolute_error_N_per_m=worst,independent_integration_passed=True,
        force_convergence_accepted=False))
    print(case,"max independent integration residual N/m",worst,"WST available",bool(wst),flush=True)


def summarize(root,out):
    r={name:gs.read(root/name/"audit.json") for name in PINS}
    require(all(v["case"]==name and v["schema"]=="ipb-iabc-force-audit-v1" and v["independent_integration_passed"]
                and not v["force_convergence_accepted"] for name,v in r.items()),"Wrong audit")
    comparisons=[]
    for shape in ("circle","angles"):
        a,b=(r[shape+"-"+m]["force"] for m in ("coarse","fine"))
        sections=sector_change(a,b)
        profiles=ex.force_change(ex.row_vectors(a["profiles"]),ex.row_vectors(b["profiles"]))
        groups=ex.force_change(ex.row_vectors(a["regions"]),ex.row_vectors(b["regions"]))
        sector_percent=[v["relative_percent"] for v in sections if v["relative_percent"] is not None]
        profile_percent=[v["relative_percent"] for v in profiles if v["relative_percent"] is not None]
        comparisons.append(dict(shape=shape,sectors=sections,profiles=profiles,groups=groups,
            max_sector_percent=max(sector_percent),max_profile_percent=max(profile_percent) if profile_percent else None,
            sector_diagnostic_5pct=all(v<=5. for v in sector_percent),
            profile_diagnostic_5pct=all(v<=5. for v in profile_percent) if profiles else None,
            group_resultant_screen="not accepted; preserve absolute N/m and relative changes separately"))
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-iabc-force-audit-summary-v1",cases=r,comparisons=comparisons,
        new_femm_solves=0,force_convergence_accepted=False,mechanical_validation_passed=False))
    lines=["# Independent IABC force replay","",
           "| Case | Groups | Profiles | Max integration discrepancy N/m | WST separately available |",
           "|---|---:|---:|---:|---|"]
    for name,v in r.items():lines.append(f"| {name} | {len(v['force']['regions'])} | {len(v['force']['profiles'])} | {v['max_integration_absolute_error_N_per_m']:.6g} | {v['wst_available']} |")
    lines+=["","| Air-mesh change | Max separate sector mean/2f % | Max profile mean/2f % | Sector 5% | Profile 5% |",
             "|---|---:|---:|---|---|"]
    for v in comparisons:lines.append(f"| {v['shape']} 62.5→31.25 mm | {v['max_sector_percent']:.6g} | {v['max_profile_percent']} | {v['sector_diagnostic_5pct']} | {v['profile_diagnostic_5pct']} |")
    lines+=["","Independent integration checks are not mesh convergence. Sector forces are volume integrals, not stress or pressure. One metal mesh, fixed temperatures and one IABC order. Near-cancelled group loads and all WST differences retained separately."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summary"));p.add_argument("--repo");p.add_argument("--case",choices=PINS)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.case:p.error("repo and case required")
        run(a.repo,a.case,a.root,a.out)
    else:summarize(a.root,a.out)
