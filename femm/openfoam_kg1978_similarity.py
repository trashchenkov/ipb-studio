#!/usr/bin/env python3
"""Bounded full-annulus Boussinesq study against a secondary KG1978 reference.

Match reported Ra, Pr and the diameter ratio, not a fictitious atmospheric
nitrogen experiment. Use an independent log-conduction initialization,
not temperatures or fluxes fitted to measured data. No steady acceptance.
"""
from __future__ import annotations
import argparse
import math
import os
from pathlib import Path

import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_topology_study as topo
import openfoam_gap_diagnostics as diag
import openfoam_kg_grid_study as grid
import openfoam_kg_time_check as timecheck
import openfoam_kg_stationary_time as temporal

REF=gs.read(Path(__file__).with_name("kg1978_secondary_reference.json"))
EXP=REF["experiment"]
L=(EXP["outer_diameter_m"]-EXP["inner_diameter_m"])/2
RI=EXP["inner_diameter_m"]/(2*L)
RO=RI+1
CONDUCTION=2*math.pi/math.log(RO/RI)
CASES={"medium":(24,1,.02),"fine":(48,2,.01)}
ENDPOINTS=(20.,40.,60.)
INTERVAL=2.
BETA=1.5
WINDOWS=((40.,50.),(50.,60.))
SEED_AMPLITUDE=.001


def parameters(name):
    nr,split,dt=CASES[name]
    return dict(kind="kg1978_secondary_similarity",case=name,reference=REF,
        normalized_radii=[RI,RO],radial_intervals=nr,angular_intervals=144*split,
        polygon_sides=144,radial_grading_beta=BETA,analytic_conduction_flux=CONDUCTION,
        initialization="log radial conduction plus 0.001*sin(theta)*sin(pi*s) thermal perturbation",
        nominal_physical_time_scale_s=L/math.sqrt(9.81*EXP["reported_delta_T_K"]*L/EXP["mean_temperature_K"]),
        reported_Ra=EXP["Ra_gap"],reported_Pr=EXP["Pr"],
        dimensional_Ra_from_rounded_inputs=9.81*EXP["reported_delta_T_K"]*L**3/
            (EXP["mean_temperature_K"]*EXP["nu_m2_s"]*EXP["alpha_m2_s"]),
        max_Courant=.125,max_delta_t=dt)


def initial_theta(centers):
    r=np.linalg.norm(centers[:,:2],axis=1)
    s=(r-RI)/(RO-RI)
    assert np.all((s>=-1e-9)&(s<=1+1e-9))
    theta=np.log(RO/r)/math.log(RO/RI)
    theta+=SEED_AMPLITUDE*np.sin(np.arctan2(centers[:,1],centers[:,0]))*np.sin(math.pi*s)
    assert np.all((theta>=0)&(theta<=1))
    return theta


def control(root,end,dt):
    assert end in ENDPOINTS
    of.control(root,end,dt)
    p=root/"system/controlDict";s=p.read_text()
    for old,new in (("maxCo 0.25;","maxCo 0.125;"),("writeInterval 10;","writeInterval 2;"),
                    ("purgeWrite 5;","purgeWrite 0;"),("timePrecision 10;","timePrecision 12;")):
        assert s.count(old)==1;s=s.replace(old,new)
    of.put(p,s)


def setup(root,name):
    nr,split,dt=CASES[name]
    xy,tri,walls=topo.ring_mesh(RI,RO,nr,144,split)
    scales=(RI+grid.radial_fraction(nr,BETA))/(RI+np.linspace(0.,1.,nr+1))
    xy=xy*np.repeat(scales,144*split)[:,None]
    j=of.setup(root,xy,tri,walls,EXP["Ra_gap"],parameters(name),dt=dt,pr=EXP["Pr"])
    p=root/"system/fvSchemes";s=p.read_text()
    for old,new in (("div(phi,U) bounded Gauss upwind;","div(phi,U) bounded Gauss limitedLinearV 1;"),
                    ("div(phi,T) bounded Gauss upwind;","div(phi,T) bounded Gauss limitedLinear 1;")):
        assert s.count(old)==1;s=s.replace(old,new)
    assert s.count("limited 0.3333333333")==2
    of.put(p,s.replace("limited 0.3333333333","corrected"))
    with np.load(root/"mesh.npz",allow_pickle=False) as m:
        theta=initial_theta(m["cell_centers"])
    diag.set_field(root,"T",of.TC+theta,1)
    control(root,ENDPOINTS[0],dt)
    return j


def hashes(root,static=False):
    if static:
        files=[root/"job.json",root/"mesh.npz",root/"system/fvSchemes",root/"system/fvSolution"]
        for d in ("constant","0"):files.extend(p for p in (root/d).rglob("*") if p.is_file())
    else:files=[p for _,d in of.time_dirs(root) for p in d.rglob("*") if p.is_file()]
    return {p.relative_to(root).as_posix():temporal.file_hash(p) for p in files}


def sample(root,j,t,folder):
    h,T,U=of.snapshot(root,j,t,folder)
    with np.load(root/"mesh.npz",allow_pickle=False) as d:area=d["cell_area"]
    h.update(keq_hot=h["hot_flux"]/CONDUCTION,keq_cold=h["cold_flux"]/CONDUCTION,
             mean_theta=float(np.dot(area,T)/area.sum()),
             velocity_rms=float(np.sqrt(np.dot(area,np.sum(U*U,axis=1))/area.sum())))
    return h,T,U


def local_profiles(root,j,T):
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        centers,owners,dist,areas=(d[k] for k in ("cell_centers","owners","face_owner_normal_distance","face_areas"))
    result={}
    for patch,radius,wall,sign in (("hot",RI,1.,1.),("cold",RO,0.,-1.)):
        p=j["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        angles=np.degrees(np.arctan2(centers[owners[a:b],0],centers[owners[a:b],1]))%360
        flux=sign*(wall-T[owners[a:b]])/dist[a:b]
        values=flux*radius*math.log(RO/RI)
        order=np.argsort(angles);angles=angles[order];values=values[order]
        sample_angles=np.arange(0,181,10)
        left=np.interp(sample_angles,angles,values,period=360)
        right=np.interp((-sample_angles)%360,angles,values,period=360)
        result[patch]=dict(angle_deg=sample_angles.tolist(),mirror_mean_keq=((left+right)/2).tolist(),
            max_mirror_difference=float(np.max(np.abs(left-right))),all_angle_deg=angles.tolist(),
            all_local_keq=values.tolist(),integrated_flux=float(np.dot(flux,areas[a:b])/of.DEPTH))
    return result


def stats(rows,profiles):
    windows=[]
    for lo,hi in WINDOWS:
        r=[x for x in rows if lo-1e-8<=x["time_freefall"]<=hi+1e-8]
        assert len(r)==6
        t=np.array([x["time_freefall"] for x in r])
        assert abs(t[0]-lo)<1e-8 and abs(t[-1]-hi)<1e-8
        def mean(v):return np.trapezoid(v,t)/(hi-lo)
        fields={}
        for key in ("keq_hot","keq_cold","mean_theta","velocity_rms"):
            v=np.array([x[key] for x in r]);m=float(mean(v))
            fields[key]=dict(mean=m,std=float(math.sqrt(max(0.,mean((v-m)**2)))),min=float(v.min()),max=float(v.max()))
        h,c=(fields[k]["mean"] for k in ("keq_hot","keq_cold"))
        windows.append(dict(start=lo,end=hi,fields=fields,mean_wall_balance=abs(h-c)/max(abs(h),abs(c),1e-12)))
    a,b=[w["fields"] for w in windows]
    drift={k:abs(a[k]["mean"]-b[k]["mean"])/max(abs(a[k]["mean"]),abs(b[k]["mean"]),1e-12)
           for k in ("keq_hot","keq_cold","velocity_rms")}
    drift["mean_theta_absolute"]=abs(a["mean_theta"]["mean"]-b["mean_theta"]["mean"])
    last=(b["keq_hot"]["mean"]+b["keq_cold"]["mean"])/2
    # Compare broad readings from the graph only. No pass criterion for
    # experimental accuracy; these are not error bars from the experiment.
    visual=dict(mean_keq=last,hot_top_keq=profiles["hot"]["mirror_mean_keq"][0],
        hot_bottom_keq=profiles["hot"]["mirror_mean_keq"][-1],
        cold_top_keq=profiles["cold"]["mirror_mean_keq"][0],cold_bottom_keq=profiles["cold"]["mirror_mean_keq"][-1])
    comparison={k:dict(value=v,visual_band=REF["visual_bands"][k],inside_visual_band=REF["visual_bands"][k][0]<=v<=REF["visual_bands"][k][1]) for k,v in visual.items()}
    checks=dict(wall_balance=all(w["mean_wall_balance"]<.01 for w in windows),
        heat_drift=max(drift["keq_hot"],drift["keq_cold"])<.01,
        velocity_drift=drift["velocity_rms"]<.02,temperature_drift=drift["mean_theta_absolute"]<.005,
        bounded_temperature=all(-.005<=r["temperature_min"]<=r["temperature_max"]<=1.005 for r in rows))
    return dict(windows=windows,drift=drift,visual_comparison=comparison,checks=checks,
                finite_window_screen_passed=all(checks.values()),stationary_confirmed=False,validation_passed=False)


def run(root,out,name):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=setup(root,name);check=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in check and "Failed" not in check
    static=hashes(root,True);saved={};stages=[]
    for end in ENDPOINTS:
        control(root,end,j["max_delta_t"])
        of.command(root,[of.SOLVER],f"solve-{end:g}.log")
        assert static==hashes(root,True) and all(temporal.file_hash(root/p)==v for p,v in saved.items())
        times=of.time_dirs(root)
        assert len(times)==round(end/INTERVAL)
        for i,(t,p) in enumerate(times,1):
            assert math.isclose(t,INTERVAL*i,abs_tol=1e-7)
        h,T,U=sample(root,j,*times[-1])
        native=topo.native_check(root,j,h)
        stages.append(dict(end_freefall=end,snapshot=h,native_gradient=native,actual_steps=timecheck.read_steps(root,window=20.)))
        saved=hashes(root)
        print(name,end,h["keq_hot"],h["keq_cold"],native["passed"],flush=True)
    rows=[sample(root,j,t,p)[0] for t,p in of.time_dirs(root)]
    profiles=local_profiles(root,j,T)
    for patch,k in (("hot","hot_flux"),("cold","cold_flux")):
        assert math.isclose(profiles[patch]["integrated_flux"],h[k],rel_tol=1e-9)
    diagnostic=stats(rows,profiles)
    diagnostic["checks"]["native_gradient"]=all(s["native_gradient"]["passed"] for s in stages)
    diagnostic["finite_window_screen_passed"]=all(diagnostic["checks"].values())
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-kg1978-similarity-diagnostic-v1",job=j,
        snapshots=rows,stages=stages,local_profiles=profiles,diagnostics=diagnostic,
        static_sha256=static,saved_sha256=saved,stationary_confirmed=False,validation_passed=False))
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    print("Diagnostic",diagnostic,flush=True)


def summarize(root,out):
    results=[]
    for name in CASES:
        r=gs.read(root/name/"result.json")
        assert r["schema"]=="ipb-kg1978-similarity-diagnostic-v1" and r["job"]["case"]==name
        assert r["stationary_confirmed"] is r["validation_passed"] is False
        results.append(r)
    a,b=results
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-kg1978-similarity-summary-v1",cases=results,
        comparison_kind="combined space and time resolution sensitivity; not isolated spatial convergence",
        stationary_confirmed=False,validation_passed=False))
    lines=["# KG1978 secondary-reference Boussinesq pilot","",
           "| Grid | Cells | Mean hot keq | Mean cold keq | Balance % | Finite-window screen |",
           "|---|---:|---:|---:|---:|---|"]
    for r in results:
        w=r["diagnostics"]["windows"][-1]
        lines.append(f"| {r['job']['case']} | {r['job']['cells']} | {w['fields']['keq_hot']['mean']:.7g} | {w['fields']['keq_cold']['mean']:.7g} | {100*w['mean_wall_balance']:.6g} | {r['diagnostics']['finite_window_screen_passed']} |")
    lines+=["","Reference bands are approximate readings of Sandia Fig.5, not original numerical measurements.",
             "Both grids are 2-D laminar Boussinesq at reported Ra/Pr, not validated turbulent nitrogen.",
             "No experimental or stationarity acceptance. Space and time are changed together."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summarize"));p.add_argument("--case",choices=CASES)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if not a.case:p.error("case required")
        run(a.root,a.out,a.case)
    else:summarize(a.root,a.out)
