#!/usr/bin/env python3
"""Pilot: floating shell network coupled to independent 2D thermal sections."""
import argparse
import copy
from pathlib import Path
import tempfile
import subprocess
import sys
import distributed_thermal as dt
import shell_network as sn
import shell_intermediate_study as si
import shell_connection_study as sc
import coupled_thermal_field_study as ct
import geometry_study as gs
import thermal_field_study as tf
import gap_radiation as rad
from publish_distributed_thermal import compare

SCHEMA="ipb-shell-network-thermal-job-v1"
RESULT="ipb-shell-network-thermal-result-v1"
LIMITATIONS=[
    "Independent transverse thermal sections; no axial conduction or air flow.",
    "Contact losses included in electrical balance, excluded from section heat sources; no contact temperatures.",
    "No return conductor, ground, local joint fields, CFD, solar or external mutual radiation.",
    "Conductivity updated by six area-mean metal temperatures per section; effective gap k excludes radiation.",
    "Research pilot; no normative or thermal rating conclusion."]

def validate(request):
    dt.keys(request,("schema","network","section_thermal"),("section_initial_temperatures_C",))
    if request["schema"]!=SCHEMA:raise ValueError("Unknown coupled shell network schema")
    base,L,R=sn.validate(request["network"])
    raw=request["section_thermal"]
    if not isinstance(raw,list) or len(raw)!=len(L):raise ValueError("One thermal setting per section required")
    initials=request.get("section_initial_temperatures_C")
    if initials is not None and (not isinstance(initials,list) or len(initials)!=len(L)):
        raise ValueError("One initial temperature map per section required")
    settings=[];used=[]
    for i,t in enumerate(raw):
        j=copy.deepcopy(base)
        if initials is not None:j["materials"]["phase_temperatures_C"]=initials[i]
        _,s,u=dt.validate(dict(schema=dt.SCHEMA,electromagnetic_job=j,thermal=t))
        settings.append(s);used.append(u)
    if len({s["max_iterations"] for s in settings})!=1:raise ValueError("Use the same max_iterations in all sections")
    return base,L,R,settings,used

def temperature_job(base,used):
    j=copy.deepcopy(base);j["materials"]["phase_temperatures_C"]=copy.deepcopy(used)
    return j

def direct_job(base,t,used,I):
    return sn.prescribed_job(dt.magnetic_job(base,t,used),"prescribed_shells",I)

def preflight(request):
    base,L,R,settings,used=validate(request)
    with tempfile.TemporaryDirectory() as d:
        for i,(t,u) in enumerate(zip(settings,used)):
            j=temperature_job(base,u)
            for name in sn.BASIS+("thermal_direct",):
                folder=Path(d)/str(i)/name;folder.mkdir(parents=True)
                job=direct_job(base,t,u,[0j]*3) if name=="thermal_direct" else sn.basis_job(j,name)
                p=folder/"job.json";gs.dump(p,job)
                subprocess.run([sys.executable,str(gs.HERE/"generate.py"),"--job",str(p),"--outdir",str(folder)],check=True)
    return dict(sections=len(L),solves_per_iteration=5*len(L),maximum_iterations=settings[0]["max_iterations"])

def step(folder,base,L,R,settings,used,previous,n,ray,femm_exe=None,recorded=None):
    """Run or replay all basis and direct fields, then solve thermal balance."""
    bases=[];records=[];sections=[];fields=[]
    for i,u in enumerate(used,1):
        p=folder/f"{i:03d}";j=temperature_job(base,u)
        if femm_exe is not None:
            for name in sn.BASIS:sn.run_one(p/"basis"/name,sn.basis_job(j,name),femm_exe)
        b=sn.read_basis(p,j);records.append(b);bases.append(sn.identify(b,[L[i-1]]))
    currents=si.solve_sections(bases,L,R)
    if recorded is not None:
        # Independently solve the network, then check the exact historical
        # excitation rather than regenerate rounded FEMM job JSON on another OS.
        expected=[sc.uv(s["requested_shell_current_rms_A"]) for s in recorded["sections"]]
        assert len(expected)==len(currents)
        for a,b in zip(currents,expected):
            assert len(b)==3 and sc.vnorm(sc.subtract(a,b))<=max(1e-6,1e-9*sc.vnorm(a)),"Recorded network excitation mismatch"
        currents=expected
    g=base["geometry"]
    for i,(I,t,u,model) in enumerate(zip(currents,settings,used,bases),1):
        p=folder/f"{i:03d}"/"direct";j=direct_job(base,t,u,I)
        if femm_exe is not None:sn.run_one(p,j,femm_exe)
        actual=sn.read_direct(p,j,folder)
        m=model["model"];d=sc.uv(m["source_loop_voltage_V_per_m"])
        Z=[sc.uv(row) for row in m["loop_impedance_ohm_per_m"]]
        expected=[a+b for a,b in zip(d,sc.mm(Z,I[:2]))]
        v=sc.loops(sc.uv(actual["shell_voltage_rms_V_per_m"]))
        error=sc.vnorm(sc.subtract(v,expected))/max(.001,sc.vnorm(d),sc.vnorm(expected))
        assert error<.001,"Direct FEMM loop response mismatch"
        data,field=ct.heat_step(p,j,u,"surface",ray,settings={**tf.SETTINGS,**t},gap_override=dt.gap_values(g,t,u))
        prev=None if previous is None else previous["sections"][i-1]["thermal"]["regions"]
        row=dt.step_record(data,g,t,u,prev,n)
        sections.append(dict(index=i,length_m=L[i-1],model=m,basis=records[i-1],
                             requested_shell_current_rms_A=sc.cv(I),direct=actual,
                             loop_voltage_relative_error=error,thermal=row))
        fields.append(field)
    direct=[s["direct"] for s in sections]
    actual_I=[sc.uv(a["shell_current_rms_A"]) for a in direct]
    V=[sc.uv(a["shell_voltage_rms_V_per_m"]) for a in direct]
    metal=sum(l*a["losses_W_per_m"]["total"] for l,a in zip(L,direct))
    balance=si.closure_sections(bases,L,R,actual_I,V,metal)
    main=sum(l*a["main_terminal_power_W_per_m"] for l,a in zip(L,direct))
    residual=main-balance["total_losses_W"]
    assert abs(residual)<.005*max(1,balance["total_losses_W"])
    mapped=sum(l*s["thermal"]["total_loss_W_per_m"] for l,s in zip(L,sections))
    assert abs(mapped-metal)<.001*max(1,metal)
    # Check contact power change separately; metal region criteria alone do not cover it.
    contact_change=None if previous is None else max(
        abs(a-b)/max(1,a) for x,y in zip(previous["checks"]["station_link_losses_W"],balance["station_link_losses_W"])
        for a,b in zip(x,y))
    done=all(dt.accepted(s["thermal"],t) for s,t in zip(sections,settings)) and contact_change is not None and contact_change<=min(t["loss_relative_tolerance"] for t in settings)
    return dict(iteration=n,sections=sections,checks={**balance,"main_source_power_W":main,
                "complete_power_residual_W":residual,"mapped_metal_loss_W":mapped,
                "contact_loss_relative_change":contact_change},converged=done),fields

def calculate(request,root,femm_exe=None,recorded=None):
    import numpy as np
    base,L,R,settings,used=validate(request)
    if femm_exe is not None:
        preflight(request)
        root.mkdir(parents=True,exist_ok=False);gs.dump(root/"requested-job.json",request)
    ray=rad.trace(base["geometry"]) if base["geometry"].get("conductor_shape")=="four_angles" else None
    history=[];previous=None
    for n in range(1,settings[0]["max_iterations"]+1):
        old=None
        if recorded is not None:
            assert n<=len(recorded) and recorded[n-1]["iteration"]==n
            old=recorded[n-1]
            exact=[s["thermal"]["input_temperatures_C"] for s in old["sections"]]
            assert len(exact)==len(used)
            if n==1:assert exact==used
            else:
                for a,b in zip(exact,used):assert ct.differences(a,b)<1e-5,"Recorded relaxed temperature mismatch"
            used=exact
        row,fields=step(root/"iterations"/f"{n:03d}",base,L,R,settings,used,previous,n,ray,femm_exe,old)
        if old is not None:compare(old,row)
        history.append(row)
        if femm_exe is not None:
            gs.dump(root/"history.json",dict(converged=row["converged"],history=history))
        if row["converged"]:
            if recorded is not None:assert n==len(recorded)
            result=dict(schema=RESULT,requested_job=request,settings=settings,history=history,converged=True,limitations=LIMITATIONS)
            if femm_exe is not None:
                out=root/"final";out.mkdir()
                for i,(xy,tri,grp,T,q) in enumerate(fields,1):
                    p=out/f"{i:03d}";p.mkdir()
                    np.savez_compressed(p/"thermal-field.npz",xy_m=xy,triangles=tri,groups=grp,T_C=T,q_W_m3=q)
                    tf.render(xy,tri,grp,T,row["sections"][i-1]["thermal"]["regions"],p)
                tmp=out/"result.tmp.json";gs.dump(tmp,result);tmp.replace(out/"result.json")
            else:
                for i,(xy,tri,grp,T,q) in enumerate(fields,1):
                    with np.load(root/"final"/f"{i:03d}"/"thermal-field.npz",allow_pickle=False) as saved:
                        assert set(saved.files)=={"xy_m","triangles","groups","T_C","q_W_m3"}
                        for k,v in zip(("xy_m","triangles","groups","T_C","q_W_m3"),(xy,tri,grp,T,q)):
                            assert saved[k].shape==v.shape and np.allclose(saved[k],v,rtol=0,atol=1e-5 if k=="T_C" else 0)
            return result
        previous=row
        used=[dt.relax(u,s["thermal"]["computed_temperatures_C"],t) for u,s,t in zip(used,row["sections"],settings)]
    raise RuntimeError("Coupled network did not converge; no final result")

def verify(root):
    saved=gs.read(root/"final"/"result.json")
    request=gs.read(root/"requested-job.json")
    assert saved["schema"]==RESULT and saved["converged"] is True and saved["requested_job"]==request
    history=gs.read(root/"history.json")
    assert history==dict(converged=True,history=saved["history"])
    replay=calculate(request,root,recorded=saved["history"])
    compare(saved,replay)
    print("Coupled shell network replay verified",flush=True)
    return saved

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("preflight","run","verify"))
    p.add_argument("--job",type=Path);p.add_argument("--root",type=Path);p.add_argument("--femm-exe")
    a=p.parse_args()
    if a.task=="preflight":print(preflight(gs.read(a.job)))
    elif a.task=="run":
        if not a.femm_exe: p.error("--femm-exe required")
        calculate(gs.read(a.job),a.root,a.femm_exe)
    else:verify(a.root)
