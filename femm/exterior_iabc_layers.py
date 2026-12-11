#!/usr/bin/env python3
"""IABC layer-order sensitivity on two triangle geometries.

Four new real FEMM solves; replay the exact two seven-layer baseline raw
archives. Keep metal/air mesh controls, radius and physical inputs unchanged.
The actual mesh may change with the layer order. No general acceptance.
"""
from __future__ import annotations
import argparse
import itertools
from pathlib import Path
import numpy as np
import geometry_study as gs
import exterior_iabc as pilot
import exterior_iabc_matrix as matrix
import exterior_refinement as er
import exterior_current_replay as ex

SOURCE_RUN=48724817244
SOURCE_SHA="b945ac52591805d27a67ddda453d17cd3ff39d26"
PINS={
 "circular-triangle-isolated":("iabc-matrix-raw-circular-triangle-isolated-1",16491203662,"4a447c896fa751bc710aed156587a5b7d1c8cdfb3d3652260819ffdf8d835e69"),
 "four_angles-triangle-bonded":("iabc-matrix-raw-four_angles-triangle-bonded-1",16492401973,"76feb7e2ae76cdc1f9c9ec4934460418d1241040c566d05924c4b1406a499ba8")
}
SUMMARY_PIN=("iabc-matrix-report-1",16492920141,"d46f71b10c074d980831a0b31f17c665b5f1fde2efb112780a8b1c5037a4c6f4")
ORDERS=(5,7,9)
NEW_CASES={f"{case}-n{n}":(case,n) for case,n in itertools.product(PINS,(5,9))}
SCREEN=1.


def job_for(case,order):
    assert case in PINS and order in ORDERS
    job=matrix.job_for(case);job["solver"]["iabc_layers"]=order
    return job


def analyze(root,case,order):
    if order==7:
        result=matrix.analyze(root,case)
        result["layers"]=7
        return result
    job=job_for(case,order)
    result=er.validate_raw(root,job)
    proof=pilot.verify_iabc_files(root,job)
    mode=job["electrical"]["mode"]
    xy,tri,cur,checks=ex.read_elements(root/f"force_elements_{mode}.csv",result)
    points=np.asarray(gs.points())*.001
    direct=ex.read_direct(root/f"external_{mode}.csv",gs.points())
    qxy=((2/3)*tri+(tri.sum(axis=1)[:,None,:]-tri)/6).reshape(-1,2)
    qcur=np.repeat(cur/3,3)
    free=np.asarray([ex.field_from_currents(p,qxy,qcur) for p in points])
    center=np.asarray([ex.field_from_currents(p,xy,cur) for p in points])
    _,mesh=gs.raw_probes(root,job)
    regions=er.source_rows(result)
    def pair(z):return [[float(x.real),float(x.imag)] for x in z]
    rings=[]
    for i,r in enumerate(gs.RADII):
        sl=slice(i*gs.ANGLES,(i+1)*gs.ANGLES)
        rings.append(dict(radius_m=r/1000,free_vs_direct=ex.compare(free[sl],direct[sl])))
    return dict(case=case,layers=order,job=job,mesh=mesh,proof=proof,current_checks=checks,
        metal_elements=len(xy),regions=regions,total_loss_W_per_m=sum(r["loss_W_per_m"] for r in regions),
        free_vs_direct=ex.compare(free,direct),centroid_vs_three_point=ex.compare(center,free),rings=rings,
        samples=[dict(x_mm=float(p[0]*1000),y_mm=float(p[1]*1000),
                      direct_peak_T=pair(d),open_frozen_peak_T=pair(f)) for p,d,f in zip(points,direct,free)])


def compare(a,b):
    assert a["case"]==b["case"]
    old=job_for(a["case"],a["layers"]);new=job_for(b["case"],b["layers"])
    assert a["job"]==old and b["job"]==new
    old["solver"]["iabc_layers"]=new["solver"]["iabc_layers"]
    assert old==new,"Only IABC order may change"
    r=pilot.compare(a,b,f"{a['case']} n{a['layers']} -> n{b['layers']}")
    r.update(case=a["case"],from_layers=a["layers"],to_layers=b["layers"],
        max_region_current_delta_A=max(x["current_delta_A_rms"] for x in r["regions"]),
        max_region_loss_delta_percent=max(100*abs(x["loss_delta_W_per_m"])/max(1e-12,x["reference_loss_W_per_m"]) for x in r["regions"]),
        total_loss_delta_percent=100*abs(a["total_loss_W_per_m"]/b["total_loss_W_per_m"]-1))
    r["max_ring_direct_delta_percent"]=max(x["direct_peak_T"]["vector_delta_percent"] for x in r["rings"])
    r["max_ring_free_delta_percent"]=max(x["open_frozen_peak_T"]["vector_delta_percent"] for x in r["rings"])
    r["layer_order_diagnostic_passed"]=max(r["max_ring_direct_delta_percent"],r["max_ring_free_delta_percent"],
        r["max_region_loss_delta_percent"])<=SCREEN
    return r


def summarize(repo,root,out):
    receipts=[er.pinned(repo,SOURCE_RUN,SOURCE_SHA,SUMMARY_PIN,root/"matrix-summary")]
    summary=gs.read(root/"matrix-summary/result.json")
    assert summary["schema"]=="ipb-iabc-geometry-matrix-v1" and not summary["full_validation_passed"]
    rows=[];comparisons=[]
    for case,pin in PINS.items():
        receipts.append(er.pinned(repo,SOURCE_RUN,SOURCE_SHA,pin,root/(case+"-n7")))
        r=[analyze(root/f"{case}-n{n}",case,n) for n in ORDERS]
        archived,=[v for v in summary["cases"] if v["case"]==case]
        assert archived["job"]==r[1]["job"] and archived["proof"]==r[1]["proof"]
        for key in ("direct_peak_T","open_frozen_peak_T"):
            np.testing.assert_allclose(er.samples(archived,key),er.samples(r[1],key),rtol=1e-10,atol=1e-14)
        rows.extend(r);comparisons.extend(compare(a,b) for a,b in zip(r,r[1:]))
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-iabc-layer-sensitivity-v1",source_artifacts=receipts,
        cases=rows,comparisons=comparisons,new_real_solves=len(NEW_CASES),full_validation_passed=False,
        threshold_percent=SCREEN,limitations=["Two triangle configurations only, not full geometry matrix",
            "Only layer order is changed as an input; actual air/metal meshes can differ",
            "Fixed temperatures, 20 kA RMS, 50 Hz, h_metal=2 mm, h_air=62.5 mm, R=12 m",
            "No spatial convergence, continuous maxima, fault or structural acceptance"]))
    lines=["# IABC layer-order sensitivity","",
           "| Comparison | Max ring direct % | Max ring reconstructed % | Max current delta A RMS | Max region loss delta % | Screen |",
           "|---|---:|---:|---:|---:|---|"]
    for r in comparisons:
        lines.append(f"| {r['comparison']} | {r['max_ring_direct_delta_percent']:.6g} | {r['max_ring_free_delta_percent']:.6g} | {r['max_region_current_delta_A']:.6g} | {r['max_region_loss_delta_percent']:.6g} | {r['layer_order_diagnostic_passed']} |")
    lines+=["","New real FEMM solutions, old seven-layer baselines independently replayed. No full validation or user-mode change."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","summarize"));p.add_argument("--case",choices=NEW_CASES)
    p.add_argument("--repo");p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":
        if not a.case:p.error("case required")
        a.root.mkdir(parents=True,exist_ok=False);gs.dump(a.root/"job.json",job_for(*NEW_CASES[a.case]))
    else:
        if not a.repo or not a.out:p.error("repo and out required")
        summarize(a.repo,a.root,a.out)
