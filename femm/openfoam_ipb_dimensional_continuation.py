#!/usr/bin/env python3
"""Independent startup replay and bounded dimensional IPB continuation.

No change to KG or the original startup solver. Preserve the exact selected
attempt, ZIPs, initial mesh and all positive-time files. Export face-resolved
signed wall heat flows and diagnose transient total gas energy conservation.
This is not a steady heat-transfer or conjugate heat-transfer model.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path
import re

import numpy as np
import geometry_study as gs
import openfoam_ipb_dimensional_startup as start
import openfoam_gap_study as of
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_time_check as timecheck
import workflow_artifacts as wa

SOURCE_RUN=48623702801
SOURCE_SHA="b2a7768f81e7a4e17ddc65deb3205653b24e3ffc"
PINS={
    "circular-bridge": ((16445091849,"98ebd3d129214281ce52180f75d462170cc9c08f880fe6b48b7a7e1a2ad52c7b"),
                        (16444801375,"fb01891c77d4cdc31fc5320e9e443edef455ce128c0011c63a64e5df9bf5c6e3")),
    "circular-physical": ((16444721325,"d0fe05f3eb1d1c1ac7109f0acc2ff3980df20df86a9ee793c200ef90fcb5edcb"),
                          (16444582019,"75f44a48d573beab7933f13a907be2ef721f5c201abcc1a2fb89b4a7ed9842d2")),
    "angles-bridge": ((16444496413,"5855fa78e4c30bf6d359e081df115444f7b08097d5d978d2c43217502c08bc84"),
                      (16443887414,"b044a88429c043275bdd99a3310bf2a97269bd196545a5b64ad89f7e00d2c6f1")),
    "angles-physical": ((16444461442,"cce81ecaadd5a70a34f2f69c4e4bac77e1f84cb2ccb2326824c00c99f2830479"),
                        (16444426516,"dda709cfa0c5393ed91e79a9b203121b7f6357c85925177abaad41fff9e689e0")),
}
ENDPOINTS=(1.5,3.)
INTERVAL=.15


def pin(repo,case,root,report):
    run=wa.fetch_run(repo,SOURCE_RUN,1)
    wa.check_run(run,repo,workflow="IPB short dimensional gap startup")
    assert run["run_attempt"]==1 and run["head_sha"]==SOURCE_SHA
    wa.require_current(run,repo)
    artifacts=wa.list_artifacts(repo,SOURCE_RUN)
    receipts=[]
    for kind,dest,(aid,digest) in zip(("raw","report"),(root,report),PINS[case]):
        name=f"ipb-startup-{kind}-{case}-1"
        a=wa.select_artifact(run,repo,artifacts,name)
        assert a["id"]==aid and a["digest"]=="sha256:"+digest
        meta=wa.download_artifact(run,repo,[a],name,dest)
        receipts.append(dict(meta,run_id=SOURCE_RUN,run_attempt=1,source_commit_sha=SOURCE_SHA,
            url=f"https://github.com/{repo}/actions/runs/{SOURCE_RUN}/attempts/1"))
    wa.require_current(run,repo)
    return receipts


def close(a,b):
    if isinstance(a,bool) or isinstance(b,bool):
        assert a is b
    elif isinstance(a,(int,float)) and isinstance(b,(int,float)):
        assert math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-11),(a,b)
    elif isinstance(a,dict) and isinstance(b,dict):
        assert a.keys()==b.keys()
        for k in a:close(a[k],b[k])
    elif isinstance(a,list) and isinstance(b,list):
        assert len(a)==len(b)
        for x,y in zip(a,b):close(x,y)
    else:
        assert a==b,(a,b)


def at(root,job,tstar):
    unit=job["conditions"]["freefall_time_s"]
    found=[(t,p) for t,p in of.time_dirs(root) if abs(t/unit-tstar)<1e-7]
    assert len(found)==1,("Missing or ambiguous time",tstar)
    return found[0]


def native_saved(root,job,h,folder):
    """Reintegrate the stored native gradient without running OpenFOAM."""
    text=of.strip((folder/"grad(T)").read_text())
    with np.load(root/"mesh.npz",allow_pickle=False) as m:
        normals,areas=m["face_normals"],m["face_areas"]
    c=job["conditions"]
    flux={}
    for patch,wall,sign in (("hot",c["Thot_K"],1),("cold",c["Tcold_K"],-1)):
        p=job["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        grad=of.boundary_values(text,patch,p["count"],3)
        flux[patch]=float(sign*prop.conductivity(wall,job)*
                         np.dot(np.sum(grad*normals[a:b],axis=1),areas[a:b])/job["depth_virtual_m"])
    error=max(abs(flux[k]/h[k+"_W_per_m"]-1) for k in flux)
    return dict(status="compared",flux_W_per_m=flux,max_relative_difference=error,passed=error<1e-5)


def validate_source(root,report,case):
    data=gs.read(report/"result.json")
    j=gs.read(root/"job.json")
    assert data["schema"]=="ipb-dimensional-gap-startup-v1"
    assert data["job"]==j and j["case"]==case and j["openfoam_version"]=="2512"
    for k,v in start.parameters(case).items():close(j[k],v)
    assert data["startup_passed"] and all(data["startup_screen"].values())
    assert data["stationary_confirmed"] is False and data["coefficient_accepted"] is False
    assert start.static_hashes(root)==data["static_sha256"]
    assert start.all_saved_hashes(root)==data["saved_sha256"]
    times=of.time_dirs(root)
    assert len(times)==6
    for i,(t,p) in enumerate(times,1):
        assert math.isclose(t/j["conditions"]["freefall_time_s"],i*.05,abs_tol=1e-7)
        h,fields=start.snapshot(root,j,t,p)
        close(h,data["snapshots"][i-1])
    for s in data["history"]:
        t,p=at(root,j,s["end_freefall"])
        h,_=start.snapshot(root,j,t,p)
        close(h,s["snapshot"])
        n=native_saved(root,j,h,p)
        close(n,s["native_wall_gradient"])
        assert n["passed"]
    with np.load(report/"field.npz",allow_pickle=False) as saved:
        assert set(saved.files)==set(fields)
        for key in fields:np.testing.assert_array_equal(saved[key],fields[key])
    return j,data


def control(root,job,end):
    assert end in ENDPOINTS
    p=root/"system/controlDict"
    text=p.read_text()
    unit=job["conditions"]["freefall_time_s"]
    for key,v in (("endTime",end*unit),("writeInterval",INTERVAL*unit)):
        text,n=re.subn(r"(?m)^(\s*"+key+r"\s+)[^;]+;",lambda m:m[1]+of.number(v)+";",text)
        assert n==1,key
    of.put(p,text)
    return restart.preserve_pressure(root,job)


def gas_energy(area,centers,fields,g):
    """Closed-domain total gas energy per longitudinal metre, J/m."""
    T,U,P=(fields[k] for k in ("T_K","U_m_s","p_Pa"))
    rho=P/(prop.R*T)
    internal=float(np.dot(area,rho*(prop.CP-prop.R)*T))
    kinetic=float(np.dot(area,.5*rho*np.sum(U*U,axis=1)))
    potential=float(np.dot(area,rho*g*centers[:,1]))
    return dict(internal_J_per_m=internal,kinetic_J_per_m=kinetic,
                gravitational_J_per_m=potential,total_J_per_m=internal+kinetic+potential)


def energy_history(root,job):
    with np.load(root/"mesh.npz",allow_pickle=False) as m:
        area,centers=m["cell_area"],m["cell_centers"]
    rows=[]
    for t,folder in of.time_dirs(root):
        h,f=start.snapshot(root,job,t,folder)
        rows.append(dict(h,**gas_energy(area,centers,f,job["g_m_s2"])))
    return rows


def energy_balance(rows):
    """Trapezoid diagnostic; not exact solver time integration."""
    assert len(rows)>=3
    t=np.array([r["time_s"] for r in rows])
    q=np.array([r["net_wall_heat_into_gas_W_per_m"] for r in rows])
    a=np.array([abs(r["hot_W_per_m"])+abs(r["cold_W_per_m"]) for r in rows])
    assert np.all(np.diff(t)>0)
    energy=rows[-1]["total_J_per_m"]-rows[0]["total_J_per_m"]
    heat=float(np.trapezoid(q,t))
    throughput=float(np.trapezoid(a,t))
    ids=np.r_[np.arange(0,len(rows)-1,2),len(rows)-1]
    coarse=float(np.trapezoid(q[ids],t[ids]))
    assert throughput>0
    return dict(start_time_s=float(t[0]),end_time_s=float(t[-1]),
        stored_energy_change_J_per_m=energy,net_wall_heat_J_per_m=heat,
        absolute_wall_heat_throughput_J_per_m=throughput,
        residual_J_per_m=energy-heat,relative_to_throughput=abs(energy-heat)/throughput,
        coarse_quadrature_shift_J_per_m=abs(heat-coarse),
        coarse_quadrature_relative_to_throughput=abs(heat-coarse)/throughput,
        diagnostic_only=True)


def face_rows(root,job,folder):
    """Actual boundary segments and signed conservative heat inputs to gas.

    The geometry is the exact polygonal CFD mesh, not a thermal FEM mesh.
    The total of each patch is independently checked against both integrals.
    """
    with np.load(root/"mesh.npz",allow_pickle=False) as m:
        xy,owners,normals,areas,dist=(m[k] for k in
            ("xy","owners","face_normals","face_areas","face_owner_normal_distance"))
    text=of.strip((root/"constant/polyMesh/faces").read_text())
    faces=[list(map(int,v.split())) for v in re.findall(r"(?m)^\s*\d+\(([\d\s]+)\)\s*$",text)]
    assert len(faces)==len(owners)
    c=job["conditions"]
    Ttext=of.strip((folder/"T").read_text())
    T=of.parse_value(Ttext,"internalField",job["cells"],1)[:,0]
    Gtext=of.strip((folder/"grad(T)").read_text())
    depth=job["depth_virtual_m"]
    h,_=start.snapshot(root,job,float(folder.name),folder)
    rows=[]
    for patch,wall,sign in (("hot",c["Thot_K"],1),("cold",c["Tcold_K"],-1)):
        p=job["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        grad=of.boundary_values(Gtext,patch,p["count"],3)
        q=prop.conductivity(wall,job)*np.sum(grad*normals[a:b],axis=1)
        total=0.
        for i in range(a,b):
            ids=faces[i]
            assert len(ids)==4 and all(0<=v<2*len(xy) for v in ids)
            u,v=ids[:2]
            assert 0<=u<len(xy) and 0<=v<len(xy) and ids[2:]==[v+len(xy),u+len(xy)]
            length=float(np.linalg.norm(xy[v]-xy[u]))
            assert math.isclose(length,areas[i]/depth,rel_tol=1e-10,abs_tol=1e-12)
            density=float(q[i-a])
            direct=float(prop.conductivity(wall,job)*(wall-T[owners[i]])/dist[i])
            power=density*length
            total+=power
            rows.append(dict(face=i,patch=patch,owner=int(owners[i]),
                start_xy_m=xy[u].tolist(),end_xy_m=xy[v].tolist(),length_m=length,
                gas_outward_normal_xy=normals[i,:2].tolist(),wall_temperature_K=wall,
                heat_into_gas_W_m2=density,owner_gradient_heat_into_gas_W_m2=direct,
                heat_into_gas_W_per_m=power))
        assert math.isclose(total,sign*h[patch+"_W_per_m"],rel_tol=1e-5,abs_tol=1e-8)
    return rows


def run(repo,case,root,source_report,out):
    receipts=pin(repo,case,root,source_report)
    job,source=validate_source(root,source_report,case)
    static=start.static_hashes(root)
    saved=start.all_saved_hashes(root)
    stages=[]
    for end in ENDPOINTS:
        t,p=of.time_dirs(root)[-1]
        before,fields=start.snapshot(root,job,t,p)
        anchor=control(root,job,end)
        assert anchor["new_reference_Pa"]==float(fields["p_Pa"][anchor["cell"]])
        of.command(root,[prop.SOLVER],f"solve-{end:g}.log")
        assert static==start.static_hashes(root)
        assert all(start.temporal.file_hash(root/p)==v for p,v in saved.items())
        times=of.time_dirs(root)
        expected=[.05*i for i in range(1,7)]+[.3+INTERVAL*i for i in range(1,round((end-.3)/INTERVAL)+1)]
        assert len(times)==len(expected)
        unit=job["conditions"]["freefall_time_s"]
        for (ts,d),target in zip(times,expected):
            assert math.isclose(ts/unit,target,abs_tol=1e-6)
            assert (d/"uniform/time").is_file()
        h,fields=start.snapshot(root,job,*times[-1])
        n=prop.native_physical(root,job,h)
        assert n["passed"]
        close(n,native_saved(root,job,h,times[-1][1]))
        steps=timecheck.read_steps(root,window=(end-before["time_freefall"])*unit)
        assert math.isclose(steps["end_time"]/unit,end,abs_tol=1e-6)
        stages.append(dict(end_freefall=end,pressure_anchor=anchor,snapshot=h,native_wall_gradient=n,actual_steps=steps))
        saved=start.all_saved_hashes(root)
    rows=energy_history(root,job)
    continuation=[r for r in rows if r["time_freefall"]>=.3-1e-7]
    energy=energy_balance(continuation)
    c=job["conditions"]
    checks=dict(mass=max(r["mass_relative_error"] for r in rows)<.001,
        low_Mach=max(r["max_Mach"] for r in rows)<.01,
        bounded_temperature=all(c["Tcold_K"]-.005*c["delta_T_K"]<=r["temperature_min_K"]<=r["temperature_max_K"]<=c["Thot_K"]+.005*c["delta_T_K"] for r in rows))
    walls=face_rows(root,job,of.time_dirs(root)[-1][1])
    data=dict(schema="ipb-dimensional-gap-continuation-v1",job=job,source_artifacts=receipts,
        source_startup_replayed=True,stages=stages,snapshots=rows,energy_balance=energy,
        transient_checks=checks,transient_screen_passed=all(checks.values()),
        stationary_confirmed=False,coefficient_accepted=False,static_sha256=static,saved_sha256=saved,
        limitations=["Single mesh per geometry; early transient only",
        "Energy uses sampled trapezoid wall-flux integral; diagnostic, not solver-exact",
        "Face fluxes on CFD polygon only; no temperature/flux transfer to metal mesh yet",
        "Laminar 2D isothermal gap; no turbulence, axial transport or radiation coupling"])
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",data)
    gs.dump(out/"wall-flux.json",dict(schema="ipb-cfd-wall-flux-diagnostic-v1",case=case,
        time_freefall=3.,units={"coordinates":"m","surface_flux":"W/m^2","integrated_flux":"W/m"},
        sign="positive into gas, negative into metal from gas",stationary_confirmed=False,
        coefficient_accepted=False,source_mesh_sha256=static["mesh.npz"],faces=walls))
    np.savez_compressed(out/"field.npz",**fields)
    print(f"{case}: t*=3, {len(walls)} wall faces; transient screens {checks}; energy residual/throughput {energy['relative_to_throughput']:.8g}",flush=True)


def summarize(root,out):
    results=[]
    for case in PINS:
        r=gs.read(root/case/"result.json")
        w=gs.read(root/case/"wall-flux.json")
        assert r["job"]["case"]==w["case"]==case and r["source_startup_replayed"]
        assert r["coefficient_accepted"] is w["coefficient_accepted"] is False
        assert r["stationary_confirmed"] is w["stationary_confirmed"] is False
        h=r["snapshots"][-1]
        for name,sign in (("hot",1),("cold",-1)):
            total=sum(f["heat_into_gas_W_per_m"] for f in w["faces"] if f["patch"]==name)
            assert math.isclose(total,sign*h[name+"_W_per_m"],rel_tol=1e-5,abs_tol=1e-8)
        results.append(r)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",dict(schema="ipb-dimensional-gap-continuation-summary-v1",cases=results,
        coefficient_accepted=False,stationary_confirmed=False))
    lines=["# Bounded dimensional gap continuation: t*=0.3 to 3","",
        "| Case | Hot W/m | Cold W/m | Max speed m/s | Mass rel. error | Energy residual / throughput % | Quadrature shift % | Transient screens |",
        "|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in results:
        h,e=r["snapshots"][-1],r["energy_balance"]
        lines.append(f"| {r['job']['case']} | {h['hot_W_per_m']:.6g} | {h['cold_W_per_m']:.6g} | {h['max_velocity_m_s']:.6g} | {h['mass_relative_error']:.6g} | {100*e['relative_to_throughput']:.6g} | {100*e['coarse_quadrature_relative_to_throughput']:.6g} | {r['transient_screen_passed']} |")
    lines+=["","Energy and wall fluxes are transient diagnostics, not accepted heat-transfer coefficients. All four source archives were independently replayed before continuation."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--repo")
    p.add_argument("--case",choices=PINS)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--source-report",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.task=="run":
        if None in (a.repo,a.case,a.source_report):p.error("repo, case and source-report required")
        run(a.repo,a.case,a.root,a.source_report,a.out)
    else:summarize(a.root,a.out)
