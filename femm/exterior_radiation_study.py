#!/usr/bin/env python3
"""Frozen Joule loads, sector-resolved external radiation: row and triangle.

Sources are the actual converged coupled FEMM temperature fields. Re-solve
the thermal field with effective gap convection and surface radiosity.
Compare identical sector discretization with/without mutual exterior view
factors; this isolates radiation from electrical and airflow changes.
"""
import argparse
import copy
from pathlib import Path
import geometry_study as gs
import thermal_field_study as tf
import coupled_thermal_field_study as ct
import thermal_layout_study as tl
import gap_radiation as rad
import exterior_radiation as ex
from publish_thermal_field_study import verify_case

ROW_RUN=47354845145
TRI_RUN=47356617230
ROW_SHA="e9b3a3d0539b9bad216cee276b1a0b8e080d144d"
TRI_SHA="6b0e638a4e42dd4b26d5ea06b7108d17214ab1eb"
CASES=tuple((layout,shape,mode) for layout in ("row","triangle") for shape,mode in (("circular","bonded"),("four_angles","bonded"),("four_angles","isolated")))

def key(layout,shape,mode):return f"{layout}-{shape}-{mode}"
def load(folder,layout,shape,mode):
    import numpy as np
    r=gs.read(folder/"result.json")
    if layout=="row":
        ct.verify_result(r);assert r["case"]==ct.key(shape,mode,"surface")
    else:
        tl.verify(r);assert r["case"]==tl.key(shape,mode)
    h=r["history"][-1]
    verify_case({"schema":"ipb-thermal-field-v1","settings":tf.SETTINGS,"regions":h["regions"],"mesh":h["mesh"],"phase_heat_balance":h["phase_heat_balance"]},folder)
    with np.load(folder/"thermal-field.npz",allow_pickle=False) as f:
        xy,tri,grp,T,q=[f[k] for k in ("xy_m","triangles","groups","T_C","q_W_m3")]
    area,*_=tf.mesh_geometry(xy,tri);edges,eg=tf.exterior_edges(tri,grp);assert set(eg)=={11,12,13}
    return r,(xy,tri,grp,area,q,edges,eg)

def solve(r,mesh,inner,outer,mutual):
    import numpy as np
    xy,tri,grp,area,q,edges,eg=mesh;g=r["final_job"]["geometry"]
    exchange=ex.combine(inner,outer)
    used=copy.deepcopy(r["history"][-1]["computed_temperatures_C"]);hist=[]
    for n in range(1,21):
        ks={p:ct.conv_k(g,used[p]) for p in "ABC"}
        k=np.where(grp<20,tf.SETTINGS["metal_k_W_mK"],tf.SETTINGS["cavity_k_W_mK"])
        for i,p in enumerate("ABC",1):k[grp==40+i]=ks[p]
        # Outside radiation is represented ONLY by the open radiosity
        # matrix; the ordinary pointwise exterior emission is disabled.
        sol=tf.thermal_solve(xy,tri,k,q,edges,25.,10.,0.,exchange)
        T=sol["T_C"];rows=[]
        for i,p in enumerate("ABC",1):
            for group,region in ((i,"main"),(10+i,"shell")):
                mask=grp==group;power=float(sol["source_W_per_m"][mask].sum())
                rows.append({"phase":p,"region":region,"group":group,"loss_W_per_m":power,**tf.group_stats(T,tri,area,mask)})
        new=ct.temperatures(rows);dt=ct.differences(used,new);dk=max(abs(ct.conv_k(g,new[p])/ks[p]-1) for p in "ABC")
        hist.append({"iteration":n,"temperature_residual_K":dt,"gap_k_relative_residual":dk})
        if dt<=.05 and dk<=.002:break
        used=ct.next_temperatures(used,new,.75)
    else:raise RuntimeError("Exterior thermal iteration did not converge")
    ni=len(inner["labels"]);ng=ex.SECTORS;P=sol["group_radiation_W_per_m"];Pin=P[:ni];Pout=P[ni:]
    assert len(Pout)==3*ng
    E=tf.SB*((outer["surface_weights"]@T+tf.K0)**4-(25+tf.K0)**4)
    M=outer["radiation_matrix"];ambient=M.sum(axis=1)*E
    mutual_power=Pout-ambient
    assert np.max(np.abs(Pout-M@E))<1e-6 and abs(mutual_power.sum())<1e-6
    balance=[]
    for i,p in enumerate("ABC"):
        a=slice(i*ng,(i+1)*ng);b=slice(i*inner["groups_per_phase"],(i+1)*inner["groups_per_phase"])
        assert abs(Pin[b].sum())<1e-6
        source=float(sol["source_W_per_m"][grp%10==i+1].sum())
        cv=float(sol["conv_W_per_m"][eg==11+i].sum());ra=float(ambient[a].sum());mu=float(mutual_power[a].sum())
        residual=abs(cv+ra+mu-source)/max(1,source);assert residual<1e-6
        balance.append({"phase":p,"source_W_per_m":source,"convection_W_per_m":cv,"ambient_radiation_W_per_m":ra,"mutual_radiation_W_per_m":mu,"relative_residual":residual})
    assert abs(sum(a["mutual_radiation_W_per_m"] for a in balance))<1e-6
    for a,b in zip(rows,r["history"][-1]["regions"]):
        assert abs(a["loss_W_per_m"]-b["mapped_loss_W_per_m"])<1e-7*max(1,b["mapped_loss_W_per_m"])
        assert 25-1e-6<=a["min_C"]<=a["mean_C"]<=a["max_C"]<=200
    return {"mutual":mutual,"regions":rows,"history":hist,"balances":balance,"phase_view_factors":outer["phase_view_factors"],
            "sector_temperature_C":(outer["surface_weights"]@T).tolist(),"sector_ambient_W_per_m":ambient.tolist(),
            "sector_mutual_W_per_m":mutual_power.tolist(),"total_loss_W_per_m":sum(a["loss_W_per_m"] for a in rows)},T

def maxes(r):return {k:max(v["max_C"] for v in r["regions"] if v["region"]==k) for k in ("main","shell")}

def analyze(folder,out,layout,shape,mode,source_metadata=None,repo=None):
    provenance=None
    if source_metadata is not None:
        from study_publication import upstream_provenance
        assert repo, "Explicit upstream metadata requires its repository"
        provenance=upstream_provenance(gs.read(source_metadata),repo,"coupled-thermal-field" if layout=="row" else "triangle")
    import numpy as np
    r,mesh=load(folder,layout,shape,mode);xy,tri,grp,area,q,edges,eg=mesh;g=r["final_job"]["geometry"]
    inner=rad.build(xy,tri,grp,g,tf.SETTINGS)
    raw=ex.geometry_trace(g)
    independent=ex.build(xy,edges,eg,g,.65,raw,False);mutual=ex.build(xy,edges,eg,g,.65,raw,True)
    a,Ta=solve(r,mesh,inner,independent,False);b,Tb=solve(r,mesh,inner,mutual,True)
    reference=maxes(r["history"][-1]);before=maxes(a);after=maxes(b)
    # Both cases use the same sector averaging; record its independent
    # approximation error relative to the previous pointwise boundary.
    replay={k:before[k]-reference[k] for k in before}
    assert max(map(abs,replay.values()))<.5,("Sector approximation discrepancy",replay)
    data={"schema":"ipb-exterior-radiation-v1","case":key(layout,shape,mode),"layout":layout,"shape":shape,"mode":mode,
        "source_run_id":ROW_RUN if layout=="row" else TRI_RUN,"source_commit_sha":ROW_SHA if layout=="row" else TRI_SHA,
        "source_job":r["final_job"],"sectors_per_phase":ex.SECTORS,
        "ray_checks":{k:mutual[k] for k in ("raw_reciprocity_error","refinement_error","max_correction")},
        "independent":a,"mutual":b,"reference_replay_error_K":replay,"delta_max_K":{k:after[k]-before[k] for k in before},
        "limitations":["frozen Joule losses; no electrical feedback for the changed exterior conditions",
        "12 angular surface groups per shell; one radiosity per group, exact-circle ray geometry",
        "black surroundings at 25 C, no solar radiation, constant h=10, no coupled airflow or supports"]}
    if provenance is not None:
        data.update(source_run_id=provenance["workflow_run_id"],source_run_attempt=provenance["workflow_run_attempt"],
                    source_commit_sha=provenance["source_commit_sha"],source_provenance=provenance,source_result=r)
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"result.json",data)
    np.savez_compressed(out/"comparison.npz",xy_m=xy,triangles=tri,groups=grp,q_W_m3=q,T_independent_C=Ta,T_mutual_C=Tb)
    print(f"{data['case']}: independent {before}; mutual {after}; delta {data['delta_max_K']}; F={b['phase_view_factors']}",flush=True)

def summarize(root,out):
    rows=[gs.read(root/key(*c)/"result.json") for c in CASES]
    for r,c in zip(rows,CASES):
        assert r["case"]==key(*c) and r["schema"]=="ipb-exterior-radiation-v1"
        if "source_provenance" in r:
            from study_publication import check_upstream
            check_upstream(r,"coupled-thermal-field" if r["layout"]=="row" else "triangle")
            original=r["source_result"]
            (ct.verify_result if r["layout"]=="row" else tl.verify)(original)
            assert original["final_job"]==r["source_job"]
        assert r["ray_checks"]["raw_reciprocity_error"]<.008 and r["ray_checks"]["refinement_error"]<.008
        for name in ("independent","mutual"):
            a=r[name];assert len(a["balances"])==3 and all(v["relative_residual"]<1e-6 for v in a["balances"])
            assert abs(sum(v["mutual_radiation_W_per_m"] for v in a["balances"]))<1e-6
        assert abs(r["independent"]["total_loss_W_per_m"]-r["mutual"]["total_loss_W_per_m"])<1e-6
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",{"schema":"ipb-exterior-radiation-study-v1","cases":rows})
    lines=["# Exterior mutual radiation at frozen coupled Joule loads","",
        "Both variants use 12 angular groups per shell. Only inter-shell view factors differ. Convection is unchanged; no electrical feedback.","",
        "| Case | Independent max conductor C | Mutual max conductor C | Delta K | Independent max shell C | Mutual max shell C | Delta K |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        a,b=maxes(r["independent"]),maxes(r["mutual"])
        lines.append(f"| {r['case']} | {a['main']:.5f} | {b['main']:.5f} | {r['delta_max_K']['main']:+.5f} | {a['shell']:.5f} | {b['shell']:.5f} | {r['delta_max_K']['shell']:+.5f} |")
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("analyze","summarize"));p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--layout",choices=("row","triangle"));p.add_argument("--shape",choices=("circular","four_angles"));p.add_argument("--mode",choices=("bonded","isolated"))
    p.add_argument("--source-run-metadata",type=Path);p.add_argument("--repo");a=p.parse_args()
    if a.task=="analyze":analyze(a.root,a.out,a.layout,a.shape,a.mode,a.source_run_metadata,a.repo)
    else:summarize(a.root,a.out)
