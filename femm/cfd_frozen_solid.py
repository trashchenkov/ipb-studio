#!/usr/bin/env python3
"""One-way stationary solid response to frozen, signed CFD wall loads.

This is an interface/energy-balance diagnostic, not a coupled solution.
Remove the connected gap from the thermal FEM. Retain archived Joule sources,
surface-group radiation and external Robin cooling. For a round hollow main
retain its disconnected passive conduction-only cavity as in the old model.
No original solver, archive or user contract is modified.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix, bmat, eye
from scipy.sparse.linalg import spsolve

import cfd_wall_transfer as w
import gap_radiation as rad
import thermal_field_study as tf
import geometry_study as gs
import natural_convection_study as prior
import openfoam_ipb_dimensional_continuation as cont
import openfoam_kg_stationary_time as temporal

TRANSFER_RUN=48715048206
TRANSFER_SHA="c70f0c0bcd3e1eb0e877003a1426ca7e12f63172"
TRANSFER_PINS={
    "circular":("cfd-wall-transfer-circular-1",16486992622,"bc83c4e6b738bf3525f0b81ef0b9f852bb9f705230e9a55f381128eee1592944"),
    "four_angles":("cfd-wall-transfer-four_angles-1",16487811044,"736ac312ff452e63d166e8b6f809fd420855bc7905c615f09d25bac8af1971ed"),
}
K0=273.15
SB=tf.SB


def require(ok,msg):
    if not ok:raise ValueError(msg)


def conduction_and_source(xy,tri,k,q):
    area,gx,gy=tf.mesh_geometry(xy,tri)
    n=len(xy)
    require(np.all(np.isfinite(k)) and np.all(k>0) and k.shape==(len(tri),),"Invalid conductivity")
    require(q.shape==(len(tri),3) and np.isfinite(q).all() and np.all(q>=0),"Invalid Joule source")
    loc=area[:,None,None]*k[:,None,None]*(gx[:,:,None]*gx[:,None,:]+gy[:,:,None]*gy[:,None,:])
    ii=np.repeat(tri,3,axis=1).ravel();jj=np.tile(tri,(1,3)).ravel()
    K=coo_matrix((loc.ravel(),(ii,jj)),shape=(n,n)).tocsr()
    f=np.zeros(n)
    np.add.at(f,tri.ravel(),(area[:,None]*(q.sum(axis=1)[:,None]+3*q)/18).ravel())
    require(math.isclose(float(f.sum()),float(np.dot(area,q.mean(axis=1))),rel_tol=1e-12,abs_tol=1e-10),
            "Joule quadrature does not conserve power")
    return K,f,area


def solve(xy,tri,k,q,outer,ambient,h,eps,S,M,wall,initial_C):
    """Signed Neumann heat input to disconnected solids; P1, nonlinear radiation."""
    n=len(xy)
    K,joule,area=conduction_and_source(xy,tri,k,q)
    require(wall.shape==initial_C.shape==(n,) and np.isfinite(wall).all() and np.isfinite(initial_C).all(),
            "Invalid prescribed nodal loads or initial temperature")
    require(h>0 and 0<=eps<=1 and ambient>-K0 and len(outer)>0,"Invalid outer cooling")
    require(S.shape[1]==n and M.shape==(S.shape[0],S.shape[0]),"Invalid radiation shape")
    require(np.allclose(np.asarray(S.sum(axis=1)).ravel(),1,rtol=0,atol=1e-12) and
            np.allclose(M,M.T,atol=1e-10,rtol=1e-9) and
            np.max(np.abs(M.sum(axis=1)))<1e-9,"Nonconservative surface radiation")
    require(np.all(np.isfinite(M)) and np.all(S.data>=0),"Invalid radiation coefficients")
    f=joule+wall
    require(float(f.sum())>0,"Pilot needs positive net source to cooled shell")
    length=np.linalg.norm(xy[outer[:,1]]-xy[outer[:,0]],axis=1)
    require(np.all(length>0),"Invalid exterior edge")
    t=np.array([(1-math.sqrt(.6))/2,.5,(1+math.sqrt(.6))/2])
    N=np.stack((1-t,t),axis=1)
    we=length[:,None]*np.array([5/18,8/18,5/18])[None,:]
    ei=np.repeat(outer,2,axis=1).ravel();ej=np.tile(outer,(1,2)).ravel()
    Ta=ambient+K0

    def boundary(u):
        rise=u[outer]@N.T
        T=Ta+rise
        qr=eps*SB*rise*(T+Ta)*(T*T+Ta*Ta)
        qc=h*rise
        load=np.zeros(n)
        np.add.at(load,outer.ravel(),(((qc+qr)*we)@N).ravel())
        deriv=h+4*eps*SB*T**3
        jac=np.einsum("eq,qi,qj->eij",deriv*we,N,N)
        B=coo_matrix((jac.ravel(),(ei,ej)),shape=(n,n)).tocsr()
        Ts=Ta+S@u
        power=SB*(M@(Ts**4-Ta**4))
        D=coo_matrix(M*(4*SB*Ts**3)[None,:]).tocsr()
        load+=S.T@power
        return load,B,D,power,(qc*we).sum(axis=1),(qr*we).sum(axis=1)

    u=initial_C-ambient
    scale=max(1.,float(np.abs(joule).sum()+np.abs(wall).sum()))
    limit=1e-8*scale
    step=math.inf
    history=[]
    for it in range(1,41):
        b,J,D,p,cv,rd=boundary(u)
        residual=K@u+b-f
        rn=float(np.linalg.norm(residual,np.inf))
        history.append(dict(iteration=it,max_residual_W_per_m=rn,max_temperature_C=float((u+ambient).max())))
        if rn<limit and (it==1 or step<1e-7):break
        A=bmat([[K+J,S.T],[-D@S,eye(S.shape[0],format="csr")]],format="csr")
        delta=spsolve(A,np.r_[-residual,np.zeros(S.shape[0])])[:n]
        require(np.isfinite(delta).all(),"Nonfinite thermal Newton step")
        norm=float(np.linalg.norm(residual))
        factor=1.
        for _ in range(24):
            v=u+factor*delta
            # Signed inputs may legitimately produce local subambient values.
            # The old positive-source subambient assertion is not applicable.
            if np.min(v+Ta)>0 and np.max(v+ambient)<=200.:
                bv,*_=boundary(v)
                if np.linalg.norm(K@v+bv-f)<=norm*(1-1e-4*factor)+limit:break
            factor*=.5
        else:raise RuntimeError("Signed-load thermal Newton line search failed")
        u=v
        step=float(np.max(np.abs(factor*delta)))
    else:raise RuntimeError("Signed-load thermal Newton did not converge")
    b,J,D,p,cv,rd=boundary(u)
    res=K@u+b-f
    require(np.isfinite(u).all() and np.max(u+ambient)<=200. and np.min(u+Ta)>0,"Outside pilot thermal range")
    require(abs(float(p.sum()))<1e-8*max(1.,float(np.abs(p).sum())),"Internal radiation balance")
    require(abs(float(cv.sum()+rd.sum()-f.sum()))<1e-6*scale,"Overall solid heat balance")
    return dict(T_C=u+ambient,joule=joule,area=area,outer_convection=cv,
                outer_radiation=rd,internal_radiation=p,nodal_residual=res,history=history)


def replay_inputs(repo,shape,root):
    root.mkdir(parents=True,exist_ok=False)
    cf,th,tr=(root/name for name in ("cfd-report","thermal","transfer"))
    _,cf_pin,th_pin=w.PINS[shape]
    receipts=[
        w.pinned(repo,w.CFD_RUN,w.CFD_SHA,"IPB bounded dimensional gap continuation",cf_pin,cf),
        w.pinned(repo,w.THERMAL_RUN,w.THERMAL_SHA,"IPB coupled distributed thermal field",th_pin,th),
        w.pinned(repo,TRANSFER_RUN,TRANSFER_SHA,"IPB conservative CFD wall transfer",TRANSFER_PINS[shape],tr)]
    data=gs.read(cf/"result.json")
    wall=gs.read(cf/"wall-flux.json")
    thermal=gs.read(th/"result.json")
    transfer_result=gs.read(tr/"result.json")
    saved=gs.read(tr/"transfer.json")
    case="circular-physical" if shape=="circular" else "angles-physical"
    require(data["job"]["case"]==wall["case"]==transfer_result["case"]==case,"Wrong case")
    require(data["schema"]=="ipb-dimensional-gap-continuation-v1" and data["transient_screen_passed"],
            "Wrong CFD source")
    require(wall["schema"]=="ipb-cfd-wall-flux-diagnostic-v1" and wall["time_freefall"]==3.,"Wrong wall time")
    require(transfer_result["schema"]=="ipb-wall-transfer-diagnostic-v1" and
            saved["schema"]=="ipb-wall-transfer-weights-v1","Wrong transfer schema")
    require(data["stationary_confirmed"] is wall["stationary_confirmed"] is False and
            data["coefficient_accepted"] is wall["coefficient_accepted"] is transfer_result["coefficient_accepted"] is False and
            saved["coupled_solution"] is transfer_result["coupled_solution"] is False,"Expected transient interface evidence")
    require(temporal.file_hash(cf/"wall-flux.json")==transfer_result["source_wall_sha256"],"Wall hash mismatch")
    target_sha=temporal.file_hash(th/"thermal-field.npz")
    require(target_sha==transfer_result["target_mesh_sha256"]==saved["target_mesh_sha256"],"Wrong target mesh")
    archive=gs.read(prior.ARCHIVE)
    old,=[r for r in archive["cases"] if r["case"]==data["job"]["source_case"]]
    cont.close(thermal,old)
    g=data["job"]["geometry"]
    require(thermal["converged"] and thermal["final_job"]["geometry"]==g,"Wrong archived thermal geometry")
    with np.load(th/"thermal-field.npz",allow_pickle=False) as p:
        xy,tri,grp,T,q=(p[k].copy() for k in ("xy_m","triangles","groups","T_C","q_W_m3"))
    require(xy.ndim==2 and xy.shape[1]==2 and np.isfinite(xy).all() and
            tri.shape==(len(grp),3) and tri.dtype.kind in "iu" and np.all((tri>=0)&(tri<len(xy))) and
            T.shape==(len(xy),) and np.isfinite(T).all() and q.shape==(len(tri),3) and
            np.isfinite(q).all() and np.all(q>=0),"Malformed thermal fields")
    area,*_=tf.mesh_geometry(xy,tri)
    require(np.all(q[grp>=30]==0),"Unexpected air source")
    for r in thermal["history"][-1]["regions"]:
        mask=grp==r["group"];require(np.any(mask),"Missing metal")
        stats=tf.group_stats(T,tri,area,mask)
        for key in ("mean_C","min_C","max_C","area_mm2"):cont.close(stats[key],r[key])
        cont.close(float(np.dot(area[mask],q[mask].mean(axis=1))),r["mapped_loss_W_per_m"])
    faces=wall["faces"]
    source=[dict(patch=r["patch"],a=np.asarray(r["start_xy_m"]),b=np.asarray(r["end_xy_m"]),
                 power=r["heat_into_gas_W_per_m"]) for r in faces]
    target=w.fem_edges(xy,tri,grp,g)
    specs=w.contour_specs(g)
    load,means,cov,surfaces,weights,adj=w.transfer(specs,source,target,T+K0,len(T))
    cont.close(saved["source_face_ids"],[r["face"] for r in faces])
    cont.close(saved["source_heat_into_gas_W_per_m"],[r["power"] for r in source])
    cont.close(saved["target_nodal_heat_into_metal_W_per_m"],[[int(i),float(load[i])] for i in np.flatnonzero(load)])
    cont.close(saved["target_temperature_face_mean_K"],means.tolist())
    cont.close(saved["overlap_weights"],weights)
    cont.close(transfer_result["surfaces"],surfaces)
    cont.close(transfer_result["adjoint"],adj)
    return receipts,thermal,data,faces,xy,tri,grp,T,q,load,weights


def split_domain(xy,tri,grp,g):
    """Retain only phase B metal plus the round conductor's closed cavity."""
    shape=g.get("conductor_shape","circular")
    keep=np.isin(grp,[2,12,32] if shape=="circular" else [2,12])
    require(set(grp[keep])==({2,12,32} if shape=="circular" else {2,12}),"Missing retained domain")
    nodes,inv=np.unique(tri[keep].ravel(),return_inverse=True)
    remap=np.full(len(xy),-1,int)
    remap[nodes]=np.arange(len(nodes))
    subtri=inv.reshape(-1,3)
    # External Robin boundary is extracted BEFORE removing the connected gap;
    # the newly exposed gap interfaces must NOT see exterior air.
    all_outer,owners=tf.exterior_edges(tri,grp)
    outer=remap[all_outer[owners==12]]
    require(len(outer)>0 and np.all(outer>=0),"Missing exterior shell")
    outer_length=float(np.linalg.norm(xy[nodes][outer[:,1]]-xy[nodes][outer[:,0]],axis=1).sum())
    require(abs(outer_length/(math.pi*g["shell_outer_diameter_mm"]*.001)-1)<.002,"Unexpected outer perimeter")
    return keep,nodes,subtri,outer


def bodies(xy,tri,grp,g):
    """Disjoint node sets for the main (or each L profile) and shell."""
    is_angles=g.get("conductor_shape","circular")=="four_angles"
    names=list(w.LABELS) if is_angles else ["main"]
    masks=[]
    if is_angles:
        center=np.asarray(w.phase_centers(g,g["shell_outer_diameter_mm"]/2)[1])*.001
        mid=xy[tri].mean(axis=1)-center
        for sx,sy in ((1,1),(-1,1),(-1,-1),(1,-1)):
            masks.append((grp==2)&(sx*mid[:,0]>0)&(sy*mid[:,1]>0))
    else:masks.append(np.isin(grp,[2,32]))
    names.append("shell_inner");masks.append(grp==12)
    require(np.all(np.sum(masks,axis=0)==1),"Solid partition incomplete")
    node_sets=[np.unique(tri[m]) for m in masks]
    all_nodes=np.concatenate(node_sets)
    require(len(np.unique(all_nodes))==len(all_nodes)==len(xy),"Distinct bodies share nodes or leave orphans")
    return list(zip(names,masks,node_sets))


def run(repo,shape,root,out):
    receipts,thermal,data,faces,xy,tri,grp,T,q,load,weights=replay_inputs(repo,shape,root)
    g=thermal["final_job"]["geometry"];settings=thermal["settings"]
    keep,nodes,tr,outer=split_domain(xy,tri,grp,g)
    require(not np.any(load[np.setdiff1d(np.arange(len(xy)),nodes)]),"CFD load on excluded nodes")
    subxy,subgrp,subq=xy[nodes],grp[keep],q[keep]
    k=np.where(subgrp==32,settings["cavity_k_W_mK"],settings["metal_k_W_mK"])
    # Use exactly the archived group view factors, recompute surface weights
    # from the full conforming mesh before removing the connected gas.
    S_all,lengths,labels,ng=rad.interfaces(xy,tri,grp,g)
    sl=slice(ng,2*ng)
    saved=thermal["history"][-1]["radiation"]
    require(ng==saved["groups_per_phase"] and labels==saved["labels"],"Wrong radiation groups")
    cont.close(lengths.tolist(),saved["lengths_m"])
    S=S_all[sl,:][:,nodes].tocsr()
    M=rad.radiosity_matrix(lengths[sl],np.asarray(saved["view_factors_by_phase"][1]),
                           [settings["eps_conductor"]]*(ng-1)+[settings["eps_shell_inner"]])
    old_surface=S@T[nodes]
    cont.close(old_surface.tolist(),saved["surface_mean_C"][sl])
    old_rad=SB*(M@((old_surface+K0)**4-(settings["ambient_C"]+K0)**4))
    cont.close(old_rad.tolist(),saved["net_outgoing_W_per_m"][sl])
    solution=solve(subxy,tr,k,subq,outer,settings["ambient_C"],settings["h_out_W_m2K"],
                   settings["eps_shell_outer"],S,M,load[nodes],T[nodes])
    temp=solution["T_C"]
    balance=[]
    for i,(name,mask,ids) in enumerate(bodies(subxy,tr,subgrp,g)):
        require(name==labels[ng+i][2:],"Radiation/body order mismatch")
        require(set(S[i].indices)<=set(ids),"Radiation applied to wrong solid")
        heat=float(solution["joule"][ids].sum())
        cfd=float(load[nodes][ids].sum())
        radiation=float(solution["internal_radiation"][i])
        outer_heat=float(solution["outer_convection"].sum()+solution["outer_radiation"].sum()) if name=="shell_inner" else 0.
        res=heat+cfd-radiation-outer_heat
        denom=max(1.,abs(heat)+abs(cfd)+abs(radiation)+abs(outer_heat))
        require(abs(res)/denom<1e-6,f"Individual solid heat balance failed: {name}: {res}")
        metal=mask&(subgrp<20)
        stats=tf.group_stats(temp,tr,solution["area"],metal)
        old_stats=tf.group_stats(T[nodes],tr,solution["area"],metal)
        balance.append(dict(body=name,**stats,old_mean_C=old_stats["mean_C"],
            mean_change_K=stats["mean_C"]-old_stats["mean_C"],joule_W_per_m=heat,
            cfd_into_metal_W_per_m=cfd,radiation_out_W_per_m=radiation,
            outer_heat_out_W_per_m=outer_heat,residual_W_per_m=res,
            relative_residual=abs(res)/denom))
    # The stored transfer weights also map the new target wall temperatures
    # to CFD face means. This is a proposed feedback boundary only.
    whole=T.copy();whole[nodes]=temp
    feedback=np.zeros(len(faces));cover=np.zeros(len(faces))
    for index,u,v,a,b in weights:
        feedback[index]+=a*(whole[u]+K0)+b*(whole[v]+K0)
        cover[index]+=a+b
    require(np.allclose(cover,1.,rtol=0,atol=1e-6),"Feedback coverage")
    old_bc=np.array([r["wall_temperature_K"] for r in faces])
    feedback_rows=[dict(face=r["face"],patch=r["patch"],old_imposed_temperature_K=float(t0),
                        proposed_temperature_K=float(t1),change_K=float(t1-t0))
                   for r,t0,t1 in zip(faces,old_bc,feedback)]
    field_stats={}
    for group,key in ((2,"main"),(12,"shell")):
        field_stats[key]=dict(old=tf.group_stats(T[nodes],tr,solution["area"],subgrp==group),
                             frozen_flux=tf.group_stats(temp,tr,solution["area"],subgrp==group))
    result=dict(schema="ipb-frozen-cfd-solid-response-v1",case=data["job"]["case"],source_artifacts=receipts,
        source_freefall_time=3.,retained_groups=sorted(set(map(int,subgrp))),
        excluded_connected_gap_triangles=int(np.count_nonzero(grp==42)),nodes=len(nodes),triangles=len(tr),
        old_thermal_nodes=len(T),old_thermal_triangles=len(tri),outer_edges=len(outer),
        joule_W_per_m=float(solution["joule"].sum()),cfd_into_metal_W_per_m=float(load[nodes].sum()),
        outer_convection_W_per_m=float(solution["outer_convection"].sum()),
        outer_radiation_W_per_m=float(solution["outer_radiation"].sum()),
        internal_radiation_sum_W_per_m=float(solution["internal_radiation"].sum()),
        max_nodal_residual_W_per_m=float(np.max(np.abs(solution["nodal_residual"]))),
        body_balances=balance,field_stats=field_stats,newton_history=solution["history"],
        max_proposed_wall_temperature_change_K=float(np.max(np.abs(feedback-old_bc))),
        connected_gap_conduction_included=False,passive_round_cavity_included=shape=="circular",
        stationary_solid_diagnostic=True,coupled_solution=False,coefficient_accepted=False,
        limitations=["Frozen transient gas flux, not gas equilibrium or a time-matched solid transient",
                     "Fixed Joule sources; no conductivity feedback to FEMM",
                     "Same archived group radiation and external heat transfer",
                     "Round closed inner cavity retained with conduction only",
                     "Proposed wall temperatures not applied to OpenFOAM"])
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",result)
    gs.dump(out/"wall-temperature-feedback.json",dict(schema="ipb-proposed-cfd-wall-temperature-v1",
        case=result["case"],source_freefall_time=3.,coupled_solution=False,faces=feedback_rows))
    np.savez_compressed(out/"metal-field.npz",xy_m=subxy,triangles=tr,groups=subgrp,
        original_node_ids=nodes,T_C=temp,old_T_C=T[nodes],q_W_m3=subq,
        frozen_cfd_nodal_W_per_m=load[nodes],nodal_residual_W_per_m=solution["nodal_residual"])
    print(f"{result['case']}: removed {result['excluded_connected_gap_triangles']} connected-gap triangles; {len(tr)} retained; "
          f"Joule={result['joule_W_per_m']:.9g}; CFD={result['cfd_into_metal_W_per_m']:.9g}; "
          f"outer={result['outer_convection_W_per_m']+result['outer_radiation_W_per_m']:.9g} W/m; "
          f"max body residual={max(abs(r['residual_W_per_m']) for r in balance):.6g} W/m",flush=True)
    for r in balance:print(r["body"],f"mean {r['old_mean_C']:.6g} -> {r['mean_C']:.6g} C; residual {r['residual_W_per_m']:.6g} W/m",flush=True)


def summarize(root,out):
    rows=[]
    for shape in TRANSFER_PINS:
        r=gs.read(root/shape/"result.json")
        require(r["coupled_solution"] is r["coefficient_accepted"] is r["connected_gap_conduction_included"] is False,
                "Wrong diagnostic flags")
        require(r["stationary_solid_diagnostic"] and all(q["relative_residual"]<1e-6 for q in r["body_balances"]),
                "Unverified solid response")
        rows.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-frozen-cfd-solid-summary-v1",cases=rows,
                                  coupled_solution=False,coefficient_accepted=False))
    lines=["# Frozen CFD flux: disconnected solid thermal diagnostic","",
        "| Case | Removed gap triangles | Joule W/m | CFD into metal W/m | Outer W/m | Main mean C (old / diagnostic) | Shell mean C (old / diagnostic) | Max solid residual W/m |",
        "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        m,s=(r["field_stats"][key] for key in ("main","shell"))
        lines.append(f"| {r['case']} | {r['excluded_connected_gap_triangles']} | {r['joule_W_per_m']:.6g} | {r['cfd_into_metal_W_per_m']:.6g} | {r['outer_convection_W_per_m']+r['outer_radiation_W_per_m']:.6g} | {m['old']['mean_C']:.6g} / {m['frozen_flux']['mean_C']:.6g} | {s['old']['mean_C']:.6g} / {s['frozen_flux']['mean_C']:.6g} | {max(abs(q['residual_W_per_m']) for q in r['body_balances']):.6g} |")
    lines+=["","Frozen transient wall loads only. These temperatures are not accepted coupled temperatures.",
              "No CFD or FEMM feedback solve has been performed."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--repo")
    p.add_argument("--shape",choices=TRANSFER_PINS)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.shape:p.error("repo and shape required")
        run(a.repo,a.shape,a.root,a.out)
    else:summarize(a.root,a.out)
