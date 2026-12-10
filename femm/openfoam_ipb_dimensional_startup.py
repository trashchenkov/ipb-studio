#!/usr/bin/env python3
"""Short dimensional IPB gap-flow feasibility experiment (not validation).

Use the retained phase-B mean metal temperatures and actual IPB contours.
Two nominal geometries, each with physical gravity and an explicitly reduced
gravity giving Ra=1e6 at the initial mean properties. No fitted heat transfer.
Only t*=0.30 is integrated, with one pressure-preserving restart. No steady
coefficient, mesh convergence, turbulence or 3D claim is made.
"""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
import re

import numpy as np
import geometry_study as gs
import natural_convection_study as prior
import openfoam_gap_study as of
import openfoam_gap_diagnostics as diag
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_time_check as timecheck
import openfoam_kg_stationary_time as temporal

CASES = {
    "circular-bridge": ("circular", "bridge"),
    "circular-physical": ("circular", "physical"),
    "angles-bridge": ("four_angles", "bridge"),
    "angles-physical": ("four_angles", "physical"),
}
BRIDGE_RA = 1e6
ENDPOINTS = (.15, .30)
WRITE_STAR = .05
MAX_CO = .125
MAX_DT_STAR = .01


def parameters(case):
    shape, mode = CASES[case]
    geometry, ri, ro, scale = prior.source(shape)
    archive = gs.read(prior.ARCHIVE)
    source, = [x for x in archive["cases"] if x["case"] == scale["source_case"]]
    t = source["history"][-1]["computed_temperatures_C"]["B"]
    hot, cold = t["conductor_C"]+273.15, t["shell_C"]+273.15
    tm, dt, length = (hot+cold)/2, hot-cold, scale["reference_gap_m"]
    assert dt > 0 and length > 0
    rho, mu, k = map(float, prop.properties(tm, prop.P0))
    nu, alpha = mu/rho, k/(rho*prop.CP)
    actual = prop.G*dt*length**3/(tm*nu*alpha)
    assert actual > BRIDGE_RA
    g = prop.G if mode == "physical" else prop.G*BRIDGE_RA/actual
    uf = math.sqrt(g*dt*length/tm)
    return dict(case=case, shape=shape, mode=mode, geometry=geometry,
        source_run_id=prior.SOURCE_RUN, source_commit_sha=prior.SOURCE_SHA,
        source_archive_sha256=temporal.file_hash(prior.ARCHIVE), source_case=scale["source_case"],
        source_phase="B", source_wall_temperature_kind="mean metal temperatures, imposed isothermal walls",
        initial_pressure_Pa=prop.P0, g_m_s2=g, physical_Ra_at_initial_mean=actual,
        conditions=dict(Thot_K=hot,Tcold_K=cold,Tmean_K=tm,delta_T_K=dt,
            gap_m=length,radii_m=[ri*length,ro*length],rho_mean_kg_m3=rho,
            mu_mean_Pa_s=mu,k_mean_W_mK=k,nu_mean_m2_s=nu,alpha_mean_m2_s=alpha,
            Pr_mean=nu/alpha,Ra_mean=g*dt*length**3/(tm*nu*alpha),
            beta_deltaT=dt/tm,freefall_m_s=uf,freefall_time_s=length/uf))


def make_mesh(params):
    ri, ro = params["conditions"]["radii_m"]
    length = params["conditions"]["gap_m"]
    if params["shape"] == "circular":
        # Same concentric 144-chord family as the dimensional KG control.
        return prop.annulus(ri,ro,24,2)
    xy,tri,hot,cold = prior.make_gap("four_angles","coarse",params["geometry"],ri/length,ro/length)
    # Actual metre coordinates, not virtual scaled length. The central air
    # between the four separated profiles is part of the connected gap.
    return diag.quadrangulate(xy*length,tri,{"hot":hot,"cold":cold})


def control(root, job, end):
    assert end in ENDPOINTS
    unit = job["conditions"]["freefall_time_s"]
    of.put(root/"system/controlDict",of.header("dictionary","controlDict","system")+f"""application {prop.SOLVER};
startFrom latestTime;
startTime 0;
stopAt endTime;
endTime {of.number(end*unit)};
deltaT {of.number(.001*unit)};
adjustTimeStep yes;
maxCo {MAX_CO};
maxDeltaT {of.number(MAX_DT_STAR*unit)};
writeControl adjustableRunTime;
writeInterval {of.number(WRITE_STAR*unit)};
purgeWrite 0;
writeFormat ascii;
writePrecision 12;
writeCompression off;
timeFormat general;
timePrecision 12;
runTimeModifiable false;
""")
    return restart.preserve_pressure(root,job)


def setup(root,case):
    params = parameters(case)
    # Use the already verified dimensional solver dictionaries. Replace the
    # entire cold-start mesh and T, g, time settings BEFORE any solve. Do not
    # alter a historical KG implementation or copy any computed flow fields.
    template = prop.physical_setup(root,"air-95600-variable")
    assert not of.time_dirs(root)
    mesh = of.mesh(root,*make_mesh(params))
    assert set(template["patches"]) == set(mesh["patches"])
    job = dict(schema="ipb-dimensional-gap-startup-job-v1",solver=prop.SOLVER,
        openfoam_version=os.environ.get("IPB_OPENFOAM_VERSION","unknown"),
        transport="sutherland",gas_model="perfectGas",cp_J_kgK=prop.CP,
        molar_mass_kg_kmol=prop.MW,gas_constant_J_kgK=prop.R,
        sutherland_As=prop.AS,sutherland_Ts_K=prop.TS,**params,**mesh)
    c=job["conditions"]
    of.field(root,"T","volScalarField","[0 0 0 1 0 0 0]",of.number(c["Tmean_K"]),job["patches"],
             lambda k:f"type fixedValue; value uniform {of.number(c['Thot_K'] if k=='hot' else c['Tcold_K'])};")
    of.put(root/"constant/g",of.header("uniformDimensionedVectorField","g","constant")+
           f"dimensions [0 1 -2 0 0 0 0];\nvalue (0 {-job['g_m_s2']} 0);\n")
    if params["shape"]=="four_angles":
        # Nonorthogonal quadrangulated mesh: use the same least-squares
        # gradient family as the earlier low-Ra topology study.
        p=root/"system/fvSchemes"
        s=p.read_text()
        assert s.count("gradSchemes { default Gauss linear; }")==1
        of.put(p,s.replace("gradSchemes { default Gauss linear; }","gradSchemes { default leastSquares; }"))
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        area=d["cell_area"]
        assert len(area)==job["cells"] and np.all(area>0)
        job["initial_mass_kg_per_m"]=float(area.sum()*c["rho_mean_kg_m3"])
        job["gas_cross_section_m2"]=float(area.sum())
    # area_normalized is the historical mesh writer's field name; here it
    # contains an actual SI area. Record the physical meaning explicitly.
    assert math.isclose(job["gas_cross_section_m2"],job["area_normalized"],rel_tol=1e-12)
    gs.dump(root/"job.json",job)
    assert control(root,job,ENDPOINTS[0]) is None
    return job


def snapshot(root,job,t,folder):
    c,n=job["conditions"],job["cells"]
    text=of.strip((folder/"T").read_text())
    T=of.parse_value(text,"internalField",n,1)[:,0]
    U=of.parse_value(of.strip((folder/"U").read_text()),"internalField",n,3)
    P=of.parse_value(of.strip((folder/"p").read_text()),"internalField",n,1)[:,0]
    assert all(np.isfinite(v).all() for v in (T,U,P))
    assert np.all(T>0) and np.all(P>0) and np.max(np.abs(U[:,2]))<1e-6
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        area,owners,areas,dist=(d[k] for k in ("cell_area","owners","face_areas","face_owner_normal_distance"))
    flux={}
    for patch,wall,sign in (("hot",c["Thot_K"],1),("cold",c["Tcold_K"],-1)):
        p=job["patches"][patch]
        a,b=p["start"],p["start"]+p["count"]
        boundary=of.boundary_values(text,patch,p["count"],1)[:,0]
        assert np.allclose(boundary,wall,atol=1e-7,rtol=0)
        flux[patch]=float(sign*prop.conductivity(wall,job)*
            np.dot((boundary-T[owners[a:b]])/dist[a:b],areas[a:b])/of.DEPTH)
    rho=P/(prop.R*T)
    mass=float(np.dot(area,rho))
    speed=np.linalg.norm(U,axis=1)
    pmean=float(np.dot(area,P)/area.sum())
    h=dict(time_s=t,time_freefall=t/c["freefall_time_s"],
           hot_W_per_m=flux["hot"],cold_W_per_m=flux["cold"],
           net_wall_heat_into_gas_W_per_m=flux["hot"]-flux["cold"],
           temperature_min_K=float(T.min()),temperature_max_K=float(T.max()),
           mass_kg_per_m=mass,mass_relative_error=abs(mass/job["initial_mass_kg_per_m"]-1),
           mean_pressure_Pa=pmean,max_velocity_m_s=float(speed.max()),
           max_Mach=float(np.max(speed/np.sqrt(prop.CP/(prop.CP-prop.R)*prop.R*T))),
           Ra_based_on_mean_pressure=c["Ra_mean"]*(pmean/prop.P0)**2)
    return h,dict(T_K=T,U_m_s=U,p_Pa=P)


def static_hashes(root):
    files=[root/"job.json",root/"mesh.npz",root/"system/fvSchemes"]
    for name in ("0","constant"):
        files.extend(p for p in (root/name).rglob("*") if p.is_file())
    return {p.relative_to(root).as_posix():temporal.file_hash(p) for p in sorted(files)}


def all_saved_hashes(root):
    return {p.relative_to(root).as_posix():temporal.file_hash(p)
            for _,folder in of.time_dirs(root) for p in folder.rglob("*") if p.is_file()}


def run(root,out,case):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    job=setup(root,case)
    stable=static_hashes(root)
    check=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in check and "Failed" not in check
    history,saved=[],{}
    unit=job["conditions"]["freefall_time_s"]
    for end in ENDPOINTS:
        anchor=control(root,job,end)
        assert (anchor is None)==(end==ENDPOINTS[0])
        if anchor:
            assert anchor["new_reference_Pa"]==float(fields["p_Pa"][anchor["cell"]])
        of.command(root,[prop.SOLVER],f"solve-{end}.log")
        assert all(temporal.file_hash(root/p)==digest for p,digest in saved.items())
        times=of.time_dirs(root)
        assert len(times)==round(end/WRITE_STAR)
        for i,(t,folder) in enumerate(times,1):
            assert math.isclose(t/unit,i*WRITE_STAR,abs_tol=1e-6)
            assert (folder/"uniform/time").is_file()
        h,fields=snapshot(root,job,*times[-1])
        native=prop.native_physical(root,job,h)
        assert stable==static_hashes(root)
        steps=timecheck.read_steps(root,window=end*unit)
        assert math.isclose(steps["end_time"]/unit,end,abs_tol=1e-6)
        steps["median_dt_freefall"]=steps["median_dt"]/unit
        history.append(dict(end_freefall=end,snapshot=h,native_wall_gradient=native,
                            actual_steps=steps,pressure_anchor=anchor))
        saved=all_saved_hashes(root)
    snapshots=[snapshot(root,job,t,folder)[0] for t,folder in of.time_dirs(root)]
    c=job["conditions"]
    # A start-up can legitimately store heat, so wall imbalance and drift
    # are not steady-state acceptance criteria here.
    screen=dict(mass=max(x["mass_relative_error"] for x in snapshots)<.001,
                low_Mach=max(x["max_Mach"] for x in snapshots)<.01,
                bounded_temperature=all(c["Tcold_K"]-.005*c["delta_T_K"]<=x["temperature_min_K"]
                    <=x["temperature_max_K"]<=c["Thot_K"]+.005*c["delta_T_K"] for x in snapshots),
                native_gradient=all(s["native_wall_gradient"]["passed"] for s in history))
    data=dict(schema="ipb-dimensional-gap-startup-v1",job=job,history=history,snapshots=snapshots,
              startup_screen=screen,startup_passed=all(screen.values()),stationary_confirmed=False,
              coefficient_accepted=False,static_sha256=stable,saved_sha256=saved,
              limitations=["Short transient only, no heat-transfer coefficient acceptance",
                "Isothermal mean-temperature walls, no metal, FEMM or radiation feedback",
                "Laminar two-dimensional model, no turbulence or axial transport validation",
                "Bridge gravity is artificial; physical gravity assumes sealed atmospheric initial air",
                "The four-angle Ra uses the nominal circular radial clearance as a reference length"])
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",data)
    np.savez_compressed(out/"field.npz",**fields)
    lines=[f"# Dimensional IPB startup: {case}","",
           f"Ra (initial mean) = {c['Ra_mean']:.9g}; physical-gravity Ra = {job['physical_Ra_at_initial_mean']:.9g}.",
           f"g = {job['g_m_s2']:.9g} m/s²; cells = {job['cells']}; gap scale = {c['gap_m']:.9g} m.",
           f"Hot/cold walls = {c['Thot_K']:.6g}/{c['Tcold_K']:.6g} K; end t*=0.30.",
           "",f"Startup screens: {screen}; passed = {data['startup_passed']}.",
           "Stationarity and acceptable operating coefficient: NOT established.",
           "","| t* | Hot W/m | Cold W/m | Net into gas W/m | Mass relative error | Max velocity m/s |",
           "|---:|---:|---:|---:|---:|---:|"]
    for h in snapshots:
        lines.append(f"| {h['time_freefall']:.6g} | {h['hot_W_per_m']:.6g} | {h['cold_W_per_m']:.6g} | {h['net_wall_heat_into_gas_W_per_m']:.6g} | {h['mass_relative_error']:.6g} | {h['max_velocity_m_s']:.6g} |")
    lines += ["",*("- "+x for x in data["limitations"])]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


def summarize(root,out):
    rows=[]
    for case in CASES:
        r=gs.read(root/case/"result.json")
        assert r["schema"]=="ipb-dimensional-gap-startup-v1"
        assert r["job"]["case"]==case
        assert r["stationary_confirmed"] is False and r["coefficient_accepted"] is False
        assert r["startup_passed"]==all(r["startup_screen"].values())
        rows.append(r)
    data=dict(schema="ipb-dimensional-gap-startup-summary-v1",cases=rows,
              all_startups_passed=all(r["startup_passed"] for r in rows),coefficient_accepted=False)
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"result.json",data)
    lines=["# Short dimensional gap startup controls","",
           "| Case | Initial Ra | g m/s² | Cells | Last mass error | Max velocity m/s | Startup screen |",
           "|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        j,h=r["job"],r["snapshots"][-1]
        lines.append(f"| {j['case']} | {j['conditions']['Ra_mean']:.8g} | {j['g_m_s2']:.8g} | {j['cells']} | {h['mass_relative_error']:.6g} | {h['max_velocity_m_s']:.6g} | {r['startup_passed']} |")
    lines+=["","Only a short t*=0.30 diagnostic; no stationary, spatial, temporal or experimental validation of IPB convection."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("prepare","run","summarize"))
    p.add_argument("--case",choices=CASES)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":
        if a.case is None:p.error("--case required")
        print(setup(a.root,a.case))
    elif a.task=="run":
        if a.case is None or a.out is None:p.error("--case and --out required")
        run(a.root,a.out,a.case)
    else:
        if a.out is None:p.error("--out required")
        summarize(a.root,a.out)
