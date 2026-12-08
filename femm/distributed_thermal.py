#!/usr/bin/env python3
"""User-defined nominal distributed thermal calculation, with real FEMM feedback.
Existing published study contracts remain separate. No CFD, solar or external
inter-phase heat exchange in this solver. Effective gap k excludes radiation.
"""
import argparse
import copy
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import coupled_thermal_field_study as ct
import geometry_study as gs
import thermal_field_study as tf
import gap_radiation as rad
from geometry import number, phase_centers, four_angles, required_outer_radius
from material_properties import OPTIONAL_KEYS, material_law, validate_materials

SCHEMA="ipb-distributed-thermal-job-v1"
DEFAULTS={
    "ambient_C":25.,"conductor_k_W_mK":200.,"shell_k_W_mK":200.,
    "cavity_k_W_mK":.026,"gap_model":"effective_k","gap_k_W_mK":.5,
    "pressure_atm":1.,"h_out_W_m2K":10.,"eps_conductor":.3,
    "eps_shell_inner":.3,"eps_shell_outer":.65,"heat_air_mesh_mm":35.,
    "temperature_tolerance_K":.05,"loss_relative_tolerance":.001,
    "gap_relative_tolerance":.002,"relaxation":.85,"max_iterations":12
}
LIMIT=200.
PHASES="ABC"

def keys(obj,required,optional=()):
    if not isinstance(obj,dict) or not set(required)<=set(obj)<=set(required)|set(optional):
        raise ValueError("Missing or unsupported keys: expected "+str(required)+"; optional "+str(optional))
    return obj

def val(obj,key,lo,hi,*,inclusive=True):
    v=number(obj[key],key)
    if not (lo<=v<=hi if inclusive else lo<v<=hi):
        raise ValueError(f"{key} outside supported range")
    return v

def validate_nominal_job(job):
    """Shared checked nominal cross-section for thermal and network jobs."""
    j=copy.deepcopy(job)
    keys(j,("schema","geometry","electrical","materials","solver"))
    if j["schema"]!="ipb-femm-job-v1":raise ValueError("Expected ordinary nominal FEMM job")
    g,e,m,s=(j[k] for k in ("geometry","electrical","materials","solver"))
    keys(g,("shell_outer_diameter_mm","shell_wall_mm","phase_pitch_mm","display_length_m"),
        ("conductor_shape","phase_centers_mm","conductor_outer_diameter_mm","conductor_wall_mm",
         "conductor_width_mm","conductor_height_mm","conductor_profile_thickness_mm","conductor_gap_x_mm","conductor_gap_y_mm"))
    shape=g.get("conductor_shape","circular")
    if shape not in ("circular","four_angles"):raise ValueError("Unknown conductor shape")
    for k in g:
        if k not in ("conductor_shape","phase_centers_mm"):val(g,k,0,100000,inclusive=False)
    r=g["shell_outer_diameter_mm"]/2
    ri=r-g["shell_wall_mm"]
    if ri<=0:raise ValueError("Invalid shell wall")
    c=phase_centers(g,r)
    if shape=="circular":
        rc=number(g["conductor_outer_diameter_mm"],"conductor diameter")/2
        if not 0<rc-number(g["conductor_wall_mm"],"conductor wall")<rc<ri:
            raise ValueError("Invalid circular conductor")
    else:
        four_angles(g,ri)
    keys(e,("mode","frequency_hz","phase_current_rms_A"))
    if e["mode"] not in ("bonded","isolated"):raise ValueError("Only bonded/isolated nominal shell circuits supported")
    val(e,"frequency_hz",0,1000,inclusive=False);val(e,"phase_current_rms_A",0,200000,inclusive=False)
    keys(m,("rho20_ohm_m","alpha_per_K","conductor_C","shell_C"),("phase_temperatures_C",)+OPTIONAL_KEYS)
    validate_materials(m)
    for kind in ("main","shell"):
        rho,alpha=material_law(m,kind)
        if not (0<rho<.001 and 0<=alpha<=.1):raise ValueError("Material law outside distributed thermal domain")
    keys(s,("mesh_mm","outer_radius_mm","software"),("external_air_mesh_mm",))
    val(s,"mesh_mm",0,10,inclusive=False);val(s,"outer_radius_mm",0,1000000,inclusive=False)
    if s["software"]!="FEMM 4.2":raise ValueError("Only FEMM 4.2 supported")
    if "external_air_mesh_mm" in s:val(s,"external_air_mesh_mm",10,1000)
    if s["outer_radius_mm"]<=required_outer_radius(c,r,g["phase_pitch_mm"]):
        raise ValueError("Outer boundary too close to geometry or field grid")
    for k in ("conductor_C","shell_C"):
        val(m,k,-273.15,LIMIT,inclusive=False)
    initial=copy.deepcopy(m.get("phase_temperatures_C",{p:{k:m[k] for k in ("conductor_C","shell_C")} for p in PHASES}))
    keys(initial,tuple(PHASES))
    for p in PHASES:
        keys(initial[p],("conductor_C","shell_C"))
        for k in initial[p]:
            val(initial[p],k,-273.15,LIMIT,inclusive=False)
    return j,initial

def validate(request):
    keys(request,("schema","electromagnetic_job","thermal"))
    if request["schema"]!=SCHEMA:raise ValueError("Unknown distributed thermal job schema")
    j,initial=validate_nominal_job(request["electromagnetic_job"])
    g=j["geometry"];shape=g.get("conductor_shape","circular")
    keys(request["thermal"],(),tuple(DEFAULTS))
    t={**DEFAULTS,**request["thermal"]}
    val(t,"ambient_C",-100,150)
    for k in ("conductor_k_W_mK","shell_k_W_mK","cavity_k_W_mK","gap_k_W_mK"):
        val(t,k,0,1000,inclusive=False)
    if t["gap_k_W_mK"]<t["cavity_k_W_mK"]:raise ValueError("Effective gap k must not be below still-air k")
    val(t,"h_out_W_m2K",0,1000,inclusive=False)
    for k in ("eps_conductor","eps_shell_inner","eps_shell_outer"):val(t,k,0,1,inclusive=False)
    val(t,"pressure_atm",0,10,inclusive=False)
    val(t,"heat_air_mesh_mm",5,100)
    for k,hi in (("temperature_tolerance_K",1.),("loss_relative_tolerance",.01),("gap_relative_tolerance",.01),("relaxation",1.)):
        val(t,k,0,hi,inclusive=False)
    if type(t["max_iterations"]) is not int or not 2<=t["max_iterations"]<=20:raise ValueError("max_iterations must be integer 2..20")
    if t["gap_model"] not in ("effective_k","agrawal_circular"):raise ValueError("Unknown gap model")
    if t["gap_model"]=="agrawal_circular" and shape!="circular":
        raise ValueError("Agrawal circular correlation cannot be applied to four angles; specify effective k")
    return j,t,initial

def gap_values(g,t,used):
    if t["gap_model"]=="effective_k":return {p:t["gap_k_W_mK"] for p in PHASES}
    rc=g["conductor_outer_diameter_mm"]/2000
    rs=g["shell_outer_diameter_mm"]/2000-g["shell_wall_mm"]/1000
    return {p:max(t["cavity_k_W_mK"],ct.h_agrawal(used[p]["conductor_C"]-used[p]["shell_C"],2*rc,t["pressure_atm"])*rc*math.log(rs/rc)) for p in PHASES}

def magnetic_job(base,t,used):
    j=copy.deepcopy(base)
    j["materials"]["phase_temperatures_C"]=copy.deepcopy(used)
    j["solver"].update(heat_field_export=True,heat_air_mesh_mm=t["heat_air_mesh_mm"])
    j["require_circuit_diagnostics"]=True
    return j

def relax(old,new,t):
    return {p:{k:old[p][k]+t["relaxation"]*(new[p][k]-old[p][k]) for k in old[p]} for p in PHASES}

def accepted(r,t):
    return (r["temperature_residual_K"]<=t["temperature_tolerance_K"] and
            r["loss_relative_change"] is not None and r["loss_relative_change"]<=t["loss_relative_tolerance"] and
            r["gap_k_relative_residual"]<=t["gap_relative_tolerance"])

def step_record(data,g,t,used,previous,n):
    new=ct.temperatures(data["regions"])
    for r in data["regions"]:
        if not all(math.isfinite(r[k]) for k in ("min_C","mean_C","max_C")) or not t["ambient_C"]-1e-6<=r["min_C"]<=r["mean_C"]<=r["max_C"]<=LIMIT:
            raise ValueError("Local metal temperature outside pilot domain")
    next_k=gap_values(g,t,new)
    k_res=max(abs(next_k[p]/data["gap_k_W_mK_by_phase"][p]-1) for p in PHASES)
    return dict(iteration=n,input_temperatures_C=copy.deepcopy(used),computed_temperatures_C=new,
        temperature_residual_K=ct.differences(used,new),loss_relative_change=ct.loss_change(previous,data["regions"]),
        gap_k_relative_residual=k_res,total_loss_W_per_m=sum(r["mapped_loss_W_per_m"] for r in data["regions"]),**data)

def verify(result):
    assert result["schema"]=="ipb-distributed-thermal-result-v1" and result["converged"] is True
    base,t,used=validate(result["requested_job"])
    assert result["settings"]==t
    previous=None;hist=result["history"]
    assert 2<=len(hist)<=t["max_iterations"]
    for n,a in enumerate(hist,1):
        assert a["iteration"]==n and ct.differences(a["input_temperatures_C"],used)<1e-9
        assert len(a["regions"])==6
        assert {(r["phase"],r["region"]) for r in a["regions"]}=={(p,k) for p in PHASES for k in ("main","shell")}
        assert {r["phase"] for r in a["phase_heat_balance"]}==set(PHASES) and len(a["phase_heat_balance"])==3
        for r in a["regions"]:
            assert 0<=r["loss_mapping_relative_error"]<.001 and 0<=r["J_formula_relative_error"]<.001
        for r in a["phase_heat_balance"]:
            assert 0<=r["relative_residual"]<1e-6
            assert abs(r["source_W_per_m"]-r["outer_convection_W_per_m"]-r["outer_radiation_W_per_m"])/max(1,r["source_W_per_m"])<1e-6
        ks=gap_values(base["geometry"],t,used)
        assert all(abs(a["gap_k_W_mK_by_phase"][p]/ks[p]-1)<1e-10 for p in PHASES)
        d=a["radiation"];ng=d["groups_per_phase"]
        assert ng==(5 if base["geometry"].get("conductor_shape")=="four_angles" else 2)
        assert len(d["net_outgoing_W_per_m"])==3*ng and d["raw_reciprocity_error"]<.005 and d["max_view_factor_correction"]<.01
        for i in range(3):
            v=d["net_outgoing_W_per_m"][i*ng:(i+1)*ng]
            assert abs(sum(v))<1e-7*max(1,sum(map(abs,v)))
        data={k:a[k] for k in ("regions","phase_heat_balance","gap_k_W_mK_by_phase","mesh","thermal_newton_iterations","nodal_residual_W_per_m","radiation")}
        replay=step_record(data,base["geometry"],t,used,previous,n)
        for k in ("temperature_residual_K","loss_relative_change","gap_k_relative_residual","total_loss_W_per_m"):
            assert replay[k]==a[k] or (replay[k] is not None and a[k] is not None and math.isclose(replay[k],a[k],rel_tol=1e-10,abs_tol=1e-10))
        assert ct.differences(replay["computed_temperatures_C"],a["computed_temperatures_C"])<1e-9
        if n==len(hist):
            assert accepted(a,t)
            assert result["final_job"]==magnetic_job(base,t,used)
        else:
            assert not accepted(a,t)
            used=relax(used,a["computed_temperatures_C"],t)
        previous=a["regions"]
    return result

def preflight(request):
    base,t,used=validate(request)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d);gs.dump(p/"job.json",magnetic_job(base,t,used))
        subprocess.run([sys.executable,str(gs.HERE/"generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True)
    return base,t,used

def run(request,root,femm_exe):
    import numpy as np
    base,t,used=preflight(request)
    if root.exists():raise ValueError("Use a fresh output directory")
    root.mkdir(parents=True);gs.dump(root/"requested-job.json",request)
    g=base["geometry"]
    ray=rad.trace(g) if g.get("conductor_shape")=="four_angles" else None
    settings={**tf.SETTINGS,**t}
    history=[];previous=None
    for n in range(1,t["max_iterations"]+1):
        job=magnetic_job(base,t,used)
        folder=root/"iterations"/f"{n:03d}";folder.mkdir(parents=True)
        gs.dump(folder/"job.json",job)
        subprocess.run(["node",str(gs.HERE/"run.js"),"--job",str(folder/"job.json"),"--outdir",str(folder),
                        "--femm-exe",str(femm_exe),"--solver-timeout-minutes","30"],check=True)
        ks=gap_values(g,t,used)
        data,fields=ct.heat_step(folder,job,used,"surface",ray,settings=settings,gap_override=ks)
        row=step_record(data,g,t,used,previous,n);history.append(row)
        done=accepted(row,t)
        gs.dump(root/"history.json",dict(schema="ipb-distributed-thermal-history-v1",converged=done,history=history))
        print(f"Iteration {n}: P={row['total_loss_W_per_m']:.8g} W/m, dT={row['temperature_residual_K']:.7g}, dP={row['loss_relative_change']}, dk={row['gap_k_relative_residual']:.7g}",flush=True)
        if done:
            result=dict(schema="ipb-distributed-thermal-result-v1",requested_job=request,settings=t,final_job=job,
                converged=True,history=history,limitations=["Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.",
                "Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.",
                "Six metal area means update electrical conductivity; one thermal conductivity per metal type."])
            verify(result)
            out=root/"final";out.mkdir()
            xy,tri,grp,T,q=fields
            np.savez_compressed(out/"thermal-field.npz",xy_m=xy,triangles=tri,groups=grp,T_C=T,q_W_m3=q)
            tf.render(xy,tri,grp,T,row["regions"],out)
            lines=["# User-defined coupled distributed thermal field",
                f"Converged after {n} FEMM solves. Current {base['electrical']['phase_current_rms_A']} A RMS; frequency {base['electrical']['frequency_hz']} Hz; gap {t['gap_model']}.",
                "", "| Phase | Region | Mean C | Max C | Local span K | Loss W/m |","|---|---|---:|---:|---:|---:|"]
            for r in row["regions"]:
                lines.append("| {phase} | {region} | {mean_C:.6f} | {max_C:.6f} | {span_K:.6f} | {mapped_loss_W_per_m:.7g} |".format(**r))
            lines+=["",f"Final temperature residual {row['temperature_residual_K']:.7g} K; relative loss change {row['loss_relative_change']:.7g}.","",*result["limitations"]]
            report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8")
            gs.dump(out/"result.json",result);print(report,flush=True)
            return
        previous=row["regions"];used=relax(used,row["computed_temperatures_C"],t)
    raise RuntimeError("Distributed thermal iterations did not converge; history retained, no final result")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("preflight","run","verify"))
    p.add_argument("--job",type=Path);p.add_argument("--root",type=Path);p.add_argument("--femm-exe");p.add_argument("--result",type=Path)
    a=p.parse_args()
    if a.task=="verify":verify(gs.read(a.result));print("Distributed result history verified")
    elif a.task=="preflight":preflight(gs.read(a.job))
    else:run(gs.read(a.job),a.root,a.femm_exe)
