#!/usr/bin/env python3
"""Conservative wall transfer between independent CFD and thermal FEM meshes.

A common *nominal* contour parameter is used, not nearest-node assignment.
Circular chords use polar angle; straight profile sides use arclength.
Heat power is conserved on every contour side. The transpose temperature
transfer uses the same overlap weights. No coupled thermal solve is done.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import geometry_study as gs
from geometry import four_angles, phase_centers
import natural_convection_study as prior
import openfoam_ipb_dimensional_startup as startup
import openfoam_ipb_dimensional_continuation as cont
import workflow_artifacts as wa

CFD_RUN=48625623913
CFD_SHA="f6b0798b9875126ac331b8dfec0ea6e37b8e0693"
THERMAL_RUN=47354845145
THERMAL_SHA="e9b3a3d0539b9bad216cee276b1a0b8e080d144d"
PINS={
    "circular":(
        ("ipb-continuation-raw-circular-physical-1",16443818103,"5f4a2da1b1857518b2cdd68ed6dd6641d58d1894361e74ccdc40a7ceab360f7c"),
        ("ipb-continuation-report-circular-physical-1",16444732992,"f39d259a405ec21d47cb239b2e610efc14674c2eff714611e8aeaee631916263"),
        ("coupled-heat-final-circular-bonded-surface",15852891426,"efb5e7d09627754a39ef850c7494633371d46fc0f24d719c23ff9033ebfee5f1"),
    ),
    "four_angles":(
        ("ipb-continuation-raw-angles-physical-1",16444433317,"65ac5d285010629be166fa058a9cb938672b925a25be09024bd0a7cf863071e3"),
        ("ipb-continuation-report-angles-physical-1",16444418373,"d20bdb1390ec3d40813777cf7cd53c71a5413dd1c1ee2cd6d6179633174d6695"),
        ("coupled-heat-final-four_angles-bonded-surface",15852157815,"6cd7a052bff85785646defeac766eec8ff9308ece2cd17f4e7c43dcb22df90ea"),
    ),
}
TAU=2*math.pi
SIDE_TOL=1e-7
PARAM_TOL=2e-8
# Maximum geometric mismatch from the inscribed polygon, not a search radius.
CIRCLE_TOL=3e-4
LABELS=("NE","NW","SW","SE")
GAUSS_X,GAUSS_W=np.polynomial.legendre.leggauss(5)


def require(ok, message):
    if not ok:raise ValueError(message)


def pinned(repo,run_id,sha,workflow,pin,dest):
    run=wa.fetch_run(repo,run_id,1)
    wa.check_run(run,repo,workflow=workflow)
    require(run["id"]==run_id and run["run_attempt"]==1 and run["head_sha"]==sha,"Wrong source run")
    wa.require_current(run,repo)
    name,aid,digest=pin
    a=wa.select_artifact(run,repo,wa.list_artifacts(repo,run_id),name)
    require(a["id"]==aid and a["digest"]=="sha256:"+digest,"Wrong immutable artifact")
    meta=wa.download_artifact(run,repo,[a],name,dest)
    wa.require_current(run,repo)
    return dict(meta,run_id=run_id,run_attempt=1,source_commit_sha=sha,
                url=f"https://github.com/{repo}/actions/runs/{run_id}/attempts/1")


def contour_specs(g):
    shell=(g["shell_outer_diameter_mm"]/2-g["shell_wall_mm"])*.001
    result={"shell_inner":dict(kind="circle",extent=TAU,radius=shell,patch="cold")}
    if g.get("conductor_shape","circular")=="circular":
        result["main"]=dict(kind="circle",extent=TAU,radius=g["conductor_outer_diameter_mm"]*.0005,patch="hot")
    else:
        profiles,_=four_angles(g,shell*1000)
        for label,(polygon,_) in zip(LABELS,profiles):
            points=np.asarray(polygon,float)*.001
            for k,(a,b) in enumerate(zip(points,np.roll(points,-1,axis=0))):
                length=float(np.linalg.norm(b-a))
                result[f"{label}:{k}"]=dict(kind="line",extent=length,start=a,end=b,patch="hot")
    return result


def locate(specs,patch,a,b):
    """Return contour identity and parameters at the two endpoints.

    For circular chords we accept only the small known polygonal sagitta,
    not an arbitrary nearest wall. Each chord spans a minor angle.
    """
    a,b=np.asarray(a,float),np.asarray(b,float)
    require(a.shape==b.shape==(2,) and np.isfinite([a,b]).all() and np.linalg.norm(b-a)>1e-10,"Invalid segment")
    found=[]
    for name,s in specs.items():
        if s["patch"]!=patch:continue
        if s["kind"]=="circle":
            r=s["radius"]
            radii=np.linalg.norm([a,b],axis=1)
            if np.max(np.abs(radii-r))>CIRCLE_TOL:continue
            x,y=(math.atan2(p[1],p[0])%TAU for p in (a,b))
            delta=(y-x+math.pi)%TAU-math.pi
            if abs(delta)>1e-10 and abs(delta)<.1:
                found.append((name,x,x+delta))
        else:
            u=(s["end"]-s["start"])/s["extent"]
            z=np.asarray([a-s["start"],b-s["start"]])
            x,y=z@u
            dist=np.linalg.norm(z-np.outer([x,y],u),axis=1)
            if np.max(dist)<=SIDE_TOL and min(x,y)>=-SIDE_TOL and max(x,y)<=s["extent"]+SIDE_TOL and abs(x-y)>1e-10:
                found.append((name,float(np.clip(x,0,s["extent"])),float(np.clip(y,0,s["extent"]))))
    require(len(found)==1,f"Unmatched or ambiguous {patch} segment {a} -> {b}")
    return found[0]


def pieces(spec,name,a,b):
    """Split periodic intervals without losing the original interpolation."""
    lo,hi=min(a,b),max(a,b)
    extent=spec["extent"]
    if spec["kind"]=="line":
        return [(lo,hi,0.)]
    result=[]
    for shift in (-extent,0.,extent):
        x,y=max(0.,lo+shift),min(extent,hi+shift)
        if y-x>1e-12:result.append((x,y,shift))
    require(math.isclose(sum(y-x for x,y,_ in result),hi-lo,abs_tol=1e-10),"Periodic coverage")
    return result


def partition(specs,records):
    result={name:[] for name in specs}
    for i,r in enumerate(records):
        name,a,b=locate(specs,r["patch"],r["a"],r["b"])
        for lo,hi,shift in pieces(specs[name],name,a,b):
            result[name].append(dict(lo=lo,hi=hi,shift=shift,a=a,b=b,index=i))
    for name,rows in result.items():
        rows.sort(key=lambda r:r["lo"])
        require(bool(rows),f"Missing contour {name}")
        pos=0.
        for row in rows:
            require(abs(row["lo"]-pos)<PARAM_TOL,f"Gap or overlapping segments on {name}: {row['lo']-pos}")
            require(row["hi"]>row["lo"],"Invalid segment span")
            pos=row["hi"]
        require(abs(pos-specs[name]["extent"])<PARAM_TOL,f"Incomplete contour {name}")
    return result


def right_basis(spec,record,piece,x):
    """P1 basis at the second target node, evaluated on the actual chord.

    For circles, intersect the ray with the target's straight edge; do
    not assume linear interpolation in theta. Straight sides are linear.
    """
    t=x-piece["shift"]
    if spec["kind"]=="line":
        value=(t-piece["a"])/(piece["b"]-piece["a"])
    else:
        a,b=record["a"],record["b"]
        d=b-a
        u=np.array([np.cos(t),np.sin(t)]).T
        cross_a=a[0]*u[:,1]-a[1]*u[:,0]
        cross_d=d[0]*u[:,1]-d[1]*u[:,0]
        require(np.all(np.abs(cross_d)>1e-12),"Degenerate chord")
        value=-cross_a/cross_d
    require(np.all((value>=-1e-6)&(value<=1+1e-6)),"Invalid P1 weights")
    return np.clip(value,0,1)


def transfer(specs,source,target,temperature,n_nodes):
    """Return nodal heat *into metal*, and target-temperature face means.

    Each source power is uniformly distributed in its contour coordinate;
    overlap weights integrate the target P1 basis. The adjoint temperature
    transfer preserves discrete work. No flux sign reversal is hidden.
    """
    require(len(temperature)==n_nodes and np.isfinite(temperature).all(),"Bad temperature field")
    sgroups,tgroups=partition(specs,source),partition(specs,target)
    loads=np.zeros(n_nodes)
    face_average=np.zeros(len(source))
    face_coverage=np.zeros(len(source))
    surfaces={}
    weights=[]
    for name,spec in specs.items():
        s,t=sgroups[name],tgroups[name]
        i=j=0
        transferred=0.;source_sum=0.;absolute_sum=0.
        for r in s:
            power=float(source[r["index"]]["power"])
            part=(r["hi"]-r["lo"])/abs(r["b"]-r["a"])
            source_sum+=power*part;absolute_sum+=abs(power)*part
        while i<len(s) and j<len(t):
            a,b=s[i],t[j]
            lo,hi=max(a["lo"],b["lo"]),min(a["hi"],b["hi"])
            if hi>lo:
                face=source[a["index"]]
                edge=target[b["index"]]
                x=(lo+hi)/2+GAUSS_X*(hi-lo)/2
                frac=(hi-lo)/abs(a["b"]-a["a"])
                right=frac*float(np.dot(GAUSS_W,right_basis(spec,edge,b,x))/2)
                left=frac-right
                require(min(left,right)>=-1e-12,"Negative transfer weight")
                u,v=edge["nodes"]
                p=float(face["power"])
                loads[u]-=p*left
                loads[v]-=p*right
                transferred-=p*frac
                face_average[a["index"]]+=temperature[u]*left+temperature[v]*right
                face_coverage[a["index"]]+=frac
                weights.append([a["index"],int(u),int(v),left,right])
            if a["hi"]<=b["hi"]:i+=1
            else:j+=1
        error=transferred+source_sum
        require(abs(error)<=1e-8*max(1.,absolute_sum),f"Nonconservative transfer: {name}")
        surfaces[name]=dict(source_heat_into_gas_W_per_m=source_sum,
                            mapped_heat_into_metal_W_per_m=transferred,
                            absolute_source_heat_W_per_m=absolute_sum,residual_W_per_m=error)
    require(np.allclose(face_coverage,1.,rtol=0,atol=1e-6),"Incomplete source face coverage")
    power=np.array([r["power"] for r in source])
    require(abs(float(loads.sum()+power.sum()))<=1e-8*max(1.,float(np.abs(power).sum())),"Global conservation")
    work1=float(np.dot(loads,temperature))
    work2=float(-np.dot(power,face_average))
    require(abs(work1-work2)<=1e-10*max(1.,float(np.dot(np.abs(power),np.abs(face_average)))),"Adjoint work mismatch")
    return loads,face_average,face_coverage,surfaces,weights,dict(
        metal_nodal_work_W_K_per_m=work1,gas_face_work_with_opposite_sign_W_K_per_m=work2,
        residual_W_K_per_m=work1-work2)


def fem_edges(xy,tri,grp,g):
    """Extract phase B metal/connected-gap edges; exclude outer shell and cavity."""
    edges=np.sort(tri[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
    owners=np.repeat(grp,3)
    unique,inv,count=np.unique(edges,axis=0,return_inverse=True,return_counts=True)
    require(np.all((count==1)|(count==2)),"Nonmanifold thermal mesh")
    order=np.argsort(inv,kind="stable")
    offsets=np.r_[0,np.cumsum(count)[:-1]]
    ix=np.flatnonzero(count==2)
    a=owners[order[offsets[ix]]];b=owners[order[offsets[ix]+1]]
    metal,gas=np.minimum(a,b),np.maximum(a,b)
    center=np.asarray(phase_centers(g,g["shell_outer_diameter_mm"]/2)[1])*.001
    result=[]
    for edge,k in zip(unique[ix[(gas==42)&np.isin(metal,[2,12])]],metal[(gas==42)&np.isin(metal,[2,12])]):
        u,v=map(int,edge)
        result.append(dict(nodes=(u,v),patch="hot" if k==2 else "cold",a=xy[u]-center,b=xy[v]-center))
    require(set(r["patch"] for r in result)=={"hot","cold"},"Missing FEM interfaces")
    return result


def run(repo,shape,root,out):
    root.mkdir(parents=True,exist_ok=False)
    raw,report,fem=(root/p for p in ("cfd","cfd-report","thermal"))
    a,b,c=PINS[shape]
    origins=[pinned(repo,CFD_RUN,CFD_SHA,"IPB bounded dimensional gap continuation",a,raw),
             pinned(repo,CFD_RUN,CFD_SHA,"IPB bounded dimensional gap continuation",b,report),
             pinned(repo,THERMAL_RUN,THERMAL_SHA,"IPB coupled distributed thermal field",c,fem)]
    data=gs.read(report/"result.json");w=gs.read(report/"wall-flux.json")
    job=gs.read(raw/"job.json");g=job["geometry"]
    case="circular-physical" if shape=="circular" else "angles-physical"
    require(data["schema"]=="ipb-dimensional-gap-continuation-v1" and data["job"]==job and job["case"]==case,
            "Wrong CFD result")
    require(data["stationary_confirmed"] is False and data["coefficient_accepted"] is False and data["transient_screen_passed"],
            "Expected only successful transient diagnostic")
    require(startup.static_hashes(raw)==data["static_sha256"] and startup.all_saved_hashes(raw)==data["saved_sha256"],
            "CFD manifest mismatch")
    t,p=cont.at(raw,job,3.)
    h,fields=startup.snapshot(raw,job,t,p)
    for k,v in h.items():cont.close(v,data["snapshots"][-1][k])
    with np.load(report/"field.npz",allow_pickle=False) as saved:
        require(set(saved.files)==set(fields),"Unexpected CFD field payload")
        for k,v in fields.items():np.testing.assert_array_equal(saved[k],v)
    actual=cont.face_rows(raw,job,p)
    require(w["case"]==case and w["schema"]=="ipb-cfd-wall-flux-diagnostic-v1" and
            w["source_mesh_sha256"]==data["static_sha256"]["mesh.npz"] and w["time_freefall"]==3.,
            "Wrong wall export")
    require(w["coefficient_accepted"] is False and w["stationary_confirmed"] is False,"Unexpected coefficient status")
    cont.close(actual,w["faces"])
    thermal=gs.read(fem/"result.json")
    archive=gs.read(prior.ARCHIVE)
    old,=[x for x in archive["cases"] if x["case"]==job["source_case"]]
    cont.close(thermal,old)
    require(thermal["converged"] and thermal["final_job"]["geometry"]==g and
            thermal["case"]==job["source_case"],"Wrong target geometry")
    with np.load(fem/"thermal-field.npz",allow_pickle=False) as f:
        xy,tri,grp,T=(f[k].copy() for k in ("xy_m","triangles","groups","T_C"))
    require(xy.ndim==2 and xy.shape[1]==2 and np.isfinite(xy).all() and
            tri.shape==(len(grp),3) and tri.dtype.kind in "iu" and
            np.all((tri>=0)&(tri<len(xy))) and T.shape==(len(xy),),"Bad thermal mesh")
    # Cross-check six area-weighted metal means against the exact archived result.
    points=xy[tri]
    d1,d2=points[:,1]-points[:,0],points[:,2]-points[:,0]
    area=np.abs(d1[:,0]*d2[:,1]-d1[:,1]*d2[:,0])/2
    require(np.all(area>0),"Degenerate FEM triangle")
    for r in thermal["history"][-1]["regions"]:
        m=grp==r["group"];require(np.any(m),"Missing metal group")
        v=float(np.dot(area[m],T[tri[m]].mean(axis=1))/area[m].sum())
        require(math.isclose(v,r["mean_C"],abs_tol=1e-7,rel_tol=1e-9),"Thermal field mean mismatch")
    source=[dict(patch=r["patch"],a=np.asarray(r["start_xy_m"]),b=np.asarray(r["end_xy_m"]),
                 power=r["heat_into_gas_W_per_m"]) for r in actual]
    require(all(math.isfinite(r["power"]) for r in source),"Nonfinite source load")
    target=fem_edges(xy,tri,grp,g)
    specs=contour_specs(g)
    loads,means,coverage,surfaces,weights,work=transfer(specs,source,target,T+273.15,len(xy))
    # Every nonzero load must belong to a phase-B gas/metal interface.
    valid={node for e in target for node in e["nodes"]}
    require(set(np.flatnonzero(loads))<=valid,"Load outside target interface")
    out.mkdir(parents=True,exist_ok=False)
    source_power=float(sum(r["power"] for r in source))
    result=dict(schema="ipb-wall-transfer-diagnostic-v1",case=case,source_artifacts=origins,
        source_face_count=len(source),target_edge_count=len(target),
        source_heat_into_gas_W_per_m=source_power,mapped_heat_into_metal_W_per_m=float(loads.sum()),
        max_face_coverage_error=float(np.max(np.abs(coverage-1))),surfaces=surfaces,adjoint=work,
        target_mesh_sha256=startup.temporal.file_hash(fem/"thermal-field.npz"),
        source_wall_sha256=startup.temporal.file_hash(report/"wall-flux.json"),
        coefficient_accepted=False,coupled_solution=False,
        limitations=["Frozen transient t*=3 CFD flux, not equilibrium",
                     "Target temperature is from the old effective-conductivity solution",
                     "Nominal contour projection: circular chords use angle, profile sides use arclength",
                     "Conservation does not prove spatial accuracy, physical coupling or convergence"])
    gs.dump(out/"result.json",result)
    gs.dump(out/"transfer.json",dict(schema="ipb-wall-transfer-weights-v1",
        source_face_ids=[r["face"] for r in actual],source_heat_into_gas_W_per_m=[r["power"] for r in source],
        target_nodal_heat_into_metal_W_per_m=[[int(i),float(loads[i])] for i in np.flatnonzero(loads)],
        target_temperature_face_mean_K=means.tolist(),overlap_weights=weights,
        target_mesh_sha256=result["target_mesh_sha256"],coupled_solution=False))
    print(f"{case}: {len(source)} faces -> {len(target)} edges; gas {source_power:.9g} W/m, metal {loads.sum():.9g} W/m; max coverage error {result['max_face_coverage_error']:.6g}; adjoint residual {work['residual_W_K_per_m']:.6g}",flush=True)
    for name,v in surfaces.items():
        print(name,f"gas {v['source_heat_into_gas_W_per_m']:.9g} W/m; residual {v['residual_W_per_m']:.6g}",flush=True)


def summarize(root,out):
    rows=[]
    for shape in PINS:
        r=gs.read(root/shape/"result.json")
        require(r["coupled_solution"] is False and r["coefficient_accepted"] is False,"Wrong status")
        rows.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-wall-transfer-summary-v1",cases=rows,coupled_solution=False))
    lines=["# Conservative CFD-to-FEM transfer (real archived fields)","",
           "| Case | CFD faces | FEM edges | Gas W/m | Metal W/m | Max coverage error | Adjoint residual W K/m |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        lines.append(f"| {r['case']} | {r['source_face_count']} | {r['target_edge_count']} | {r['source_heat_into_gas_W_per_m']:.9g} | {r['mapped_heat_into_metal_W_per_m']:.9g} | {r['max_face_coverage_error']:.6g} | {r['adjoint']['residual_W_K_per_m']:.6g} |")
    lines+=["","Transfer diagnostics only, no new metal or gas solve; see per-contour checks and retained weights."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--repo")
    p.add_argument("--shape",choices=PINS)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.repo or not a.shape:p.error("repo and shape required")
        run(a.repo,a.shape,a.root,a.out)
    else:summarize(a.root,a.out)
