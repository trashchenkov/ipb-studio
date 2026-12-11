#!/usr/bin/env python3
"""Independent history audit of four actual fixed-wall IPB cases at t*=30.

Diagnose thermal time scales and precisely locate temperature excursions.
Do not fit a settling time, extrapolate steady heat transfer or change any
physical acceptance criterion. No additional CFD solve is required.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_ipb_dimensional_startup as start
import openfoam_ipb_dimensional_continuation as cont
import openfoam_ipb_window_diagnostic as windows
import openfoam_kg_properties as prop
import cfd_wall_transfer as transfer

SOURCE_RUN=48723878824
SOURCE_SHA="7d6c5df576a9467e7dc4ab8e41ab009f45ecf6fb"
PINS={
 "circular-bridge":(
  ("ipb-window-raw-circular-bridge-1",16491548036,"7693d34e3cd87c75eeadf1269dbac756f2c761bb03bdb70db044fb28169cba5e"),
  ("ipb-window-report-circular-bridge-1",16491502972,"9649e88876b67f9037deccdbca4a5a82ee12019323e6d862d24d2df3a3a19f3a")),
 "circular-physical":(
  ("ipb-window-raw-circular-physical-1",16492233917,"a28fd15e77b295368aa74ba6e523e874488c5a103e9e4f87de1437bfc93cc49c"),
  ("ipb-window-report-circular-physical-1",16491708218,"ba055e925e2ed94ccad02e78ded7f697fc15ec479e71b762f8eb0873863c6bd4")),
 "angles-bridge":(
  ("ipb-window-raw-angles-bridge-1",16492871149,"5dcfdcab283c4b16264ef3433a73102e0e97459c8bbb98086b7a822492a6d8e8"),
  ("ipb-window-report-angles-bridge-1",16492811423,"4c867b8cb411cb9650d21902ea5f101e05e215042b371adaf6a2063a2495e75a")),
 "angles-physical":(
  ("ipb-window-raw-angles-physical-1",16491883819,"cc833dc213f9563f4e2c986e5793591c7ab4076c13c881c6418ee3c879bdadc7"),
  ("ipb-window-report-angles-physical-1",16491709211,"61c08b044409d49ce45e81812febc085077376e818fc0f4b78ac2095cfab3314"))
}
require=transfer.require


def excursion(T,centers,owner_hot,owner_cold,c,t):
    require(T.ndim==1 and centers.shape[0]==len(T) and np.isfinite(T).all(),"Invalid cell field")
    tol=.005*c["delta_T_K"];lo,hi=c["Tcold_K"],c["Thot_K"]
    def point(i):
        return dict(cell=int(i),xy_m=centers[i,:2].tolist(),temperature_K=float(T[i]),
                    hot_wall_owner=int(i) in owner_hot,cold_wall_owner=int(i) in owner_cold)
    return dict(time_freefall=t,minimum=point(np.argmin(T)),maximum=point(np.argmax(T)),
                below_wall_cells=int(np.count_nonzero(T<lo)),above_wall_cells=int(np.count_nonzero(T>hi)),
                below_screen_cells=int(np.count_nonzero(T<lo-tol)),above_screen_cells=int(np.count_nonzero(T>hi+tol)),
                lower_excursion_K=max(0.,lo-float(T.min())),upper_excursion_K=max(0.,float(T.max())-hi),
                screen_tolerance_K=tol)


def time_scales(job,last,window):
    c=job["conditions"];dt=c["delta_T_K"];unit=c["freefall_time_s"]
    diff=c["gap_m"]**2/c["alpha_mean_m2_s"]
    mass=last["mass_kg_per_m"];cv=prop.CP-prop.R
    sensible=mass*cv*dt
    hot,cold=(window["statistics"][k]["mean"] for k in ("hot_W_per_m","cold_W_per_m"))
    net=hot-cold
    scale=sensible/abs(net) if abs(net)>1e-12 else None
    return dict(freefall_time_s=unit,elapsed_time_s=last["time_s"],gap_diffusion_time_s=diff,
                gap_diffusion_time_freefall=diff/unit,
                elapsed_over_diffusion=last["time_s"]/diff,
                mass_cv_deltaT_J_per_m=sensible,last_window_net_into_gas_W_per_m=net,
                sensible_energy_over_abs_net_s=scale,
                sensible_energy_over_abs_net_freefall=None if scale is None else scale/unit,
                interpretation="Dimensional scales only; not a prediction of the settling time")


def audit(repo,case,root,out):
    root.mkdir(parents=True,exist_ok=False);raw=root/"raw";report=root/"report"
    a,b=PINS[case]
    receipts=[transfer.pinned(repo,SOURCE_RUN,SOURCE_SHA,"IPB fixed-wall heat-flow window diagnostics",a,raw),
              transfer.pinned(repo,SOURCE_RUN,SOURCE_SHA,"IPB fixed-wall heat-flow window diagnostics",b,report)]
    r=gs.read(report/"result.json");j=gs.read(raw/"job.json")
    require(r["schema"]=="ipb-fixed-wall-window-diagnostic-v1" and r["case"]==case and r["job"]==j
            and r["stationary_confirmed"] is r["coefficient_accepted"] is False,"Wrong source")
    require(start.static_hashes(raw)==r["static_sha256"] and start.all_saved_hashes(raw)==r["saved_sha256"],"Source manifest mismatch")
    for k,v in start.parameters(case).items():cont.close(j[k],v)
    with np.load(raw/"mesh.npz",allow_pickle=False) as m:
        area,centers,owners=(m[k].copy() for k in ("cell_area","cell_centers","owners"))
    owner={}
    for patch in ("hot","cold"):
        p=j["patches"][patch];owner[patch]=set(map(int,owners[p["start"]:p["start"]+p["count"]]))
    rows=[];extrema=[]
    times=of.time_dirs(raw)
    require(len(times)==len(r["snapshots"])==55,"Incomplete saved trajectory")
    for (t,folder),saved in zip(times,r["snapshots"]):
        h,f=windows.stats_row(raw,j,t,folder,area,centers)
        cont.close(h,saved)
        rows.append(h)
        extrema.append(excursion(f["T_K"],centers,owner["hot"],owner["cold"],j["conditions"],h["time_freefall"]))
    with np.load(report/"field.npz",allow_pickle=False) as saved:
        require(set(saved.files)==set(f),"Wrong final field keys")
        for k,v in f.items():np.testing.assert_array_equal(saved[k],v)
    natives=[]
    for stage in r["stages"]:
        t,folder=cont.at(raw,j,stage["end_freefall"])
        h,_=windows.stats_row(raw,j,t,folder,area,centers)
        cont.close(h,stage["last_snapshot"])
        native=cont.native_saved(raw,j,h,folder)
        cont.close(native,stage["native_wall_gradient"])
        natives.append(native)
    diagnostic=windows.screen(rows,j,natives)
    cont.close(diagnostic,r["diagnostics"])
    scale=time_scales(j,rows[-1],diagnostic["windows"][-1])
    worst_low=max(extrema,key=lambda v:v["lower_excursion_K"])
    worst_high=max(extrema,key=lambda v:v["upper_excursion_K"])
    result=dict(schema="ipb-window-history-audit-v1",case=case,source_artifacts=receipts,job=j,
        source_replayed=True,snapshots=len(rows),time_scales=scale,diagnostics=diagnostic,
        worst_lower=worst_low,worst_upper=worst_high,
        snapshots_outside_temperature_screen=sum(bool(v["below_screen_cells"] or v["above_screen_cells"]) for v in extrema),
        temperature_excursions=extrema,stationary_confirmed=False,coefficient_accepted=False)
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    print(f"{case}: elapsed {scale['elapsed_time_s']:.7g} s; diffusion scale {scale['gap_diffusion_time_s']:.7g} s; "
          f"net {scale['last_window_net_into_gas_W_per_m']:.7g} W/m; "
          f"lower/upper excursions {worst_low['lower_excursion_K']:.7g}/{worst_high['upper_excursion_K']:.7g} K; "
          f"outside-screen snapshots {result['snapshots_outside_temperature_screen']}",flush=True)


def summary(root,out):
    results=[]
    for case in PINS:
        r=gs.read(root/case/"result.json")
        require(r["case"]==case and r["source_replayed"] and r["stationary_confirmed"] is r["coefficient_accepted"] is False,"Wrong audit")
        results.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-window-history-audit-summary-v1",cases=results,stationary_confirmed=False,coefficient_accepted=False))
    lines=["# Independent IPB window history audit","",
        "| Case | Elapsed s | Diffusion scale s | Net heat into gas W/m | Max lower excursion K | Max upper excursion K | Snapshots outside temperature screen |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for r in results:
        s=r["time_scales"]
        lines.append(f"| {r['case']} | {s['elapsed_time_s']:.6g} | {s['gap_diffusion_time_s']:.6g} | {s['last_window_net_into_gas_W_per_m']:.6g} | {r['worst_lower']['lower_excursion_K']:.6g} | {r['worst_upper']['upper_excursion_K']:.6g} | {r['snapshots_outside_temperature_screen']} |")
    lines+=["","Diffusion and sensible-energy scales are not settling times. Temperature excursions are measured on saved cells only; no cause is assigned without a separate numerical/physical check."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("audit","summary"));p.add_argument("--repo");p.add_argument("--case",choices=PINS)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="audit":
        if not a.repo or not a.case:p.error("repo and case required")
        audit(a.repo,a.case,a.root,a.out)
    else:summary(a.root,a.out)
