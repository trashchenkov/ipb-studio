#!/usr/bin/env python3
"""Research-only IABC matrix across two shapes, layouts and shell modes.

Seven new real FEMM solutions plus one immutable previous pilot.
Same numerical settings throughout. The free-space integral uses the
complex currents of each actual solution, not a prescribed ideal current.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import itertools
import numpy as np
import geometry_study as gs
import exterior_current_replay as ex
import exterior_refinement as er
import exterior_iabc as pilot

CASES={"-".join(v):v for v in itertools.product(gs.SHAPES,gs.LAYOUTS,gs.MODES)}
REUSED="four_angles-row-bonded"
NEW_CASES=tuple(c for c in CASES if c!=REUSED)
SOURCE_RUN=48715447965
SOURCE_SHA="ec74968d5f97bd7972bfeb52eb1e3fd153fcee42"
SOURCE_PIN=("iabc-raw-r12-air62-1",16488485905,
            "e6946fdf1213ea3899c497437232fdbaa4405a6a10c7a85097449c61b2e58bae")
LIMIT_PERCENT=1.


def job_for(case):
    j=gs.make_job(*CASES[case],2)
    j["solver"].update(outer_radius_mm=12000,external_air_mesh_mm=62.5,
                       iabc_layers=7,force_density_export=True)
    return j


def analyze(root,case):
    j=job_for(case)
    result=er.validate_raw(root,j)
    proof=pilot.verify_iabc_files(root,j)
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
    global_compare=ex.compare(free,direct)
    rings=[]
    for i,r in enumerate(gs.RADII):
        sl=slice(i*gs.ANGLES,(i+1)*gs.ANGLES)
        f=free[sl];d=direct[sl]
        peak_rms=float(np.max(np.sqrt(np.sum(np.abs(d)**2,axis=1)/2))*1e6)
        rings.append(dict(radius_m=r/1000,direct_max_sampled_rms_uT=peak_rms,
                          free_vs_direct=ex.compare(f,d)))
    regions=er.source_rows(result)
    return dict(case=case,job=j,mesh=mesh,proof=proof,metal_elements=len(xy),
        current_checks=checks,regions=regions,total_loss_W_per_m=sum(r["loss_W_per_m"] for r in regions),
        free_vs_direct=global_compare,centroid_vs_three_point=ex.compare(center,free),rings=rings,
        global_vector_screen_passed=global_compare["vector_delta_percent"]<=LIMIT_PERCENT,
        ring_vector_screen_passed=all(r["free_vs_direct"]["vector_delta_percent"]<=LIMIT_PERCENT for r in rings),
        reused_previous_raw=case==REUSED,
        samples=[dict(x_mm=float(p[0]*1000),y_mm=float(p[1]*1000),
                      direct_peak_T=pair(d),open_frozen_peak_T=pair(f))
                 for p,d,f in zip(points,direct,free)])


def summary(repo,root,out):
    proof=er.pinned(repo,SOURCE_RUN,SOURCE_SHA,SOURCE_PIN,root/REUSED)
    assert job_for(REUSED)==pilot.job_for("r12-air62")
    rows=[analyze(root/case,case) for case in CASES]
    result=dict(schema="ipb-iabc-geometry-matrix-v1",source_artifacts=[proof],
        reused_case=REUSED,new_real_solutions=len(NEW_CASES),cases=rows,threshold_percent=LIMIT_PERCENT,
        full_validation_passed=False,limitations=[
            "Nominal 20 kA, 50 Hz, fixed temperatures and two standard layouts only",
            "Single metal and external air mesh, single IABC order and radius in each case",
            "Only the previously tested four-angle bonded row has separate radius/air sensitivity",
            "The reconstructed free-space field uses the same solved source currents",
            "Probe-vector screens at 72 discrete points and separately at each ring, not continuous maxima"])
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    lines=["# IABC geometry matrix: actual FEMM solutions","",
        "| Case | Elements | Total loss W/m | Global vector % | Max ring vector % | Global <=1% | Rings <=1% |",
        "|---|---:|---:|---:|---:|---|---|"]
    for r in rows:
        worst=max(v["free_vs_direct"]["vector_delta_percent"] for v in r["rings"])
        lines.append(f"| {r['case']} | {r['mesh']['elements']} | {r['total_loss_W_per_m']:.7g} | {r['free_vs_direct']['vector_delta_percent']:.6g} | {worst:.6g} | {r['global_vector_screen_passed']} | {r['ring_vector_screen_passed']} |")
    lines+=["","Seven new solves and one independent replay of a pinned raw IABC pilot. Failures of a field screen are retained, not converted into success.",
            "",*("- "+v for v in result["limitations"])]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--case",choices=NEW_CASES)
    p.add_argument("--repo")
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":
        if not a.case:p.error("new case required")
        a.root.mkdir(parents=True,exist_ok=False);gs.dump(a.root/"job.json",job_for(a.case))
    else:
        if not a.repo or not a.out:p.error("repo and out required")
        summary(a.repo,a.root,a.out)
