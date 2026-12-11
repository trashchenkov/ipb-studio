#!/usr/bin/env python3
"""One real electromagnetic feedback step from CFD/solid evidence.

Replay the previous phase-B solid response and native CFD wall flux.
Update only the two phase-B mean-temperature material inputs, solve FEMM
for all three phases, and solve B solids again using the NEW mapped losses
and the same frozen wall flux. This is a diagnostic, NOT converged coupling.
"""
from __future__ import annotations
import argparse
import copy
import math
from pathlib import Path
import numpy as np
import cfd_feedback_cycle as fb
import cfd_frozen_solid as solid
import cfd_wall_transfer as transfer
import coupled_thermal_field_study as coupled
import thermal_field_study as tf
import gap_radiation as rad
import geometry_study as gs
import openfoam_ipb_dimensional_startup as start
import openfoam_ipb_dimensional_continuation as cont
import openfoam_gap_study as of
import material_properties as material
import exterior_refinement as er

SOURCE_RUN=48724066190
SOURCE_SHA="6ea7496f8decd8466a5b48e5700c864dec3b31aa"
PINS={
    "circular":(
        ("cfd-feedback-report-circular-1",16491384083,"322e32900b0679d3af7a4c1206b3025ab7e30d5ad156c8b026b165f09cf9899a"),
        ("cfd-feedback-raw-circular-1",16491314220,"3c7d37b79f4a56d6cda64aa8c244000490ee4b41ec7249df28a2f449c2ae619b")),
    "four_angles":(
        ("cfd-feedback-report-four_angles-1",16492042227,"9610f43509a1df5a688ece034477d90fde80b251cd4f7b049dd9a4c96949808d"),
        ("cfd-feedback-raw-four_angles-1",16491832747,"b979ebc0a8a1c7ddc1f8881e8344a0c4c72649daa09f9528e5c511e9c1ce8193"))
}
require=solid.require


def update_job(base,main_C,shell_C):
    """No temperature averaging across phases, no other job change."""
    require(base["schema"]=="ipb-femm-job-v1" and base["electrical"]["mode"]=="bonded"
        and base["solver"].get("heat_field_export") is True
        and base["solver"].get("iabc_layers") is None and not base.get("thermal")
        and not base.get("fault_case") and not base.get("return_path"),"Unsupported input")
    require(all(math.isfinite(v) and 0<=v<=200 for v in (main_C,shell_C)),"Outside diagnostic temperature range")
    before=base["materials"]["phase_temperatures_C"]
    require(set(before)==set("ABC"),"Missing phase temperature inputs")
    job=copy.deepcopy(base)
    job["materials"]["phase_temperatures_C"]["B"]={"conductor_C":float(main_C),"shell_C":float(shell_C)}
    material.validate_materials(job["materials"])
    proof=copy.deepcopy(job);proof["materials"]["phase_temperatures_C"]["B"]=copy.deepcopy(before["B"])
    require(proof==base,"Unexpected change to nominal job")
    return job


def source_faces(case,report,raw):
    data=gs.read(report/"result.json")
    w=gs.read(report/"feedback-wall-flux.json")
    job=case["job"]
    require(data["schema"]=="ipb-partitioned-feedback-diagnostic-v1" and data["case"]==job["case"]
        and data["one_feedback_cycle_executed"] and data["original_solid_replayed"] and data["source_checkpoint_preserved"]
        and data["coupled_solution"] is data["coefficient_accepted"] is False
        and data["end_freefall_time"]==4.5,"Wrong feedback result")
    branch=data["branches"]["feedback"]
    require(branch["transient_screen_passed"] and all(branch["checks"].values()),"Unverified transient branch")
    require(w["schema"]=="ipb-feedback-wall-flux-diagnostic-v1" and w["case"]==job["case"]
        and w["branch"]=="feedback" and w["time_freefall"]==4.5 and w["coefficient_accepted"] is False,
        "Wrong wall export")
    dest=raw/"feedback"
    require(gs.read(dest/"job.json")==job and start.static_hashes(dest)==branch["static_sha256"]
        and start.all_saved_hashes(dest)==branch["saved_sha256"],"Feedback branch manifest mismatch")
    t,folder=cont.at(dest,job,4.5)
    # Read the exact previously imposed nonuniform wall temperature arrays.
    values={}
    for patch in ("hot","cold"):
        p=job["patches"][patch]
        selected=[r for r in w["faces"] if r["patch"]==patch]
        require([r["face"] for r in selected]==list(range(p["start"],p["start"]+p["count"])),"Wrong wall face order")
        values[patch]=np.array([r["wall_temperature_K"] for r in selected])
    h,fields,details=fb.snapshot(dest,job,t,folder,values,with_native=True)
    cont.close(h,branch["snapshots"][-1])
    with np.load(report/"feedback-gas-field.npz",allow_pickle=False) as f:
        require(set(f.files)==set(fields),"Gas field keys")
        for k,v in fields.items():np.testing.assert_array_equal(f[k],v)
    faces=[{**r,**details[r["face"]]} for r in case["faces"]]
    cont.close(faces,w["faces"])
    return faces,branch


def prepare(repo,shape,root,out):
    root.mkdir(parents=True,exist_ok=False)
    # Previous experiment inputs and solid state are independently replayed
    # by the already tested two-way interface code.
    case=fb.load_case(repo,shape,root/"original")
    report,raw=root/"feedback-report",root/"feedback-raw"
    a,b=PINS[shape]
    receipts=case["receipts"]+[
        transfer.pinned(repo,SOURCE_RUN,SOURCE_SHA,"IPB bounded thermal feedback cycle",a,report),
        transfer.pinned(repo,SOURCE_RUN,SOURCE_SHA,"IPB bounded thermal feedback cycle",b,raw)]
    faces,branch=source_faces(case,report,raw)
    result,T,proposed=fb.solid_response(case,faces)
    expected=branch["solid_response"]
    cont.close(result["field_stats"],expected["field_stats"])
    require(all(v["relative_residual"]<1e-6 for v in result["body_balances"]),"Solid replay balance")
    with np.load(report/"feedback-solid-field.npz",allow_pickle=False) as f:
        for k,v in (("xy_m",case["subxy"]),("triangles",case["subtri"]),("groups",case["subgrp"])):
            np.testing.assert_array_equal(f[k],v)
        np.testing.assert_allclose(T,f["T_C"],rtol=0,atol=1e-7)
    temp=gs.read(report/"feedback-wall-temperature.json")
    require(temp["case"]==case["job"]["case"] and temp["branch"]=="feedback" and temp["time_freefall"]==4.5,
        "Wrong proposed temperature file")
    require([r["face"] for r in temp["faces"]]==[r["face"] for r in faces],"Wrong proposed face IDs")
    np.testing.assert_allclose(proposed,[r["proposed_temperature_K"] for r in temp["faces"]],rtol=0,atol=1e-7)
    thermal=case["thermal"];base=thermal["final_job"]
    job=update_job(base,result["field_stats"]["main"]["mean_C"],result["field_stats"]["shell"]["mean_C"])
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"job.json",job)
    gs.dump(out/"source.json",dict(schema="ipb-em-feedback-prepared-v1",shape=shape,
        case=case["job"]["case"],source_artifacts=receipts,source_freefall_time=4.5,
        baseline_job=base,job=job,settings=thermal["settings"],
        baseline_regions=thermal["history"][-1]["regions"],
        baseline_solid_response=result,wall_faces=faces,
        coupled_solution=False,coefficient_accepted=False))
    np.savez_compressed(out/"source-mesh.npz",xy_m=case["xy"],triangles=case["tri"],groups=case["grp"],T_C=case["T"])
    print(shape,"B temperature inputs",base["materials"]["phase_temperatures_C"]["B"],
          "->",job["materials"]["phase_temperatures_C"]["B"],flush=True)


def analyze(root,prepared,shape,out):
    src=gs.read(prepared/"source.json");job=gs.read(prepared/"job.json")
    require(src["schema"]=="ipb-em-feedback-prepared-v1" and src["shape"]==shape and src["job"]==job
        and src["coupled_solution"] is src["coefficient_accepted"] is False,"Wrong prepared experiment")
    base=src["baseline_job"];stats=src["baseline_solid_response"]["field_stats"]
    require(job==update_job(base,stats["main"]["mean_C"],stats["shell"]["mean_C"]),"Wrong temperature update")
    # Actual FEMM fields, checked independently against block power and
    # J-derived losses. No scaling of the old Joule source is substituted.
    xy,tri,grp,area,q,edges,eg,rows=coupled.checked_fields(root,job)
    reference={(r["phase"],r["region"]):r for r in src["baseline_regions"]}
    raw=gs.read(root/"ipb_result.json")["result"]
    currents={(r["phase"],r["region"]):r for r in er.source_rows(raw)}
    regions=[]
    for row in rows:
        key=(row["phase"],row["region"]);old=reference[key];p0=old["FEMM_loss_W_per_m"];p1=row["FEMM_loss_W_per_m"]
        ph,kind=key;sig0=material.conductivity_ms_m(base["materials"],kind,ph);sig1=material.conductivity_ms_m(job["materials"],kind,ph)
        regions.append(dict(**row,baseline_FEMM_loss_W_per_m=p0,loss_change_W_per_m=p1-p0,
            loss_change_percent=100*(p1/p0-1),baseline_sigma_MS_m=sig0,new_sigma_MS_m=sig1,
            new_current_rms_re_A=currents[key]["I_rms_re_A"],new_current_rms_im_A=currents[key]["I_rms_im_A"]))
    require(len(regions)==6,"Missing region")
    with np.load(prepared/"source-mesh.npz",allow_pickle=False) as old:
        mesh_equal=(np.array_equal(xy,old["xy_m"]) and np.array_equal(tri,old["triangles"]) and np.array_equal(grp,old["groups"]))
    g=job["geometry"];settings=src["settings"]
    keep,nodes,tr,outer=solid.split_domain(xy,tri,grp,g)
    subxy,subgrp,subq=xy[nodes],grp[keep],q[keep]
    k=np.where(subgrp==32,settings["cavity_k_W_mK"],settings["metal_k_W_mK"])
    initial=np.full(len(nodes),stats["main"]["mean_C"])
    initial[np.unique(tr[subgrp==12])]=stats["shell"]["mean_C"]
    whole=np.full(len(xy),settings["ambient_C"]);whole[nodes]=initial
    faces=src["wall_faces"]
    source=[dict(patch=r["patch"],a=np.asarray(r["start_xy_m"]),b=np.asarray(r["end_xy_m"]),power=r["heat_into_gas_W_per_m"]) for r in faces]
    target=transfer.fem_edges(xy,tri,grp,g);specs=transfer.contour_specs(g)
    load,means,cov,surfaces,weights,adj=transfer.transfer(specs,source,target,whole+273.15,len(xy))
    require(not np.any(load[np.setdiff1d(np.arange(len(xy)),nodes)]),"Load outside B solids")
    # Recompute radiation weights and view factors on the actual new mesh.
    exchange=rad.build(xy,tri,grp,g,settings)
    ng=exchange["groups_per_phase"];sl=slice(ng,2*ng)
    S=exchange["surface_weights"][sl,:][:,nodes].tocsr()
    M=exchange["radiation_matrix"][sl,sl]
    sol=solid.solve(subxy,tr,k,subq,outer,settings["ambient_C"],settings["h_out_W_m2K"],
                    settings["eps_shell_outer"],S,M,load[nodes],initial)
    balances=[]
    for i,(name,mask,ids) in enumerate(solid.bodies(subxy,tr,subgrp,g)):
        require(name==exchange["labels"][ng+i][2:] and set(S[i].indices)<=set(ids),"Wrong body radiation")
        joule=float(sol["joule"][ids].sum());cfd=float(load[nodes][ids].sum())
        radiation=float(sol["internal_radiation"][i]);outer_power=float(sol["outer_convection"].sum()+sol["outer_radiation"].sum()) if name=="shell_inner" else 0.
        res=joule+cfd-radiation-outer_power
        denom=max(1.,abs(joule)+abs(cfd)+abs(radiation)+abs(outer_power))
        require(abs(res)/denom<1e-6,"Individual body balance")
        balances.append(dict(body=name,joule_W_per_m=joule,cfd_into_metal_W_per_m=cfd,
            radiation_out_W_per_m=radiation,outer_heat_out_W_per_m=outer_power,
            residual_W_per_m=res,relative_residual=abs(res)/denom))
    temp=sol["T_C"];whole[nodes]=temp
    proposed=np.zeros(len(faces))
    for i,u,v,a,b in weights:proposed[i]+=a*(whole[u]+273.15)+b*(whole[v]+273.15)
    new_stats={key:tf.group_stats(temp,tr,sol["area"],subgrp==group) for key,group in (("main",2),("shell",12))}
    t_used=job["materials"]["phase_temperatures_C"]["B"]
    t_res=max(abs(new_stats["main"]["mean_C"]-t_used["conductor_C"]),abs(new_stats["shell"]["mean_C"]-t_used["shell_C"]))
    result=dict(schema="ipb-em-feedback-diagnostic-v1",shape=shape,case=src["case"],source_artifacts=src["source_artifacts"],
        source_freefall_time=4.5,baseline_job=base,job=job,regions=regions,
        baseline_solid_stats=stats,new_solid_stats=new_stats,body_balances=balances,
        same_thermal_mesh_as_baseline=mesh_equal,source_mapped_to_actual_new_mesh=True,
        max_temperature_mean_residual_K=t_res,connected_gap_conduction_included=False,
        max_face_coverage_error=float(np.max(np.abs(cov-1))),adjoint=adj,
        wall_transfer_surfaces=surfaces,source_replayed=True,real_femm_feedback_step=True,
        phase_A_C_temperatures_fixed=True,coupled_solution=False,coefficient_accepted=False,
        limitations=["Only phase B mean temperatures update conductivity; phases A/C unchanged",
            "Actual new loss field at same nominal 20 kA and mesh controls; old finite A=0 boundary retained",
            "Frozen transient t*=4.5 gas loads; stationary solid diagnostic, not synchronized transient",
            "No further gas solve, no convergence claim or accepted temperature",
            "Uniform conductivity per metal region, not local temperature-dependent conductivity"])
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    gs.dump(out/"wall-temperature-feedback.json",dict(schema="ipb-em-feedback-proposed-wall-v1",
        case=src["case"],source_freefall_time=4.5,coupled_solution=False,
        faces=[dict(face=r["face"],patch=r["patch"],proposed_temperature_K=float(v)) for r,v in zip(faces,proposed)]))
    np.savez_compressed(out/"solid-field.npz",xy_m=subxy,triangles=tr,groups=subgrp,T_C=temp,q_W_m3=subq)
    for r in regions:
        print(f"{shape} {r['phase']} {r['region']}: sigma {r['baseline_sigma_MS_m']:.7g} -> {r['new_sigma_MS_m']:.7g} MS/m; FEMM loss {r['baseline_FEMM_loss_W_per_m']:.7g} -> {r['FEMM_loss_W_per_m']:.7g} W/m",flush=True)
    print(f"{shape} new phase B metal means: {new_stats['main']['mean_C']:.7g} / {new_stats['shell']['mean_C']:.7g} C; residual {t_res:.7g} K",flush=True)


def summarize(root,out):
    cases=[]
    for shape in PINS:
        r=gs.read(root/shape/"result.json")
        require(r["shape"]==shape and r["real_femm_feedback_step"] and r["coupled_solution"] is r["coefficient_accepted"] is False,"Wrong report")
        require(all(v["relative_residual"]<1e-6 for v in r["body_balances"]),"Body balances")
        cases.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-em-feedback-summary-v1",cases=cases,coupled_solution=False))
    lines=["# Real FEMM temperature-to-loss feedback diagnostic","",
           "| Shape | Region | Old loss W/m | New loss W/m | Change % |",
           "|---|---|---:|---:|---:|"]
    for r in cases:
        for v in r["regions"]:
            lines.append(f"| {r['shape']} | {v['phase']} {v['region']} | {v['baseline_FEMM_loss_W_per_m']:.7g} | {v['FEMM_loss_W_per_m']:.7g} | {v['loss_change_percent']:.6g} |")
    lines+=["","| Shape | New B conductor mean C | New B shell mean C | Next mean residual K |",
             "|---|---:|---:|---:|"]
    for r in cases:lines.append(f"| {r['shape']} | {r['new_solid_stats']['main']['mean_C']:.7g} | {r['new_solid_stats']['shell']['mean_C']:.7g} | {r['max_temperature_mean_residual_K']:.7g} |")
    lines+=["","Actual new FEMM losses, with frozen transient gas loads. No accepted coupled solution."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","analyze","summarize"))
    p.add_argument("--repo")
    p.add_argument("--shape",choices=PINS)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--prepared",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="prepare":
        if not a.repo or not a.shape:p.error("repo and shape required")
        prepare(a.repo,a.shape,a.root,a.out)
    elif a.task=="analyze":
        if not a.prepared or not a.shape:p.error("prepared and shape required")
        analyze(a.root,a.prepared,a.shape,a.out)
    else:summarize(a.root,a.out)
