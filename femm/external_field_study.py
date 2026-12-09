#!/usr/bin/env python3
"""Separate exterior-air and boundary sensitivity study for four-angle IPB.

The previous 24-solve study is not a convergence proof for B outside the shell.
Six controlled states for each layout and shell connection:
first refine only external air, then enlarge the domain at fixed air setting,
then refine metal once more at the largest radius.
"""
from __future__ import annotations
import argparse
import itertools
from pathlib import Path
import geometry_study as gs

SHAPE="four_angles"
# label, metal mm, external air mm, boundary mm
STATES=(
    ("base",2,250,12000),
    ("air125",2,125,12000),
    ("air62",2,62.5,12000),
    ("radius18",2,62.5,18000),
    ("radius24",2,62.5,24000),
    ("metal1",1,62.5,24000),
)
PAIRS=(
    ("air125","base","external air 250 -> 125 mm"),
    ("air62","air125","external air 125 -> 62.5 mm"),
    ("radius18","air62","boundary 12 -> 18 m"),
    ("radius24","radius18","boundary 18 -> 24 m"),
    ("metal1","radius24","metal 2 -> 1 mm"),
)

def key(layout,mode,state):
    return f"{SHAPE}-{layout}-{mode}-{state}"

def job_for(layout,mode,state):
    label,h,air,r=next(v for v in STATES if v[0]==state)
    job=gs.make_job(SHAPE,layout,mode,h)
    job["solver"].update(external_air_mesh_mm=air,outer_radius_mm=r)
    return job

def prepare(root,layout,mode):
    for state,*_ in STATES:
        folder=root/key(layout,mode,state)
        folder.mkdir(parents=True,exist_ok=True)
        gs.dump(folder/"job.json",job_for(layout,mode,state))
        print(folder.name,flush=True)

def summary(root,out):
    expected={key(l,m,state):(l,m,state,h,air,r)
              for l,m,(state,h,air,r) in itertools.product(gs.LAYOUTS,gs.MODES,STATES)}
    found={}
    for f in root.rglob("ipb_result.json"):
        assert f.parent.name not in found, f"Duplicate result: {f.parent.name}"
        found[f.parent.name]=f.parent
    assert set(found)==set(expected), f"Missing {sorted(set(expected)-set(found))}; extra {sorted(set(found)-set(expected))}"
    rows=[]
    for name,(l,m,state,h,air,r) in expected.items():
        row=gs.check_case(found[name],SHAPE,l,m,h,expected_job=job_for(l,m,state),case_name=name)
        row.update(state=state,external_air_mesh_mm=air,boundary_radius_m=r/1000)
        prior=found[name]/"resume_provenance.json"
        if prior.is_file():
            record=gs.read(prior)
            assert record["case"]==name and isinstance(record["reused_from_workflow_run_id"],int)
            row["reused_from_workflow_run_id"]=record["reused_from_workflow_run_id"]
            if "source_provenance" in record:
                from study_publication import check_upstream
                check_upstream(dict(source_provenance=record["source_provenance"],
                                    source_run_id=record["reused_from_workflow_run_id"],
                                    source_run_attempt=record["reused_from_workflow_run_attempt"],
                                    source_commit_sha=record["source_commit_sha"]),"external-resume")
                row["reused_from_workflow_run_attempt"]=record["reused_from_workflow_run_attempt"]
                row["resume_provenance"]=record
        rows.append(row)
    by_id={v["case"]:v for v in rows}
    comparisons=[]
    for l,m in itertools.product(gs.LAYOUTS,gs.MODES):
        for state,prev,what in PAIRS:
            a,b=by_id[key(l,m,state)],by_id[key(l,m,prev)]
            # Normalize changes by the finer/newer state's peak.
            c=gs.mesh_compare(b,a)
            c.update(layout=l,mode=m,change=what,from_state=prev,to_state=state)
            comparisons.append(c)
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-external-field-sensitivity-v1","cases":rows,
         "comparisons":comparisons,"screen_percent":gs.SCREEN_PERCENT,"probes_mm":gs.points(),
         "limitations":["four-angle geometry only","interior air mesh unchanged",
                        "outer air and domain settings can also affect generated mesh elsewhere",
                        "zero magnetic vector potential at finite boundary",
                        "sampled ring extrema, not continuous maxima",
                        "diagnostic 1% criterion, not proof of convergence"]})
    lines=["# IPB: sensitivity of the external magnetic field","",
           "24 nominal FEMM solves; four-angle conductor; 20 kA RMS, 50 Hz, fixed 105/95 C.",
           "Exterior air and boundary changed separately; final state also refines metal.",
           "B is RMS vector magnitude, sampled directly on 24 angles per ring at 3/4/5 m.",
           "Interior air mesh remains fixed; the numerical mesh can change outside the targeted region.","",
           "| Layout | Shells | State | Metal mm | Exterior air mm | Radius m | Elements | Total loss W/m | Bmax 3m mT | Bmax 4m mT | Bmax 5m mT |",
           "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for v in rows:
        a=v["external_rings"]
        lines.append(f"| {v['layout']} | {v['mode']} | {v['state']} | {v['mesh_mm']} | {v['external_air_mesh_mm']} | {v['boundary_radius_m']} | {v['mesh']['elements']} | {v['losses_W_per_m']['total']:.4f} | {a[0]['max_mT']:.7f} | {a[1]['max_mT']:.7f} | {a[2]['max_mT']:.7f} |")
    lines+=["","Reused and revalidated cases: "+str(sum("reused_from_workflow_run_id" in row for row in rows))+" of 24.","","## Controlled changes","",
            "Changes are old minus new, normalized by the new state. Field delta is worst point difference divided by the new global peak.",
            "PASS is a diagnostic for integrated region losses and external sample magnitudes only.","",
            "| Layout | Shells | Change | Total loss delta % | Worst region loss delta % | Field delta / peak % | Absolute max field delta uT | Screen |",
            "|---|---|---|---:|---:|---:|---:|---|"]
    for c in comparisons:
        lines.append(f"| {c['layout']} | {c['mode']} | {c['change']} | {c['loss_delta_percent']['total']:.6g} | {c['max_region_loss_delta_percent']:.6g} | {c['external_delta_relative_to_max_reference_percent']:.6g} | {1000*c['max_sample_delta_mT']:.6g} | {'PASS' if c['loss_field_screen_pass'] else 'REVIEW'} |")
    lines+=["","A passing increment does not guarantee an asymptotic limit. Assess the air, boundary and final metal increments independently.",
            "The circular conductor has not been repeated in this sensitivity study. No local force density, temperature field or industrial validation is claimed."]
    report="\n".join(lines)+"\n"
    (out/"REPORT.md").write_text(report,encoding="utf-8")
    print(report,flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--layout",choices=gs.LAYOUTS)
    p.add_argument("--mode",choices=gs.MODES)
    p.add_argument("--out",type=Path,default=Path("external-field-report"))
    a=p.parse_args()
    if a.task=="prepare":
        if a.layout is None or a.mode is None:p.error("--layout and --mode required")
        prepare(a.root,a.layout,a.mode)
    else:summary(a.root,a.out)

if __name__=="__main__":main()
