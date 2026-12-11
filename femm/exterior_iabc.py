#!/usr/bin/env python3
"""Research-only controlled IABC solves and independent free-space B replay."""
from __future__ import annotations
import argparse
from pathlib import Path
import math
import re
import numpy as np
import exterior_current_replay as ex
import exterior_refinement as er
import geometry_study as gs

STATES={"r12-air62":(12000,62.5),"r12-air31":(12000,31.25),"r24-air62":(24000,62.5)}
SOURCE_RUN=48623063942
SOURCE_SHA="61b097c81629cf250de419ca9af342f00a6bbca2"
SOURCE_PIN=("exterior-refinement-report-1",16442992968,
            "3b2b6dfb24ab24065c17e049981a0a6c1daebfd317419664b8c5ea6db34f6ae6")


def job_for(state):
    r,h=STATES[state]
    j=gs.make_job("four_angles","row","bonded",2)
    j["solver"].update(outer_radius_mm=r,external_air_mesh_mm=h,
                       iabc_layers=7,force_density_export=True)
    return j


def verify_iabc_files(root,j):
    mode=j["electrical"]["mode"]
    lua=(root/f"case_{mode}.lua").read_text()
    n,r=j["solver"]["iabc_layers"],j["solver"]["outer_radius_mm"]
    assert lua.count(f"mi_makeABC({n},{r},0,0,0)")==1
    assert f'circle(0,0,{r},"A0")' not in lua
    # Check actual FEMM-saved model, not only generated source.
    model=root/f"case_{mode}.fem"
    text=model.read_text(encoding="utf-8",errors="replace")
    assert set(map(int,re.findall(r'(?im)^\s*<BlockName>\s*=\s*"u(\d+)"',text)))==set(range(1,n+1)), "Missing IABC material layers"
    assert re.search(r'(?im)^\s*<BdryName>\s*=\s*"A=0"',text), "Missing outer IABC boundary"
    return {"lua_sha256":ex.sha256(root/f"case_{mode}.lua"),"model_sha256":ex.sha256(model)}


def analyze(root,state):
    j=job_for(state)
    result=er.validate_raw(root,j)
    proof=verify_iabc_files(root,j)
    mode=j["electrical"]["mode"]
    xy,tri,cur,checks=ex.read_elements(root/f"force_elements_{mode}.csv",result)
    points=np.asarray(gs.points())*.001
    direct=ex.read_direct(root/f"external_{mode}.csv",gs.points())
    qxy=((2/3)*tri+(tri.sum(axis=1)[:,None,:]-tri)/6).reshape(-1,2)
    qcur=np.repeat(cur/3,3)
    free=np.asarray([ex.field_from_currents(p,qxy,qcur) for p in points])
    center=np.asarray([ex.field_from_currents(p,xy,cur) for p in points])
    _,mesh=gs.raw_probes(root,j)
    def pair(z):
        return [[float(x.real),float(x.imag)] for x in z]
    return dict(case=state,job=j,mesh=mesh,proof=proof,metal_elements=len(xy),
                current_checks=checks,regions=er.source_rows(result),
                free_vs_direct=ex.compare(free,direct),
                centroid_vs_three_point=ex.compare(center,free),
                samples=[dict(x_mm=float(p[0]*1000),y_mm=float(p[1]*1000),
                              direct_peak_T=pair(d),open_frozen_peak_T=pair(f))
                         for p,d,f in zip(points,direct,free)])


def compare(a,b,label):
    result=dict(comparison=label,regions=er.compare_sources(a["regions"],b["regions"]),rings=[])
    for key in ("direct_peak_T","open_frozen_peak_T"):
        result[key]=ex.compare(er.samples(a,key),er.samples(b,key))
    for i,r in enumerate(gs.RADII):
        sl=slice(i*gs.ANGLES,(i+1)*gs.ANGLES)
        result["rings"].append(dict(radius_m=r/1000,
            **{key:ex.compare(er.samples(a,key)[sl],er.samples(b,key)[sl])
               for key in ("direct_peak_T","open_frozen_peak_T")}))
    return result


def summary(repo,root,out):
    proof=er.pinned(repo,SOURCE_RUN,SOURCE_SHA,SOURCE_PIN,out.parent/"finite-reference")
    saved=gs.read(out.parent/"finite-reference"/"result.json")
    assert saved["schema"]=="ipb-exterior-refinement-v1"
    finite={r["case"]:r for r in saved["cases"]}
    for name in ("air62","radius24"):
        assert finite[name]["job"]==er.job_for(name)
    actual={name:analyze(root/name,name) for name in STATES}
    a,b,c=(actual[name] for name in STATES)
    comparisons=[
        compare(finite["air62"],a,"A0 -> IABC7, R12 air62"),
        compare(finite["radius24"],c,"A0 -> IABC7, R24 air62"),
        compare(a,b,"IABC7, air 62.5 -> 31.25 mm at R12"),
        compare(a,c,"IABC7, R12 -> R24 at air62.5")]
    result=dict(schema="ipb-iabc-pilot-v1",source_artifacts=[proof],cases=list(actual.values()),
                comparisons=comparisons,full_validation_passed=False,
                limitations=["One fixed-temperature four-angle bonded row, 20 kA nominal",
                             "Seven layers only; layer-order and other configurations remain untested",
                             "Open-space reconstruction uses the currents from the same solved case",
                             "Probe vector norm normalized by peak over 72 samples; not continuous maximum"])
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",result)
    lines=["# IABC open-boundary pilot: actual FEMM solves","",
           "| State | Elements | Free/direct vector % | Free/direct magnitude % | <=1% vector diagnostic |",
           "|---|---:|---:|---:|---|"]
    for row in actual.values():
        f=row["free_vs_direct"]
        lines.append(f"| {row['case']} | {row['mesh']['elements']} | {f['vector_delta_percent']:.6g} | {f['magnitude_delta_percent']:.6g} | {f['vector_delta_percent']<=1} |")
    lines+=["","| Change | Direct vector % | Reconstructed free vector % | Max current change A RMS |",
              "|---|---:|---:|---:|"]
    for v in comparisons:
        lines.append(f"| {v['comparison']} | {v['direct_peak_T']['vector_delta_percent']:.6g} | {v['open_frozen_peak_T']['vector_delta_percent']:.6g} | {max(r['current_delta_A_rms'] for r in v['regions']):.6g} |")
    lines+=["","A successful execution is not full exterior-field validation. See separate air and radius increments.",
             "",*("- "+v for v in result["limitations"])]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--case",choices=STATES)
    p.add_argument("--repo")
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":
        if not a.case:p.error("case required")
        a.root.mkdir(parents=True,exist_ok=False)
        gs.dump(a.root/"job.json",job_for(a.case))
    else:
        if not a.repo or not a.out:p.error("repo and out required")
        summary(a.repo,a.root,a.out)
