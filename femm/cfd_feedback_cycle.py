#!/usr/bin/env python3
"""One bounded partitioned feedback experiment on real phase-B IPB fields.

Two CFD branches from the same t*=3 state: unchanged and relaxed nonuniform
metal temperatures. Continue to 4.5, then transfer native wall fluxes and
solve the disconnected solid model again. Fixed Joule sources; this is not
a converged or time-consistent conjugate heat-transfer solution.
"""
from __future__ import annotations
import argparse
import math
import os
from pathlib import Path
import re
import shutil

import numpy as np
import cfd_frozen_solid as solid
import cfd_wall_transfer as transfer
import gap_radiation as rad
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_ipb_dimensional_startup as start
import openfoam_ipb_dimensional_continuation as cont
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_time_check as timecheck
import openfoam_kg_stationary_time as temporal

SOLID_RUN=48716041490
SOLID_SHA="f05096648a0b339a33c12304ae7600c4f40e6227"
SOLID_PINS={
    "circular":("cfd-frozen-solid-circular-1",16488172202,"416420a77a21c90d898e64732380a3ebbfd15712cc749f9c9fd3d428c058026f"),
    "four_angles":("cfd-frozen-solid-four_angles-1",16488191761,"863272cfe8d4c610e8cc67c0a92f1da57b630b404cc1e8750da5ebb2cf679797"),
}
START=3.
END=4.5
INTERVAL=.15
RELAX=.25
K0=273.15
require=solid.require


def face_temperature_map(job,faces,rows,relax):
    require(0<=relax<=1,"Invalid relaxation")
    require(len(rows)==len(faces),"Feedback count differs")
    expected={}
    for face,row in zip(faces,rows):
        require(face["face"]==row["face"] and face["patch"]==row["patch"],"Feedback face identity/order")
        old=row["old_imposed_temperature_K"];new=row["proposed_temperature_K"]
        require(math.isfinite(old) and math.isfinite(new) and 0<old<473.15 and 0<new<=473.15,"Bad wall temperature")
        cont.close(old,face["wall_temperature_K"])
        cont.close(new-old,row["change_K"])
        require(face["face"] not in expected,"Duplicate face")
        expected[face["face"]]=(face["patch"],old+relax*(new-old))
    result={}
    for patch in ("hot","cold"):
        p=job["patches"][patch]
        ids=range(p["start"],p["start"]+p["count"])
        require(all(i in expected and expected[i][0]==patch for i in ids),"Incomplete patch face order")
        result[patch]=np.array([expected[i][1] for i in ids])
    require(sum(map(len,result.values()))==len(expected),"Unexpected wall faces")
    return result


def rewrite_temperature(text,job,values):
    """Replace exactly two fixedValue patch values, not internal field/type."""
    clean=of.strip(text)
    n=job["cells"]
    internal=of.parse_value(clean,"internalField",n,1)
    for patch in ("hot","cold"):
        count=job["patches"][patch]["count"]
        a=np.asarray(values[patch])
        require(a.shape==(count,) and np.isfinite(a).all() and np.all((a>0)&(a<=473.15)),"Invalid boundary array")
        pattern=r"(?m)^(\s*"+patch+r"\s*\{)([^{}]*)(\})"
        m=list(re.finditer(pattern,text))
        require(len(m)==1,"Ambiguous wall patch")
        body=m[0][2]
        require(re.search(r"\btype\s+fixedValue\s*;",body) is not None,"Expected fixedValue")
        new="value nonuniform List<scalar>\n"+of.foam_list([of.number(v) for v in a])+";"
        body,num=re.subn(r"\bvalue\s+(?:uniform|nonuniform)\s+[^;]+;",lambda _:new,body,flags=re.S)
        require(num==1,"Ambiguous wall value")
        text=text[:m[0].start(2)]+body+text[m[0].end(2):]
        np.testing.assert_allclose(of.boundary_values(of.strip(text),patch,count,1)[:,0],a,rtol=0,atol=1e-10)
    np.testing.assert_array_equal(of.parse_value(of.strip(text),"internalField",n,1),internal)
    return text


def compare_replayed_load(saved,replayed):
    """Only recomputed floating-point loads get a roundoff-scale tolerance."""
    a,b=np.asarray(saved),np.asarray(replayed)
    require(a.shape==b.shape and a.ndim==1 and np.isfinite(a).all() and np.isfinite(b).all(),
            "Invalid replayed nodal load")
    np.testing.assert_allclose(a,b,rtol=1e-12,atol=1e-12)
    difference=np.abs(a-b)
    l1=float(difference.sum())
    scale=max(1.,float(np.abs(a).sum()))
    require(l1/scale<=1e-10,"Accumulated replay load discrepancy")
    return dict(max_absolute_W_per_m=float(difference.max()),l1_W_per_m=l1,
                relative_l1=l1/scale,rtol=1e-12,atol_W_per_m=1e-12)


def load_case(repo,shape,root):
    inputs=root/"inputs"
    receipts,thermal,data,faces,xy,tri,grp,T,q,load,weights=solid.replay_inputs(repo,shape,inputs)
    raw=root/"source-cfd";response=root/"source-solid"
    raw_pin=transfer.PINS[shape][0]
    receipts.extend([
        transfer.pinned(repo,transfer.CFD_RUN,transfer.CFD_SHA,"IPB bounded dimensional gap continuation",raw_pin,raw),
        transfer.pinned(repo,SOLID_RUN,SOLID_SHA,"IPB frozen CFD solid response",SOLID_PINS[shape],response)])
    job=gs.read(raw/"job.json")
    require(job==data["job"] and data["transient_screen_passed"],"Wrong initial CFD job")
    require(start.static_hashes(raw)==data["static_sha256"] and start.all_saved_hashes(raw)==data["saved_sha256"],"Initial CFD manifest")
    t,folder=cont.at(raw,job,START)
    initial,fields=start.snapshot(raw,job,t,folder)
    for k,v in initial.items():cont.close(v,data["snapshots"][-1][k])
    cont.close(cont.face_rows(raw,job,folder),faces)
    with np.load(inputs/"cfd-report/field.npz",allow_pickle=False) as saved:
        require(set(saved.files)==set(fields),"Initial CFD field keys")
        for k,v in fields.items():np.testing.assert_array_equal(v,saved[k])
    result=gs.read(response/"result.json")
    feedback=gs.read(response/"wall-temperature-feedback.json")
    require(result["schema"]=="ipb-frozen-cfd-solid-response-v1" and
            feedback["schema"]=="ipb-proposed-cfd-wall-temperature-v1" and
            result["case"]==feedback["case"]==job["case"],"Wrong solid response")
    require(result["source_freefall_time"]==feedback["source_freefall_time"]==START and
            result["coupled_solution"] is feedback["coupled_solution"] is result["coefficient_accepted"] is
            result["connected_gap_conduction_included"] is False,"Expected frozen diagnostic")
    require(result["stationary_solid_diagnostic"] and all(r["relative_residual"]<1e-6 for r in result["body_balances"]),
            "Unverified initial solid response")
    g=job["geometry"];s=thermal["settings"]
    keep,nodes,tr,outer=solid.split_domain(xy,tri,grp,g)
    subxy,subgrp,subq=xy[nodes],grp[keep],q[keep]
    k=np.where(subgrp==32,s["cavity_k_W_mK"],s["metal_k_W_mK"])
    S_all,lengths,labels,ng=rad.interfaces(xy,tri,grp,g)
    sl=slice(ng,2*ng)
    old_rad=thermal["history"][-1]["radiation"]
    require(ng==old_rad["groups_per_phase"] and labels==old_rad["labels"],"Radiation grouping")
    cont.close(lengths.tolist(),old_rad["lengths_m"])
    S=S_all[sl,:][:,nodes].tocsr()
    M=rad.radiosity_matrix(lengths[sl],np.asarray(old_rad["view_factors_by_phase"][1]),
        [s["eps_conductor"]]*(ng-1)+[s["eps_shell_inner"]])
    def solve(loads,initial_C):
        return solid.solve(subxy,tr,k,subq,outer,s["ambient_C"],s["h_out_W_m2K"],s["eps_shell_outer"],
                           S,M,loads[nodes],initial_C)
    # Re-solve the original frozen solid independently, and compare actual
    # field, retained domain, loads and the stored feedback temperatures.
    original=solve(load,T[nodes])
    with np.load(response/"metal-field.npz",allow_pickle=False) as f:
        for name,v in (("xy_m",subxy),("triangles",tr),("groups",subgrp),
                       ("original_node_ids",nodes),("old_T_C",T[nodes]),("q_W_m3",subq)):
            np.testing.assert_array_equal(f[name],v)
        load_replay=compare_replayed_load(f["frozen_cfd_nodal_W_per_m"],load[nodes])
        print("Recomputed nodal load replay",load_replay,flush=True)
        np.testing.assert_allclose(f["T_C"],original["T_C"],rtol=0,atol=1e-7)
    whole=T.copy();whole[nodes]=original["T_C"]
    target=transfer.fem_edges(xy,tri,grp,g)
    specs=transfer.contour_specs(g)
    old_source=[dict(patch=r["patch"],a=np.asarray(r["start_xy_m"]),b=np.asarray(r["end_xy_m"]),
                     power=r["heat_into_gas_W_per_m"]) for r in faces]
    _,means,_,_,_,_=transfer.transfer(specs,old_source,target,whole+K0,len(T))
    np.testing.assert_allclose(means,[r["proposed_temperature_K"] for r in feedback["faces"]],rtol=0,atol=1e-7)
    return dict(receipts=receipts,raw=raw,job=job,folder=folder,fields=fields,initial=initial,
        faces=faces,feedback=feedback["faces"],thermal=thermal,original=original,load_replay=load_replay,
        xy=xy,tri=tri,grp=grp,T=T,nodes=nodes,subxy=subxy,subtri=tr,subgrp=subgrp,
        target=target,specs=specs,solve=solve,S=S,labels=labels[sl])


def canonical_restart_folder(root,job):
    """Normalize only the branch directory name to its OpenFOAM time format.

    A copied latestTime directory can have more significant digits than
    timePrecision. OpenFOAM reconstructs the name using controlDict, rather
    than necessarily using the literal directory name returned by Python.
    Do not edit any stored field or uniform/time metadata.
    """
    times=of.time_dirs(root)
    require(len(times)==1,"Expected a single copied positive-time checkpoint")
    t,folder=times[0]
    text=of.strip((root/"system/controlDict").read_text())
    formats=re.findall(r"\btimeFormat\s+(\w+)\s*;",text)
    precisions=re.findall(r"\btimePrecision\s+(\d+)\s*;",text)
    require(formats==["general"] and len(precisions)==1,"Unsupported time naming format")
    precision=int(precisions[0])
    require(10<=precision<=17 and math.isfinite(t) and t>0,"Invalid restart time precision")
    # Python's general formatting agrees with the observed OpenFOAM
    # timeName for the physical time range of this diagnostic.
    name=format(t,f".{precision}g")
    new=root/name
    shift=abs(float(name)-t)
    unit=job["conditions"]["freefall_time_s"]
    require(math.isfinite(unit) and unit>0 and shift/unit<1e-9,"Restart name would shift physical time")
    required=("p","p_rgh","T","U","uniform/time")
    require(all((folder/p).is_file() for p in required),"Incomplete copied restart fields")
    before={p.relative_to(folder).as_posix():temporal.file_hash(p) for p in folder.rglob("*") if p.is_file()}
    old_name=folder.name
    if new!=folder:
        require(not new.exists(),"Canonical time folder already exists")
        folder.rename(new)
    after={p.relative_to(new).as_posix():temporal.file_hash(p) for p in new.rglob("*") if p.is_file()}
    require(before==after,"Restart field bytes changed while normalizing name")
    receipt=dict(source_time_name=old_name,branch_time_name=new.name,time_precision=precision,
                 time_shift_s=shift,time_shift_freefall=shift/unit,checkpoint_files_preserved=True)
    print("Canonical branch restart",receipt,flush=True)
    return new,receipt


def configure(root,job):
    p=root/"system/controlDict"
    text=p.read_text()
    unit=job["conditions"]["freefall_time_s"]
    for key,v in (("endTime",END*unit),("writeInterval",INTERVAL*unit)):
        text,n=re.subn(r"(?m)^(\s*"+key+r"\s+)[^;]+;",lambda m:m[1]+of.number(v)+";",text)
        require(n==1,"Ambiguous time control")
    of.put(p,text)
    return restart.preserve_pressure(root,job)


def snapshot(root,job,t,folder,values,with_native=False):
    n=job["cells"]
    text=of.strip((folder/"T").read_text())
    T=of.parse_value(text,"internalField",n,1)[:,0]
    U=of.parse_value(of.strip((folder/"U").read_text()),"internalField",n,3)
    P=of.parse_value(of.strip((folder/"p").read_text()),"internalField",n,1)[:,0]
    require(all(np.isfinite(v).all() for v in (T,U,P)) and np.all(T>0) and np.all(P>0)
            and np.max(np.abs(U[:,2]))<1e-6,"Invalid gas field")
    with np.load(root/"mesh.npz",allow_pickle=False) as m:
        area,centers,owners,normals,areas,dist=(m[k] for k in
            ("cell_area","cell_centers","owners","face_normals","face_areas","face_owner_normal_distance"))
    flux={};native={};details={}
    if with_native:grad_text=of.strip((folder/"grad(T)").read_text())
    for patch in ("hot","cold"):
        p=job["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        wall=of.boundary_values(text,patch,p["count"],1)[:,0]
        np.testing.assert_allclose(wall,values[patch],rtol=0,atol=1e-7)
        k=prop.conductivity(wall,job)
        length=areas[a:b]/job["depth_virtual_m"]
        q=k*(wall-T[owners[a:b]])/dist[a:b]
        flux[patch]=float(np.dot(q,length))
        if with_native:
            grad=of.boundary_values(grad_text,patch,p["count"],3)
            native_q=k*np.sum(grad*normals[a:b],axis=1)
            native[patch]=float(np.dot(native_q,length))
            for i in range(a,b):
                details[i]=dict(wall_temperature_K=float(wall[i-a]),heat_into_gas_W_m2=float(native_q[i-a]),
                    heat_into_gas_W_per_m=float(native_q[i-a]*length[i-a]),
                    owner_gradient_heat_into_gas_W_m2=float(q[i-a]))
    fields=dict(T_K=T,U_m_s=U,p_Pa=P)
    rho=P/(prop.R*T);mass=float(np.dot(area,rho));speed=np.linalg.norm(U,axis=1)
    row=dict(time_s=t,time_freefall=t/job["conditions"]["freefall_time_s"],
        hot_W_per_m=flux["hot"],cold_W_per_m=-flux["cold"],
        net_wall_heat_into_gas_W_per_m=flux["hot"]+flux["cold"],
        temperature_min_K=float(T.min()),temperature_max_K=float(T.max()),
        mass_kg_per_m=mass,mass_relative_error=abs(mass/job["initial_mass_kg_per_m"]-1),
        max_velocity_m_s=float(speed.max()),max_Mach=float(np.max(speed/np.sqrt(prop.CP/(prop.CP-prop.R)*prop.R*T))),
        **cont.gas_energy(area,centers,fields,job["g_m_s2"]))
    if with_native:
        row["native_heat_into_gas_W_per_m"]=native
        row["owner_gradient_heat_into_gas_W_per_m"]=flux
        row["native_owner_relative_difference"]={p:abs(native[p]-flux[p])/max(1.,abs(native[p])) for p in native}
    return row,fields,details


def advance(case,root,name,relax):
    job=case["job"];source=case["raw"]
    restart.copy_case(source,case["folder"],root)
    shutil.copytree(source/"0",root/"0")
    folder,checkpoint_name=canonical_restart_folder(root,job)
    values=face_temperature_map(job,case["faces"],case["feedback"],relax)
    original={p.relative_to(folder).as_posix():temporal.file_hash(p) for p in folder.rglob("*") if p.is_file()}
    if relax:
        Tfile=folder/"T"
        of.put(Tfile,rewrite_temperature(Tfile.read_text(),job,values))
        # Old gradient is a derived result for different wall values.
        # Its source remains immutable; the branch must recompute it.
        if (folder/"grad(T)").exists():(folder/"grad(T)").unlink()
    for path,digest in original.items():
        if relax and path in ("T","grad(T)"):continue
        require(temporal.file_hash(folder/path)==digest,"Modified non-wall restart field")
    static=start.static_hashes(root)
    preserved=start.all_saved_hashes(root)
    first,fields,_=snapshot(root,job,float(folder.name),folder,values)
    for key,v in case["fields"].items():np.testing.assert_array_equal(v,fields[key])
    anchor=configure(root,job)
    require(anchor and anchor["new_reference_Pa"]==float(fields["p_Pa"][anchor["cell"]]),"Pressure anchor")
    of.command(root,[prop.SOLVER],f"solve-{END:g}.log")
    require(static==start.static_hashes(root),"Static input changed")
    require(all(temporal.file_hash(root/p)==d for p,d in preserved.items()),"Branch checkpoint changed")
    times=of.time_dirs(root)
    expected=[START+i*INTERVAL for i in range(round((END-START)/INTERVAL)+1)]
    require(len(times)==len(expected),"Missing output time")
    for (t,p),star in zip(times,expected):
        require(math.isclose(t/job["conditions"]["freefall_time_s"],star,abs_tol=1e-6) and (p/"uniform/time").is_file(),"Bad physical time")
    rows=[snapshot(root,job,t,p,values)[0] for t,p in times]
    # Native gradients from the actual variable-temperature solution.
    of.command(root,[prop.SOLVER,"-postProcess","-func","grad(T)","-latestTime"],"native-gradient-feedback.log")
    last,fields,details=snapshot(root,job,*times[-1],values,with_native=True)
    rows[-1]=last
    wall_rows=[]
    for face in case["faces"]:
        i=face["face"]
        require(i in details,"Missing native face")
        r={**face,**details[i]}
        require(math.isclose(r["heat_into_gas_W_per_m"],r["heat_into_gas_W_m2"]*r["length_m"],rel_tol=1e-10,abs_tol=1e-9),"Face power/length")
        wall_rows.append(r)
    for patch in ("hot","cold"):
        power=sum(r["heat_into_gas_W_per_m"] for r in wall_rows if r["patch"]==patch)
        require(math.isclose(power,last["native_heat_into_gas_W_per_m"][patch],rel_tol=1e-10,abs_tol=1e-8),"Native wall sum")
    # Energy integral uses owner gradients at sampled times, including the
    # post-jump initial wall. It is not a solver-exact integral.
    energy=cont.energy_balance(rows)
    lo=min(float(np.min(case["fields"]["T_K"])),*(float(v.min()) for v in values.values()))
    hi=max(float(np.max(case["fields"]["T_K"])),*(float(v.max()) for v in values.values()))
    tol=.005*(hi-lo)
    checks=dict(mass=max(r["mass_relative_error"] for r in rows)<.001,
        low_Mach=max(r["max_Mach"] for r in rows)<.01,
        bounded_temperature=all(lo-tol<=r["temperature_min_K"]<=r["temperature_max_K"]<=hi+tol for r in rows),
        native_owner_flux_1pct=max(last["native_owner_relative_difference"].values())<=.01)
    steps=timecheck.read_steps(root,window=(END-START)*job["conditions"]["freefall_time_s"])
    require(math.isclose(steps["end_time"]/job["conditions"]["freefall_time_s"],END,abs_tol=1e-6),"Actual time mismatch")
    return dict(name=name,relaxation=relax,checkpoint_name=checkpoint_name,wall_temperature_range_K={p:[float(v.min()),float(v.max())] for p,v in values.items()},
        pressure_anchor=anchor,snapshots=rows,energy_balance=energy,actual_steps=steps,
        checks=checks,transient_screen_passed=all(checks.values()),
        static_sha256=static,saved_sha256=start.all_saved_hashes(root)),wall_rows,fields


def solid_response(case,faces):
    source=[dict(patch=r["patch"],a=np.asarray(r["start_xy_m"]),b=np.asarray(r["end_xy_m"]),
                 power=r["heat_into_gas_W_per_m"]) for r in faces]
    whole=case["T"].copy();nodes=case["nodes"]
    whole[nodes]=case["original"]["T_C"]
    load,_,coverage,surfaces,weights,adjoint=transfer.transfer(case["specs"],source,case["target"],whole+K0,len(whole))
    require(not np.any(load[np.setdiff1d(np.arange(len(whole)),nodes)]),"Load outside retained solid")
    result=case["solve"](load,whole[nodes])
    temp=result["T_C"];tr=case["subtri"];grp=case["subgrp"]
    balances=[]
    for i,(name,mask,ids) in enumerate(solid.bodies(case["subxy"],tr,grp,case["job"]["geometry"])):
        require(name==case["labels"][i][2:] and set(case["S"][i].indices)<=set(ids),"Radiation/body identity")
        heat=float(result["joule"][ids].sum())
        cfd=float(load[nodes][ids].sum())
        radiation=float(result["internal_radiation"][i])
        outer=float(result["outer_convection"].sum()+result["outer_radiation"].sum()) if name=="shell_inner" else 0.
        residual=heat+cfd-radiation-outer
        denom=max(1.,abs(heat)+abs(cfd)+abs(radiation)+abs(outer))
        require(abs(residual)/denom<1e-6,"Body balance")
        balances.append(dict(body=name,joule_W_per_m=heat,cfd_into_metal_W_per_m=cfd,
            radiation_out_W_per_m=radiation,outer_heat_out_W_per_m=outer,
            residual_W_per_m=residual,relative_residual=abs(residual)/denom))
    whole[nodes]=temp
    proposed=np.zeros(len(faces))
    for i,u,v,a,b in weights:proposed[i]+=a*(whole[u]+K0)+b*(whole[v]+K0)
    imposed=np.array([r["wall_temperature_K"] for r in faces])
    residual=float(np.max(np.abs(proposed-imposed)))
    stats={key:solid.tf.group_stats(temp,tr,result["area"],grp==group) for key,group in (("main",2),("shell",12))}
    return dict(body_balances=balances,field_stats=stats,surfaces=surfaces,
        max_face_coverage_error=float(np.max(np.abs(coverage-1))),adjoint=adjoint,
        max_wall_temperature_residual_K=residual,connected_gap_conduction_included=False,
        max_nodal_residual_W_per_m=float(np.max(np.abs(result["nodal_residual"])))),temp,proposed


def run(repo,shape,root,out):
    require(os.environ.get("IPB_OPENFOAM_VERSION")=="2512","Wrong OpenFOAM runtime")
    root.mkdir(parents=True,exist_ok=False)
    case=load_case(repo,shape,root)
    raw_hash=start.all_saved_hashes(case["raw"])
    out.mkdir(parents=True,exist_ok=False)
    branches={}
    for name,relax in (("control",0.),("feedback",RELAX)):
        branch,faces,fields=advance(case,root/name,name,relax)
        branch["solid_response"],temp,proposed=solid_response(case,faces)
        branches[name]=branch
        gs.dump(out/(name+"-wall-flux.json"),dict(schema="ipb-feedback-wall-flux-diagnostic-v1",
            case=case["job"]["case"],branch=name,time_freefall=END,faces=faces,coefficient_accepted=False))
        gs.dump(out/(name+"-wall-temperature.json"),dict(schema="ipb-feedback-wall-temperature-diagnostic-v1",
            case=case["job"]["case"],branch=name,time_freefall=END,
            faces=[dict(face=r["face"],patch=r["patch"],imposed_temperature_K=r["wall_temperature_K"],
                        proposed_temperature_K=float(v),change_K=float(v-r["wall_temperature_K"])) for r,v in zip(faces,proposed)]))
        np.savez_compressed(out/(name+"-gas-field.npz"),**fields)
        np.savez_compressed(out/(name+"-solid-field.npz"),xy_m=case["subxy"],triangles=case["subtri"],groups=case["subgrp"],T_C=temp)
    require(start.all_saved_hashes(case["raw"])==raw_hash,"Original source state changed")
    a,b=branches["control"],branches["feedback"]
    flux_delta={p:b["snapshots"][-1]["native_heat_into_gas_W_per_m"][p]-a["snapshots"][-1]["native_heat_into_gas_W_per_m"][p] for p in ("hot","cold")}
    data=dict(schema="ipb-partitioned-feedback-diagnostic-v1",case=case["job"]["case"],
        source_artifacts=case["receipts"],source_freefall_time=START,end_freefall_time=END,
        original_solid_replayed=True,recomputed_load_replay=case['load_replay'],source_checkpoint_preserved=True,branches=branches,
        feedback_minus_control_native_heat_into_gas_W_per_m=flux_delta,
        one_feedback_cycle_executed=True,coupled_solution=False,coefficient_accepted=False,
        limitations=["One relaxed wall update and bounded transient; not a converged partitioned iteration",
          "Stationary solid solves use frozen gas snapshots and fixed archived Joule heat; no solid thermal storage or FEMM feedback",
          "Laminar 2D on one CFD mesh; no steady heat-transfer or spatial/time validation",
          "Energy diagnostic uses sampled owner-gradient heat, not solver-exact flux integration",
          "Native wall gradient is the transferred load; nonuniform wall discretization remains a separate error source"])
    gs.dump(out/"result.json",data)
    for name,r in branches.items():
        h=r["snapshots"][-1];s=r["solid_response"]
        print(f"{data['case']} {name}: native gas wall W/m {h['native_heat_into_gas_W_per_m']}; "
              f"main mean {s['field_stats']['main']['mean_C']:.7g} C; "
              f"wall residual {s['max_wall_temperature_residual_K']:.7g} K; "
              f"energy/throughput {100*r['energy_balance']['relative_to_throughput']:.7g}%; screens {r['checks']}",flush=True)


def summarize(root,out):
    cases=[]
    for shape in SOLID_PINS:
        r=gs.read(root/shape/"result.json")
        require(r["one_feedback_cycle_executed"] and r["coupled_solution"] is r["coefficient_accepted"] is False,
                "Wrong diagnostic flags")
        cases.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-partitioned-feedback-summary-v1",cases=cases,coupled_solution=False,coefficient_accepted=False))
    lines=["# One bounded thermal partitioned feedback cycle","",
        "| Case | Branch | Native hot into gas W/m | Native cold into gas W/m | Main mean C | Shell mean C | Next wall residual K | Transient screen |",
        "|---|---|---:|---:|---:|---:|---:|---|"]
    for r in cases:
        for name,b in r["branches"].items():
            h=b["snapshots"][-1]["native_heat_into_gas_W_per_m"];s=b["solid_response"]
            lines.append(f"| {r['case']} | {name} | {h['hot']:.6g} | {h['cold']:.6g} | {s['field_stats']['main']['mean_C']:.6g} | {s['field_stats']['shell']['mean_C']:.6g} | {s['max_wall_temperature_residual_K']:.6g} | {b['transient_screen_passed']} |")
    lines+=["","Same gas restart, fixed Joule sources; only the applied wall temperatures differ between branches.",
             "One exchange cycle executed; no coupled equilibrium or transient conjugate solution accepted."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--repo")
    p.add_argument("--shape",choices=SOLID_PINS)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.shape:p.error("repo and shape required")
        run(a.repo,a.shape,a.root,a.out)
    else:summarize(a.root,a.out)
