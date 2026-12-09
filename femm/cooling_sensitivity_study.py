#!/usr/bin/env python3
"""One-at-a-time thermal sensitivity at the converged distributed Joule load.

Electrical sources are frozen separately for each previously verified surface
case. Nonlinear radiation and temperature-dependent gap convection are
re-solved; no new electromagnetic feedback is claimed in this screening.
"""
from __future__ import annotations
import argparse
import copy
import math
from pathlib import Path
import geometry_study as gs
import thermal_field_study as tf
import coupled_thermal_field_study as ct
import gap_radiation as rad
from publish_coupled_thermal_field_study import verify_final

SOURCE_RUN=47354845145
SOURCE_SHA="e9b3a3d0539b9bad216cee276b1a0b8e080d144d"
BASES=("circular-bonded-surface","four_angles-bonded-surface","four_angles-isolated-surface")
BASE_SETTINGS={**tf.SETTINGS,"gap_convection_multiplier":1.0}
VARIANTS={
    "reference":{},
    "outside_h5":{"h_out_W_m2K":5.0},
    "outside_h20":{"h_out_W_m2K":20.0},
    "outer_eps03":{"eps_shell_outer":.3},
    "outer_eps09":{"eps_shell_outer":.9},
    "conductor_eps01":{"eps_conductor":.1},
    "inner_shell_eps01":{"eps_shell_inner":.1},
    "gap_half":{"gap_convection_multiplier":.5},
    "gap_double":{"gap_convection_multiplier":2.0},
    "ambient40":{"ambient_C":40.0}
}
TOL_K=.05
GAP_TOL=.002
RELAX=.75
MAX_ITER=20

def settings_for(case):
    assert case in VARIANTS
    return {**BASE_SETTINGS,**VARIANTS[case]}

def gap_k(g,temperatures,settings):
    rc=g["conductor_outer_diameter_mm"]/2000
    rs=g["shell_outer_diameter_mm"]/2000-g["shell_wall_mm"]/1000
    h=ct.h_agrawal(temperatures["conductor_C"]-temperatures["shell_C"],2*rc)
    return max(settings["cavity_k_W_mK"],settings["gap_convection_multiplier"]*h*rc*math.log(rs/rc))

def radiation_for(exchange,settings):
    import numpy as np
    from scipy.linalg import block_diag
    ng=exchange["groups_per_phase"];A=exchange["lengths_m"];F=exchange["view_factors_by_phase"]
    eps=[settings["eps_conductor"]]*(ng-1)+[settings["eps_shell_inner"]]
    M=block_diag(*(rad.radiosity_matrix(np.array(A[k*ng:(k+1)*ng]),np.array(F[k]),eps) for k in range(3)))
    return {**exchange,"radiation_matrix":M}

def source(folder,base):
    import numpy as np
    r=ct.verify_result(gs.read(folder/"result.json"))
    assert r["case"]==base and base in BASES and r["cooling"]=="surface"
    g=r["final_job"]["geometry"]
    ray=rad.trace(g) if r["shape"]=="four_angles" else None
    verify_final(r,folder,ray)
    with np.load(folder/"thermal-field.npz",allow_pickle=False) as f:
        xy,tri,grp,T,q=[f[k] for k in ("xy_m","triangles","groups","T_C","q_W_m3")]
    area,*_=tf.mesh_geometry(xy,tri);edges,eg=tf.exterior_edges(tri,grp)
    assert set(eg)=={11,12,13}
    ex=rad.build(xy,tri,grp,g,tf.SETTINGS,ray)
    return r,(xy,tri,grp,area,q,edges,eg,ex)

def solve_case(r,mesh,variant):
    import numpy as np
    xy,tri,grp,area,q,edges,eg,base_exchange=mesh
    settings=settings_for(variant);g=r["final_job"]["geometry"]
    exchange=radiation_for(base_exchange,settings)
    used=copy.deepcopy(r["history"][-1]["computed_temperatures_C"]);history=[]
    for n in range(1,MAX_ITER+1):
        ks={p:gap_k(g,used[p],settings) for p in "ABC"}
        k=np.where(grp<20,settings["metal_k_W_mK"],settings["cavity_k_W_mK"])
        for i,p in enumerate("ABC",1):k[grp==40+i]=ks[p]
        sol=tf.thermal_solve(xy,tri,k,q,edges,settings["ambient_C"],settings["h_out_W_m2K"],settings["eps_shell_outer"],exchange)
        T=sol["T_C"];rows=[]
        for i,p in enumerate("ABC",1):
            for group,region in ((i,"main"),(10+i,"shell")):
                mask=grp==group
                stats=tf.group_stats(T,tri,area,mask)
                power=float(sol["source_W_per_m"][mask].sum())
                rows.append({"phase":p,"region":region,"group":group,"loss_W_per_m":power,**stats})
        new=ct.temperatures(rows)
        dT=ct.differences(used,new);dk=max(abs(gap_k(g,new[p],settings)/ks[p]-1) for p in "ABC")
        history.append({"iteration":n,"input_temperatures_C":copy.deepcopy(used),"computed_temperatures_C":new,
                        "temperature_residual_K":dT,"gap_k_relative_residual":dk,"gap_k_W_mK_by_phase":ks})
        if dT<=TOL_K and dk<=GAP_TOL:break
        used={p:{k:used[p][k]+RELAX*(new[p][k]-used[p][k]) for k in ("conductor_C","shell_C")} for p in "ABC"}
    else:raise RuntimeError(f"Cooling sensitivity did not converge: {variant}")
    balances=[];P=sol["internal_radiation_W_per_m"];ng=exchange["groups_per_phase"]
    for i,p in enumerate("ABC",1):
        loss=float(sol["source_W_per_m"][grp%10==i].sum())
        cv=float(sol["conv_W_per_m"][eg==10+i].sum());rd=float(sol["rad_W_per_m"][eg==10+i].sum())
        v=P[(i-1)*ng:i*ng]
        assert abs(float(v.sum()))<1e-7*max(1,float(np.abs(v).sum()))
        residual=abs(cv+rd-loss)/max(1,loss);assert residual<1e-6
        balances.append({"phase":p,"source_W_per_m":loss,"outer_convection_W_per_m":cv,"outer_radiation_W_per_m":rd,
                         "internal_radiation_net_W_per_m":float(v.sum()),"relative_residual":residual})
    assert all(settings["ambient_C"]-1e-6<=v["min_C"]<=v["mean_C"]<=v["max_C"]<=200 for v in rows)
    for a,b in zip(rows,r["history"][-1]["regions"]):
        assert (a["phase"],a["region"])==(b["phase"],b["region"])
        assert abs(a["loss_W_per_m"]-b["mapped_loss_W_per_m"])<1e-7*max(1,b["mapped_loss_W_per_m"])
    return {"case":variant,"settings":settings,"history":history,"regions":rows,"phase_heat_balance":balances,
            "radiation_group_labels":exchange["labels"],"internal_radiation_W_per_m":P.tolist(),
            "total_loss_W_per_m":sum(a["loss_W_per_m"] for a in rows),"converged":True}

def maxes(r):
    return {k:max(v["max_C"] for v in r["regions"] if v["region"]==k) for k in ("main","shell")}

def verify(data):
    assert data["schema"]=="ipb-cooling-sensitivity-v1"
    if "source_provenance" in data:
        from study_publication import check_upstream
        check_upstream(data,"coupled-thermal-field")
        source_result=ct.verify_result(data["source_result"])
        assert source_result["case"]==data["base_case"]
        assert source_result["final_job"]==data["source_job"]
        assert source_result["history"][-1]["computed_temperatures_C"]==data["source_temperatures_C"]
    else:
        assert data["source_run_id"]==SOURCE_RUN and data["source_commit_sha"]==SOURCE_SHA
    assert data["base_case"] in BASES and [r["case"] for r in data["cases"]]==list(VARIANTS)
    base=data["cases"][0];ref=maxes(base)
    for r in data["cases"]:
        assert r["settings"]==settings_for(r["case"]) and r["converged"] is True
        assert [(a["phase"],a["region"]) for a in r["regions"]]==[(p,k) for p in "ABC" for k in ("main","shell")]
        assert 1<=len(r["history"])<=MAX_ITER
        used=data["source_temperatures_C"]
        for n,h in enumerate(r["history"],1):
            assert h["iteration"]==n and ct.differences(used,h["input_temperatures_C"])<1e-8
            new=h["computed_temperatures_C"]
            assert abs(ct.differences(used,new)-h["temperature_residual_K"])<1e-8
            done=h["temperature_residual_K"]<=TOL_K and h["gap_k_relative_residual"]<=GAP_TOL
            assert done==(n==len(r["history"]))
            used={p:{k:used[p][k]+RELAX*(new[p][k]-used[p][k]) for k in ("conductor_C","shell_C")} for p in "ABC"}
        assert ct.differences(ct.temperatures(r["regions"]),r["history"][-1]["computed_temperatures_C"])<1e-8
        assert abs(r["total_loss_W_per_m"]-base["total_loss_W_per_m"])<1e-7*max(1,base["total_loss_W_per_m"])
        assert all(abs(a["loss_W_per_m"]-b["loss_W_per_m"])<1e-7*max(1,b["loss_W_per_m"]) for a,b in zip(r["regions"],base["regions"]))
        for i,b in enumerate(r["phase_heat_balance"]):
            assert b["phase"]=="ABC"[i] and 0<=b["relative_residual"]<1e-6
            assert abs(b["source_W_per_m"]-sum(x["loss_W_per_m"] for x in r["regions"][2*i:2*i+2]))<1e-6
            assert abs(b["outer_convection_W_per_m"]+b["outer_radiation_W_per_m"]-b["source_W_per_m"])/max(1,b["source_W_per_m"])<1e-6
        assert all(r["settings"]["ambient_C"]-1e-6<=v["min_C"]<=v["mean_C"]<=v["max_C"]<=200 for v in r["regions"])
        assert all(abs(maxes(r)[k]-ref[k]-r["delta_max_C"][k])<1e-8 for k in ref)
    assert max(abs(v) for v in data["reference_replay_error_K"].values())<.15
    return data

def analyze(folder,out,base,source_metadata=None,repo=None):
    provenance=None
    if source_metadata is not None:
        from study_publication import upstream_provenance
        assert repo, "Explicit upstream metadata requires its repository"
        provenance=upstream_provenance(gs.read(source_metadata),repo,"coupled-thermal-field")
    r,mesh=source(folder,base);rows=[]
    for name in VARIANTS:
        a=solve_case(r,mesh,name);rows.append(a)
        print(f"{base}/{name}: {maxes(a)}, {len(a['history'])} thermal iterations, P={a['total_loss_W_per_m']:.7g} W/m",flush=True)
    ref=maxes(rows[0]);original=maxes(r["history"][-1])
    for a in rows:a["delta_max_C"]={k:maxes(a)[k]-ref[k] for k in ref}
    data={"schema":"ipb-cooling-sensitivity-v1","base_case":base,"source_run_id":SOURCE_RUN,"source_commit_sha":SOURCE_SHA,
          "source_temperatures_C":r["history"][-1]["computed_temperatures_C"],
          "source_job":r["final_job"],"reference_replay_error_K":{k:ref[k]-original[k] for k in ref},
          "cases":rows,"limitations":["Joule losses frozen at the reference converged surface case",
          "only thermal feedback of gap convection, nonlinear radiation and conduction is re-solved",
          "one-at-a-time synthetic sensitivity values, not OEM coefficients or validation",
          "no CFD, mutual enclosure heating, or electrical feedback in perturbed cases"]}
    if provenance is not None:
        data.update(source_run_id=provenance["workflow_run_id"],source_run_attempt=provenance["workflow_run_attempt"],
                    source_commit_sha=provenance["source_commit_sha"],source_provenance=provenance,source_result=r)
    verify(data);out.mkdir(parents=True,exist_ok=True);gs.dump(out/"result.json",data)
    source_label=provenance["run_url"] if provenance is not None else str(SOURCE_RUN)
    lines=["# Cooling sensitivity at frozen converged Joule load",f"Source {source_label}, case {base}.","",
           "| Variant | Max conductor C | Delta K | Max shell C | Delta K | Thermal iterations |",
           "|---|---:|---:|---:|---:|---:|"]
    for a in rows:
        m=maxes(a);d=a["delta_max_C"]
        lines.append(f"| {a['case']} | {m['main']:.6f} | {d['main']:+.6f} | {m['shell']:.6f} | {d['shell']:+.6f} | {len(a['history'])} |")
    text="\n".join(lines)+"\n";(out/"REPORT.md").write_text(text,encoding="utf-8");print(text,flush=True)

def summarize(root,out):
    rows=[verify(gs.read(root/base/"result.json")) for base in BASES]
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",{"schema":"ipb-cooling-sensitivity-study-v1","cases":rows})
    lines=["# One-at-a-time cooling sensitivity","",
           "Source: converged FEMM surface cases. Same electrical losses for all variations of each source. The changed cooling is not fed back to FEMM.","",
           "| Parameter variation | Circular bonded, delta max conductor K | Four angles bonded | Four angles isolated |",
           "|---|---:|---:|---:|"]
    for i,name in enumerate(VARIANTS):
        lines.append("| "+name+" | "+" | ".join(f"{a['cases'][i]['delta_max_C']['main']:+.5f}" for a in rows)+" |")
    lines+=["","These are hypothetical sensitivity perturbations, not measured bounds. Recompute electrical losses for selected cooling conditions before design conclusions."]
    text="\n".join(lines)+"\n";(out/"REPORT.md").write_text(text,encoding="utf-8");print(text,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("analyze","summarize"));p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--base",choices=BASES)
    p.add_argument("--source-run-metadata",type=Path);p.add_argument("--repo")
    a=p.parse_args()
    if a.task=="analyze":analyze(a.root,a.out,a.base,a.source_run_metadata,a.repo)
    else:summarize(a.root,a.out)
