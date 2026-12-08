#!/usr/bin/env python3
"""Pilot: ABC plus a continuous metallic G branch, seven mean temperatures per section.

All Joule sources are taken from direct FEMM quadrature; ABC and G are
disjoint transverse thermal domains with independent ambient exchange.
No axial heat transport, earth conduction, contact heat or CFD.
"""
import argparse
import copy
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import distributed_thermal as dt
import return_network as rn
import shell_network as sn
import segmented_return_study as sr
import shell_connection_study as sc
import metallic_return_study as mr
import coupled_thermal_field_study as ct
import thermal_field_study as tf
import gap_radiation as rad
import geometry_study as gs
from publish_distributed_thermal import compare

SCHEMA="ipb-return-network-thermal-job-v1"
RESULT="ipb-return-network-thermal-result-v1"
LIMITATIONS=[
    "Independent transverse sections with one mean electrical temperature for each of seven metal regions.",
    "G is a separate solid circular metallic conductor with its own k, convection and radiation to ambient.",
    "No axial conduction, contact heating, conductive earth, local joint fields, solar, external mutual radiation or CFD.",
    "Numerical verification, not thermal rating or mechanical qualification."]

def validate(request):
    dt.keys(request,("schema","network","section_thermal","return_thermal"),
            ("section_initial_temperatures_C","return_initial_temperatures_C"))
    if request["schema"]!=SCHEMA:raise ValueError("Unknown return electrothermal schema")
    base,ret,L,R,G=rn.validate(request["network"])
    n=len(L);ts=request["section_thermal"];gspec=request["return_thermal"]
    for items in (ts,gspec):
        if not isinstance(items,list) or len(items)!=n:raise ValueError("One ABC and G thermal setting per section required")
    abc=request.get("section_initial_temperatures_C")
    gi=request.get("return_initial_temperatures_C",[ret["temperature_C"]]*n)
    if abc is not None and (not isinstance(abc,list) or len(abc)!=n):raise ValueError("One ABC initial map per section required")
    if not isinstance(gi,list) or len(gi)!=n:raise ValueError("One G initial temperature per section required")
    settings=[];return_settings=[];used=[]
    for i,t in enumerate(ts):
        j=copy.deepcopy(base)
        if abc is not None:j["materials"]["phase_temperatures_C"]=abc[i]
        _,s,u=dt.validate(dict(schema=dt.SCHEMA,electromagnetic_job=j,thermal=t))
        g=gspec[i];dt.keys(g,("k_W_mK","h_out_W_m2K","emissivity"),("ambient_C",))
        g={"ambient_C":s["ambient_C"],**g}
        dt.val(g,"ambient_C",-100,150)
        for k,limit in (("k_W_mK",1000),("h_out_W_m2K",1000),("emissivity",1)):
            dt.val(g,k,0,limit,inclusive=False)
        initial=dt.number(gi[i],"Initial G temperature")
        if not -273.15<initial<dt.LIMIT or 1+ret["alpha_per_K"]*(initial-20)<=0:raise ValueError("Invalid G initial temperature")
        settings.append(s);return_settings.append(g);used.append(dict(abc=u,return_C=initial))
    if len({s["max_iterations"] for s in settings})!=1:raise ValueError("Use same max_iterations in all sections")
    return base,ret,L,R,G,settings,return_settings,used

def temperature_jobs(base,ret,u):
    b=copy.deepcopy(base);b["materials"]["phase_temperatures_C"]=copy.deepcopy(u["abc"])
    g=copy.deepcopy(ret);g["temperature_C"]=u["return_C"]
    return b,g

def direct_job(base,ret,t,u,I):
    b,g=temperature_jobs(base,ret,u)
    return rn.job_for(dt.magnetic_job(b,t,u["abc"]),g,"prescribed_return",I[:3])

def preflight(request):
    base,ret,L,R,G,settings,return_settings,used=validate(request)
    with tempfile.TemporaryDirectory() as d:
        for i,(t,u) in enumerate(zip(settings,used)):
            b,g=temperature_jobs(base,ret,u)
            for name in rn.BASIS+("thermal_direct",):
                folder=Path(d)/str(i)/name;folder.mkdir(parents=True)
                job=direct_job(base,ret,t,u,[0j]*4) if name=="thermal_direct" else rn.basis_job(b,g,name)
                p=folder/"job.json";gs.dump(p,job)
                subprocess.run([sys.executable,str(gs.HERE/"generate.py"),"--job",str(p),"--outdir",str(folder)],check=True)
    return dict(sections=len(L),solves_per_iteration=7*len(L),maximum_iterations=settings[0]["max_iterations"])

def return_heat(folder,job,t):
    import numpy as np
    xy,tri,grp,area,q,jq=tf.load_mesh(folder,job,domain="return")
    edges,eg=tf.exterior_edges(tri,grp);assert set(eg)=={20}
    r=job["return_path"]["radius_mm"]*.001
    boundary=float(np.linalg.norm(xy[edges[:,1]]-xy[edges[:,0]],axis=1).sum())
    assert abs(boundary/(2*math.pi*r)-1)<.002
    assert abs(float(area.sum())/(math.pi*r*r)-1)<.003
    raw=gs.read(folder/"ipb_result.json");ref=next(v for v in raw["result"]["regions"] if v["region"]=="return" and v["phase"]=="G")
    power=float(np.dot(area,q.mean(axis=1)));jp=float(np.dot(area,jq.mean(axis=1)))
    assert abs(float(area.sum())*1e6/ref["area_mm2"]-1)<1e-4
    assert abs(power-ref["P_W_per_m"])<=max(1e-6,.001*ref["P_W_per_m"]),"Return loss mapping mismatch"
    assert abs(power-jp)<=max(1e-6,.001*power),"Return J²/sigma mismatch"
    sol=tf.thermal_solve(xy,tri,np.full(len(tri),t["k_W_mK"]),q,edges,t["ambient_C"],t["h_out_W_m2K"],t["emissivity"])
    T=sol["T_C"];cv=float(sol["conv_W_per_m"].sum());rd=float(sol["rad_W_per_m"].sum())
    err=abs(cv+rd-power)/max(1,power);assert err<1e-6
    row=tf.group_stats(T,tri,area,grp==20)
    if not t["ambient_C"]-1e-6<=row["min_C"]<=row["mean_C"]<=row["max_C"]<=dt.LIMIT:raise ValueError("Return temperature outside pilot domain")
    row.update(phase="G",region="return",group=20,FEMM_loss_W_per_m=ref["P_W_per_m"],
               mapped_loss_W_per_m=power,J_formula_loss_W_per_m=jp,
               outer_convection_W_per_m=cv,outer_radiation_W_per_m=rd,relative_residual=err,
               thermal_newton_iterations=sol["iterations"],nodal_residual_W_per_m=sol["residual_W_per_m"])
    return row,(xy,tri,grp,T,q)

def step(folder,base,ret,L,R,G,settings,return_settings,used,previous,n,ray,femm_exe=None,recorded=None):
    models=[];records=[];sections=[];fields=[]
    for i,u in enumerate(used,1):
        p=folder/f"{i:03d}";b,g=temperature_jobs(base,ret,u)
        if femm_exe is not None:
            for name in rn.BASIS:sn.run_one(p/"basis"/name,rn.basis_job(b,g,name),femm_exe)
        a=rn.basis_records(p,b,g);records.append(a);models.append(rn.identify(a,[L[i-1]]))
    currents=sr.solve_sections(models,L,R,G)
    if recorded is not None:
        exact=[sc.uv(s["requested_currents_rms_A"]) for s in recorded["sections"]]
        assert len(exact)==len(currents)
        for a,b in zip(currents,exact):
            assert len(b)==4 and sc.vnorm(sc.subtract(a,b))<=max(1e-6,1e-9*sc.vnorm(a))
        currents=exact
    for i,(I,t,gt,u,m) in enumerate(zip(currents,settings,return_settings,used,models),1):
        p=folder/f"{i:03d}"/"direct";j=direct_job(base,ret,t,u,I)
        if femm_exe is not None:sn.run_one(p,j,femm_exe)
        a=rn.read_direct(p,j,folder)
        # Exact excitation including temperatures and mesh export belongs to this iteration.
        assert a["job"]==j
        actual=sc.uv(a["currents_rms_A"])
        assert sc.vnorm(sc.subtract(actual,I))<max(.2,1e-5*sc.vnorm(I))
        d=sc.uv(m["source_loop_voltage_V_per_m"]);Z=[sc.uv(row) for row in m["loop_impedance_ohm_per_m"]]
        expected=[x+y for x,y in zip(d,sc.mm(Z,I[:3]))]
        observed=mr.diff(sc.uv(a["loop_conductor_voltage_rms_V_per_m"]))
        err=sc.vnorm(sc.subtract(observed,expected))/max(.001,sc.vnorm(d),sc.vnorm(expected));assert err<.001
        data,af=ct.heat_step(p,j,u["abc"],"surface",ray,settings={**tf.SETTINGS,**t},
                             gap_override=dt.gap_values(base["geometry"],t,u["abc"]),mesh_domain="abc_return")
        before=None if previous is None else previous["sections"][i-1]
        row=dt.step_record(data,base["geometry"],t,u["abc"],None if before is None else before["thermal"]["regions"],n)
        g,gf=return_heat(p,j,gt)
        g.update(input_temperature_C=u["return_C"],temperature_residual_K=abs(g["mean_C"]-u["return_C"]),
                 loss_relative_change=None if before is None else abs(g["mapped_loss_W_per_m"]-before["return_thermal"]["mapped_loss_W_per_m"])/max(1,before["return_thermal"]["mapped_loss_W_per_m"]))
        sections.append(dict(index=i,length_m=L[i-1],model=m,basis=records[i-1],requested_currents_rms_A=sc.cv(I),
                             direct=a,loop_voltage_relative_error=err,thermal=row,return_thermal=g))
        fields.append((af,gf))
    actual=[sc.uv(s["direct"]["currents_rms_A"]) for s in sections]
    V=[sc.uv(s["direct"]["loop_conductor_voltage_rms_V_per_m"]) for s in sections]
    metal=sum(l*s["direct"]["losses_W_per_m"]["total"] for l,s in zip(L,sections))
    checks=sr.closure_sections(models,L,R,G,actual,V,metal)
    main=sum(l*s["direct"]["main_terminal_power_W_per_m"] for l,s in zip(L,sections))
    residual=main-checks["total_losses_W"];assert abs(residual)<.005*max(1,checks["total_losses_W"])
    mapped=sum(l*(s["thermal"]["total_loss_W_per_m"]+s["return_thermal"]["mapped_loss_W_per_m"]) for l,s in zip(L,sections))
    assert abs(mapped-metal)<.001*max(1,metal)
    change=None if previous is None else max(abs(a-b)/max(1,a) for x,y in zip(previous["checks"]["station_losses_W"],checks["station_losses_W"]) for a,b in zip(x,y))
    done=change is not None and change<=min(t["loss_relative_tolerance"] for t in settings)
    for s,t in zip(sections,settings):
        g=s["return_thermal"]
        done=done and dt.accepted(s["thermal"],t) and g["temperature_residual_K"]<=t["temperature_tolerance_K"] and g["loss_relative_change"] is not None and g["loss_relative_change"]<=t["loss_relative_tolerance"]
    return dict(iteration=n,sections=sections,checks={**checks,"main_source_power_W":main,"complete_power_residual_W":residual,"mapped_metal_loss_W":mapped,"contact_loss_relative_change":change},converged=bool(done)),fields

def calculate(request,root,femm_exe=None,recorded=None):
    import numpy as np
    base,ret,L,R,G,settings,return_settings,used=validate(request)
    if femm_exe is not None:
        preflight(request);root.mkdir(parents=True,exist_ok=False);gs.dump(root/"requested-job.json",request)
    ray=rad.trace(base["geometry"]) if base["geometry"].get("conductor_shape")=="four_angles" else None
    history=[];previous=None
    for n in range(1,settings[0]["max_iterations"]+1):
        old=None
        if recorded is not None:
            assert n<=len(recorded) and recorded[n-1]["iteration"]==n;old=recorded[n-1]
            exact=[dict(abc=s["thermal"]["input_temperatures_C"],return_C=s["return_thermal"]["input_temperature_C"]) for s in old["sections"]]
            assert len(exact)==len(used)
            if n==1:assert exact==used
            else:
                for a,b in zip(exact,used):assert max(ct.differences(a["abc"],b["abc"]),abs(a["return_C"]-b["return_C"]))<1e-5
            used=exact
        row,fields=step(root/"iterations"/f"{n:03d}",base,ret,L,R,G,settings,return_settings,used,previous,n,ray,femm_exe,old)
        if old is not None:compare(old,row)
        history.append(row)
        if femm_exe is not None:gs.dump(root/"history.json",dict(converged=row["converged"],history=history))
        if row["converged"]:
            if recorded is not None:assert n==len(recorded)
            result=dict(schema=RESULT,requested_job=request,settings=settings,return_settings=return_settings,history=history,converged=True,limitations=LIMITATIONS)
            out=root/"final"
            for i,pair in enumerate(fields,1):
                for name,field in zip(("abc","return"),pair):
                    p=out/f"{i:03d}"/name
                    keys=("xy_m","triangles","groups","T_C","q_W_m3")
                    if femm_exe is not None:
                        p.mkdir(parents=True);np.savez_compressed(p/"thermal-field.npz",**dict(zip(keys,field)))
                    else:
                        with np.load(p/"thermal-field.npz",allow_pickle=False) as a:
                            assert set(a.files)==set(keys)
                            for k,v in zip(keys,field):assert a[k].shape==v.shape and np.allclose(a[k],v,rtol=0,atol=1e-5 if k=="T_C" else 0)
            if femm_exe is not None:
                tmp=out/"result.tmp.json";gs.dump(tmp,result);tmp.replace(out/"result.json")
            return result
        previous=row
        used=[dict(abc=dt.relax(u["abc"],s["thermal"]["computed_temperatures_C"],t),
                   return_C=u["return_C"]+t["relaxation"]*(s["return_thermal"]["mean_C"]-u["return_C"])) for u,s,t in zip(used,row["sections"],settings)]
    raise RuntimeError("Coupled return network did not converge; no final result")

def verify(root):
    r=gs.read(root/"final/result.json");req=gs.read(root/"requested-job.json")
    assert r["schema"]==RESULT and r["converged"] is True and r["requested_job"]==req
    assert gs.read(root/"history.json")==dict(converged=True,history=r["history"])
    compare(r,calculate(req,root,recorded=r["history"]))
    print("Return electrothermal network and both thermal fields per section replay verified",flush=True)
    return r

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("task",choices=("preflight","run","verify"))
    p.add_argument("--job",type=Path);p.add_argument("--root",type=Path);p.add_argument("--femm-exe");a=p.parse_args()
    if a.task=="preflight":print(preflight(gs.read(a.job)))
    elif a.task=="run":
        if not a.femm_exe:p.error("--femm-exe required")
        calculate(gs.read(a.job),a.root,a.femm_exe)
    else:verify(a.root)
