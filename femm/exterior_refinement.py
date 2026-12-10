#!/usr/bin/env python3
"""Controlled follow-up to the independent exterior current replay.

Three new solves export metal current and external probes from the SAME
solution. A pinned h2 baseline and replay distinguish direct field changes
from changes of the frozen current distribution.
"""
from __future__ import annotations
import argparse
import hashlib
import math
from pathlib import Path
import subprocess
import sys

import exterior_current_replay as ex
import force_study as fs
import fault_force_study as ff
import geometry_study as gs
import workflow_artifacts as wa

BASE_CASE = "four_angles-row-bonded-h2"
STATES = {"air62": (2,62.5,12000), "radius24": (2,62.5,24000), "metal1": (1,None,12000)}
REPLAY_RUN = 48620599487
REPLAY_SHA = "b2ae73424b8ae52950c3563553a2e5ea0c6b14b5"
REPLAY_PIN = ("exterior-current-replay-1",16442325279,"a9008d8674d61966221c65baca9e49e9ba5bac224dd7c9291eff907c019727b3")


def job_for(state):
    h, air, radius = STATES[state]
    j = gs.make_job("four_angles","row","bonded",h)
    j["solver"].update(outer_radius_mm=radius,force_density_export=True)
    if air is not None:
        j["solver"]["external_air_mesh_mm"] = air
    return j


def pinned(repo, run_id, commit, pin, destination):
    name, artifact_id, sha = pin
    run = wa.fetch_run(repo, run_id, 1)
    wa.check_run(run, repo)
    assert run["id"] == run_id and run["run_attempt"] == 1 and run["head_sha"] == commit
    wa.require_current(run, repo)
    selected = wa.select_artifact(run, repo, wa.list_artifacts(repo,run_id),name)
    assert selected["id"] == artifact_id and selected["digest"] == "sha256:"+sha
    meta = wa.download_artifact(run,repo,[selected],name,destination)
    wa.require_current(run,repo)
    return dict(meta,run_id=run_id,run_attempt=1,source_commit_sha=commit,
                url=f"https://github.com/{repo}/actions/runs/{run_id}/attempts/1")


def validate_raw(root, job):
    assert gs.read(root/"job.json") == job
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(root),"--check-only"],check=True)
    data = gs.read(root/"ipb_result.json")
    assert data["job"] == job
    return data["result"]


def source_rows(result):
    return [dict(region=r["region"],phase=r["phase"],
                 I_rms_re_A=r["I_re_peak_A"]/math.sqrt(2),
                 I_rms_im_A=r["I_im_peak_A"]/math.sqrt(2),
                 loss_W_per_m=r["P_W_per_m"])
            for r in result["regions"]]


def sample_row(p,d,b,u):
    def pair(v):
        return [[float(z.real),float(z.imag)] for z in v]
    return dict(x_mm=float(p[0]*1000),y_mm=float(p[1]*1000),
                direct_peak_T=pair(d),disk_peak_T=pair(b),open_frozen_peak_T=pair(u))


def fresh(state,root):
    import numpy as np
    job=job_for(state)
    result=validate_raw(root,job)
    mode=job["electrical"]["mode"]
    xy,tri,cur,checks=ex.read_elements(root/f"force_elements_{mode}.csv",result)
    points=np.asarray(gs.points())*1e-3
    direct=ex.read_direct(root/f"external_{mode}.csv",gs.points())
    radius=job["solver"]["outer_radius_mm"]*1e-3
    qxy=((2/3)*tri+(tri.sum(axis=1)[:,None,:]-tri)/6).reshape(-1,2)
    qcur=np.repeat(cur/3,3)
    disk=np.asarray([ex.field_from_currents(p,xy,cur,radius) for p in points])
    disk3=np.asarray([ex.field_from_currents(p,qxy,qcur,radius) for p in points])
    open3=np.asarray([ex.field_from_currents(p,qxy,qcur) for p in points])
    _,mesh=gs.raw_probes(root,job)
    return dict(case=state,job=job,mesh=mesh,metal_elements=len(xy),radius_m=radius,
                current_checks=checks,regions=source_rows(result),
                disk_vs_direct=ex.compare(disk3,direct),
                centroid_vs_three_point=ex.compare(disk,disk3),
                open_vs_disk=ex.compare(open3,disk3),
                samples=[sample_row(p,d,b,u) for p,d,b,u in zip(points,direct,disk3,open3)])


def samples(row,key):
    import numpy as np
    points=gs.points()
    assert len(row["samples"])==len(points)
    for s,(x,y) in zip(row["samples"],points):
        assert abs(s["x_mm"]-x)<1e-5 and abs(s["y_mm"]-y)<1e-5
    values=np.asarray([[[float(z[0]),float(z[1])] for z in s[key]] for s in row["samples"]])
    assert values.shape==(len(points),2,2) and np.isfinite(values).all()
    return values[:,:,0]+1j*values[:,:,1]


def compare_sources(old,new):
    a={(r["region"],r["phase"]):r for r in old}
    b={(r["region"],r["phase"]):r for r in new}
    assert set(a)==set(b) and len(a)==6
    rows=[]
    for k in sorted(a):
        x,y=a[k],b[k]
        ci=lambda r:complex(r["I_rms_re_A"],r["I_rms_im_A"])
        rows.append(dict(region=k[0],phase=k[1],
                         current_delta_A_rms=abs(ci(x)-ci(y)),reference_current_A_rms=abs(ci(y)),
                         loss_delta_W_per_m=x["loss_W_per_m"]-y["loss_W_per_m"],
                         reference_loss_W_per_m=y["loss_W_per_m"]))
    return rows


def compare_states(old,new,label):
    keys=("direct_peak_T","disk_peak_T","open_frozen_peak_T")
    row=dict(comparison=label,regions=compare_sources(old["regions"],new["regions"]),rings=[])
    for key in keys:
        row[key]=ex.compare(samples(old,key),samples(new,key))
    for i,r in enumerate(gs.RADII):
        sl=slice(i*gs.ANGLES,(i+1)*gs.ANGLES)
        row["rings"].append(dict(radius_m=r/1000,
            **{key:ex.compare(samples(old,key)[sl],samples(new,key)[sl]) for key in keys}))
    return row


def force_comparison(old,new):
    groups=ex.force_change(ex.row_vectors(old["regions"]),ex.row_vectors(new["regions"]))
    profiles=ex.force_change(ex.row_vectors(old["profiles"]),ex.row_vectors(new["profiles"]))
    sectors=ff.compare_sectors(old,new,1)
    # All 12 profile vectors in this nominal case are substantial. Preserve
    # separate mean and harmonic norms, and absolute changes of phase totals.
    max_profile=max(q["relative_percent"] for q in profiles)
    sector_percent=[q["relative_percent"] for r in sectors for q in r["components"]]
    assert all(q is not None for q in sector_percent)
    return dict(region_changes=groups,profile_changes=profiles,sectors=sectors,
                max_profile_change_percent=max_profile,max_sector_L1_change_percent=max(sector_percent),
                profile_sector_diagnostic_pass=max(max_profile,*sector_percent)<=5,
                diagnostic_threshold_percent=5,
                resultant_screen="not evaluated: near cancellation; absolute N/m retained")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--case",choices=STATES)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path)
    p.add_argument("--repo")
    a=p.parse_args()
    if a.task=="prepare":
        if a.case is None:p.error("--case required")
        a.root.mkdir(parents=True,exist_ok=False)
        gs.dump(a.root/"job.json",job_for(a.case))
        return
    if a.out is None or a.repo is None:p.error("--out and --repo required")
    a.out.mkdir(parents=True,exist_ok=False)
    work=a.out.parent/"pinned-baseline"
    work.mkdir(exist_ok=False)
    force_pin=next(x for x in ex.PINNED[ex.FORCE_RUN] if x[0]==f"force-raw-{BASE_CASE}-1")
    origin=[pinned(a.repo,ex.FORCE_RUN,ex.SOURCE_SHA,force_pin,work/"force-h2"),
            pinned(a.repo,REPLAY_RUN,REPLAY_SHA,REPLAY_PIN,work/"replay")]
    old=gs.read(work/"replay"/"result.json")
    assert old["schema"]=="ipb-exterior-current-replay-v1"
    base,=[q for q in old["cases"] if q["case"]==BASE_CASE]
    assert base["core_solutions_equal"] is True
    baseline_result=validate_raw(work/"force-h2",fs.job_for("four_angles","row","bonded",2))
    assert ex.sha256(work/"force-h2"/"field_bonded.csv")==base["raster_sha256"]
    base["regions"]=source_rows(baseline_result)
    actual={state:fresh(state,a.root/state) for state in STATES}
    comparisons=[compare_states(base,actual["air62"],"air 250 -> 62.5 mm at R=12 m"),
                 compare_states(actual["air62"],actual["radius24"],"R 12 -> 24 m at air=62.5 mm"),
                 compare_states(base,actual["metal1"],"metal 2 -> 1 mm at R=12 m, air=250 mm")]
    fs.process(work/"force-h2",a.out/"force-h2")
    fs.process(a.root/"metal1",a.out/"force-h1")
    f2=gs.read(a.out/"force-h2"/"force-study.json")
    f1=gs.read(a.out/"force-h1"/"force-study.json")
    force=force_comparison(f2,f1)
    data=dict(schema="ipb-exterior-refinement-v1",source_artifacts=origin,
              baseline=base,cases=list(actual.values()),comparisons=comparisons,
              nominal_force_refinement=force,
              limitations=["One four-angle row bonded geometry only",
                           "Finite disk idealization and frozen open field, not a self-consistent open solution",
                           "Separate one-factor increments, not an asymptotic limit",
                           "Nominal 20 kA, fixed temperatures; sector and profile loads, not stresses or corner maxima"])
    gs.dump(a.out/"result.json",data)
    lines=["# Controlled exterior-field and nominal force refinement","",
           "Same-solve current and direct field exports; h2 baseline independently pinned.","",
           "| State | Metal elements | Disk/direct vector % | Disk/direct magnitude % | Open/disk vector % |",
           "|---|---:|---:|---:|---:|"]
    for row in [base,*actual.values()]:
        lines.append(f"| {row['case']} | {row['metal_elements']} | {row['disk_vs_direct']['vector_delta_percent']:.6g} | {row['disk_vs_direct']['magnitude_delta_percent']:.6g} | {row['open_vs_disk']['vector_delta_percent']:.6g} |")
    lines += ["","| Controlled change | Direct vector % | Disk vector % | Frozen open vector % | Largest region current shift A RMS |",
              "|---|---:|---:|---:|---:|"]
    for q in comparisons:
        lines.append(f"| {q['comparison']} | {q['direct_peak_T']['vector_delta_percent']:.6g} | {q['disk_peak_T']['vector_delta_percent']:.6g} | {q['open_frozen_peak_T']['vector_delta_percent']:.6g} | {max(r['current_delta_A_rms'] for r in q['regions']):.6g} |")
    lines += ["",f"Nominal force h2 -> h1: maximum individual profile change {force['max_profile_change_percent']:.6g}%; maximum sector L1 change {force['max_sector_L1_change_percent']:.6g}%.",
              f"5% profile/sector diagnostic passed: {force['profile_sector_diagnostic_pass']}.",
              "Phase resultant relative accuracy not established; absolute changes retained.",
              "A successful run records diagnostics; the 1% exterior-field and 5% force criteria are not automatically declared passed.",
              "",*("- "+x for x in data["limitations"])]
    (a.out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    main()
