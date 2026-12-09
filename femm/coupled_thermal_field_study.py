#!/usr/bin/env python3
"""Close the temperature-resistivity loop with distributed thermal fields.
Two controlled heat-transfer models: legacy fixed effective gap; or
geometry-aware surface-group radiation plus temperature-dependent effective
natural convection. Six metal area means are the electrical material inputs.
"""
from __future__ import annotations
import argparse
import copy
import math
from pathlib import Path
import shutil
import subprocess
import sys
import geometry_study as gs
import thermal_field_study as tf
import gap_radiation as rad

BASE_RUN=47347137143
BASE_SHA="44ab4ad51d05f2bce8959c1fe27569a0260ce8a5"
BASE_ARCHIVE=Path(__file__).resolve().parents[1]/"studies"/"thermal-field"/f"run-{BASE_RUN}.json"
CASES=tuple((shape,mode,cooling) for shape,mode in (("circular","bonded"),("four_angles","bonded"),("four_angles","isolated")) for cooling in ("fixed","surface"))
SETTINGS={**tf.SETTINGS,"temperature_tolerance_K":.05,"loss_relative_tolerance":.001,
          "relaxation":.85,"max_iterations":12,"pressure_atm":1.}
H=2
PHASES="ABC"

def key(shape,mode,cooling):return f"{shape}-{mode}-{cooling}"

def initial_temperatures():
    return {p:{"conductor_C":105.,"shell_C":95.} for p in PHASES}

def job_for(shape,mode,temperatures=None):
    j=tf.job_for(shape,mode,H)
    if temperatures is not None:j["materials"]["phase_temperatures_C"]=copy.deepcopy(temperatures)
    return j

def temperatures(rows):
    r={p:{} for p in PHASES}
    for a in rows:r[a["phase"]]["conductor_C" if a["region"]=="main" else "shell_C"]=a["mean_C"]
    assert all(set(v)=={"conductor_C","shell_C"} for v in r.values())
    return r

def differences(old,new):
    return max(abs(old[p][k]-new[p][k]) for p in PHASES for k in ("conductor_C","shell_C"))

def next_temperatures(old,new,relax=SETTINGS["relaxation"]):
    result={p:{k:old[p][k]+relax*(new[p][k]-old[p][k]) for k in ("conductor_C","shell_C")} for p in PHASES}
    assert all(SETTINGS["ambient_C"]-1e-6<=v<=200 for r in result.values() for v in r.values()),"Temperature outside pilot range"
    return result

def h_agrawal(delta,diameter_m,pressure=1.):
    # Agrawal 2001 eq. 31.9, W/ft, A[in²/ft], h[in], delta[C].
    return .0022/.0254**2*math.sqrt(pressure)*abs(delta)**.25/(diameter_m/.0254)**.25

def conv_k(geometry,temp):
    rc=geometry["conductor_outer_diameter_mm"]/2000
    rs=geometry["shell_outer_diameter_mm"]/2000-geometry["shell_wall_mm"]/1000
    # This is still an effective conductivity calibrated on the circular
    # annulus; no forced flow or validated correlation for the four angles.
    return max(tf.SETTINGS["cavity_k_W_mK"],h_agrawal(temp["conductor_C"]-temp["shell_C"],2*rc)*rc*math.log(rs/rc))

def load_source():
    a=gs.read(BASE_ARCHIVE)
    assert a["schema"]=="ipb-thermal-field-study-v1"
    assert a["provenance"]["workflow_run_id"]==BASE_RUN and a["provenance"]["source_commit_sha"]==BASE_SHA
    return a

def checked_fields(folder,job,*,mesh_domain="abc"):
    import numpy as np
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    raw=gs.read(folder/"ipb_result.json");assert raw["job"]==job
    xy,tri,grp,area,q,jq=tf.load_mesh(folder,job,domain=mesh_domain);edges,eg=tf.exterior_edges(tri,grp)
    assert set(eg)=={11,12,13}
    refs={(r["region"],r["phase"]):r for r in raw["result"]["regions"]};rows=[]
    node_phase=np.zeros(len(xy),int)
    for i,ph in enumerate(PHASES,1):
        ids=np.unique(tri[grp%10==i]);assert not np.any(node_phase[ids]);node_phase[ids]=i
        outer=float(np.linalg.norm(xy[edges[eg==i+10,1]]-xy[edges[eg==i+10,0]],axis=1).sum())
        assert abs(outer/(math.pi*job["geometry"]["shell_outer_diameter_mm"]*.001)-1)<.002
        for group,region in ((i,"main"),(10+i,"shell")):
            mask=grp==group;a=area[mask];ref=refs[(region,ph)]
            power=float(np.dot(a,q[mask].mean(axis=1)));jp=float(np.dot(a,jq[mask].mean(axis=1)))
            err=abs(power-ref["P_W_per_m"])/max(1e-9,ref["P_W_per_m"]);independent=abs(power-jp)/max(1,power)
            assert abs(float(a.sum())*1e6/ref["area_mm2"]-1)<1e-4 and err<.001 and independent<.001
            rows.append({"phase":ph,"region":region,"group":group,"FEMM_loss_W_per_m":ref["P_W_per_m"],
                         "mapped_loss_W_per_m":power,"J_formula_loss_W_per_m":jp,
                         "loss_mapping_relative_error":err,"J_formula_relative_error":independent})
    assert np.all(node_phase>0)
    return xy,tri,grp,area,q,edges,eg,rows

def heat_step(folder,job,used,cooling,ray=None,*,settings=None,gap_override=None,mesh_domain="abc"):
    import numpy as np
    xy,tri,grp,area,q,edges,eg,rows=checked_fields(folder,job,mesh_domain=mesh_domain)
    g=job["geometry"];exchange=None
    s=tf.SETTINGS if settings is None else settings
    if cooling=="fixed":
        assert gap_override is None
        ks={p:tf.gap_k(g,s) for p in PHASES}
    else:
        ks={p:conv_k(g,used[p]) for p in PHASES} if gap_override is None else dict(gap_override)
        assert set(ks)==set(PHASES) and all(math.isfinite(v) and v>0 for v in ks.values())
        exchange=rad.build(xy,tri,grp,g,s,ray)
    k=np.where(grp<20,s["metal_k_W_mK"],s["cavity_k_W_mK"])
    k[grp<10]=s.get("conductor_k_W_mK",s["metal_k_W_mK"])
    k[(grp>=10)&(grp<20)]=s.get("shell_k_W_mK",s["metal_k_W_mK"])
    for ph in range(1,4):k[grp==40+ph]=ks[PHASES[ph-1]]
    sol=tf.thermal_solve(xy,tri,k,q,edges,s["ambient_C"],s["h_out_W_m2K"],s["eps_shell_outer"],exchange)
    T=sol["T_C"];balances=[]
    for r in rows:r.update(tf.group_stats(T,tri,area,grp==r["group"]))
    for i,p in enumerate(PHASES,1):
        loss=float(sol["source_W_per_m"][grp%10==i].sum())
        cv=float(sol["conv_W_per_m"][eg==10+i].sum());rd=float(sol["rad_W_per_m"][eg==10+i].sum())
        err=abs(cv+rd-loss)/max(1,loss);assert err<1e-6
        balances.append({"phase":p,"source_W_per_m":loss,"outer_convection_W_per_m":cv,"outer_radiation_W_per_m":rd,"relative_residual":err})
    data={"regions":rows,"phase_heat_balance":balances,"gap_k_W_mK_by_phase":ks,
          "mesh":{"nodes":len(xy),"triangles":len(tri),"outer_edges":len(edges)},
          "thermal_newton_iterations":sol["iterations"],"nodal_residual_W_per_m":sol["residual_W_per_m"]}
    if exchange is not None:
        power=sol["internal_radiation_W_per_m"];ng=exchange["groups_per_phase"]
        means=exchange["surface_weights"]@T
        for i in range(3):
            v=power[i*ng:(i+1)*ng];assert abs(float(v.sum()))<1e-7*max(1,float(np.abs(v).sum()))
        data["radiation"]={k:exchange[k] for k in ("labels","lengths_m","view_factors_by_phase","raw_reciprocity_error","max_view_factor_correction","groups_per_phase")}
        data["radiation"].update(surface_mean_C=means.tolist(),net_outgoing_W_per_m=power.tolist())
    return data,(xy,tri,grp,T,q)

def loss_change(previous,rows):
    if previous is None:return None
    return max(abs(a["mapped_loss_W_per_m"]-b["mapped_loss_W_per_m"])/max(1,a["mapped_loss_W_per_m"]) for a,b in zip(previous,rows))

def converged(record):
    return record["temperature_residual_K"]<=SETTINGS["temperature_tolerance_K"] and record["loss_relative_change"] is not None and record["loss_relative_change"]<=SETTINGS["loss_relative_tolerance"] and record["gap_k_relative_residual"]<=.002

def couple(root,initial,shape,mode,cooling,femm_exe,source_metadata=None,repo=None):
    import numpy as np
    initial_provenance=None
    if source_metadata is not None:
        from study_publication import upstream_provenance
        assert repo, "Explicit upstream metadata requires its repository"
        initial_provenance=upstream_provenance(gs.read(source_metadata),repo,"thermal-raw")
    assert (shape,mode,cooling) in CASES and not root.exists(),"Use a fresh output directory"
    root.mkdir(parents=True);history=[];used=initial_temperatures();previous=None
    source=load_source();base_case=next(c for c in source["cases"] if c["case"]==tf.key(shape,mode,H))
    ray=rad.trace(job_for(shape,mode)["geometry"]) if cooling=="surface" and shape=="four_angles" else None
    for n in range(1,SETTINGS["max_iterations"]+1):
        folder=root/"iterations"/f"{n:03d}"
        j=job_for(shape,mode,None if n==1 else used)
        if n==1:
            shutil.copytree(initial,folder)
        else:
            folder.mkdir(parents=True);gs.dump(folder/"job.json",j)
            subprocess.run(["node",str(gs.HERE/"run.js"),"--job",str(folder/"job.json"),"--outdir",str(folder),
                            "--femm-exe",femm_exe,"--solver-timeout-minutes","30"],check=True)
        data,fields=heat_step(folder,j,used,cooling,ray);new=temperatures(data["regions"])
        if n==1 and cooling=="fixed":
            for a,b in zip(data["regions"],base_case["regions"]):
                assert abs(a["mean_C"]-b["mean_C"])<1e-5 and abs(a["max_C"]-b["max_C"])<1e-5,"Initial thermal replay mismatch"
        kres=0. if cooling=="fixed" else max(abs(conv_k(j["geometry"],new[p])/data["gap_k_W_mK_by_phase"][p]-1) for p in PHASES)
        record={"iteration":n,"input_temperatures_C":copy.deepcopy(used),"computed_temperatures_C":new,
                "temperature_residual_K":differences(used,new),"loss_relative_change":loss_change(previous,data["regions"]),
                "gap_k_relative_residual":kres,"total_loss_W_per_m":sum(r["mapped_loss_W_per_m"] for r in data["regions"]),**data}
        history.append(record);gs.dump(root/"history.json",{"schema":"ipb-coupled-field-history-v1","case":key(shape,mode,cooling),"converged":converged(record),"history":history})
        print(f"Iteration {n}: dT={record['temperature_residual_K']:.7g} K, dP={record['loss_relative_change']}, P={record['total_loss_W_per_m']:.7g} W/m, gap residual={kres:.7g}",flush=True)
        if converged(record):
            xy,tri,grp,T,q=fields;out=root/"final";out.mkdir()
            np.savez_compressed(out/"thermal-field.npz",xy_m=xy,triangles=tri,groups=grp,T_C=T,q_W_m3=q)
            tf.render(xy,tri,grp,T,data["regions"],out)
            result={"schema":"ipb-coupled-thermal-field-v1","case":key(shape,mode,cooling),"shape":shape,"mode":mode,"cooling":cooling,
                "base_run_id":BASE_RUN,"base_commit_sha":BASE_SHA,"settings":SETTINGS,
                "final_job":j,"history":history,"converged":True,
                "limitations":["six area-mean metal temperatures update conductivity, not spatially varying conductivity",
                "surface radiosity uses one surface-mean temperature per profile and inner shell, uniform group flux",
                "Agrawal convective correlation applied to circular reference; equivalent conductivity in gaps is not CFD",
                "constant outside h and emissivity; no axial, support, solar or interphase thermal coupling"]}
            if initial_provenance is not None:
                result.update(initial_source_provenance=initial_provenance,initial_source_result=gs.read(initial/"ipb_result.json"))
            gs.dump(out/"result.json",result)
            lines=["# Coupled thermal field",f"Case {result['case']}; {n} iterations; fixed current 20 kA RMS.","",
                  "| Iteration | Total loss W/m | Max mean temperature residual K | Relative loss change |","|---:|---:|---:|---:|"]
            for r in history:lines.append(f"| {r['iteration']} | {r['total_loss_W_per_m']:.7g} | {r['temperature_residual_K']:.7g} | {r['loss_relative_change']} |")
            lines+=["","| Phase | Region | Mean C | Max C | Span K | Loss W/m |","|---|---|---:|---:|---:|---:|"]
            for r in record["regions"]:lines.append(f"| {r['phase']} | {r['region']} | {r['mean_C']:.6f} | {r['max_C']:.6f} | {r['span_K']:.6f} | {r['mapped_loss_W_per_m']:.6g} |")
            text="\n".join(lines)+"\n";(out/"REPORT.md").write_text(text,encoding="utf-8");print(text,flush=True);return
        previous=data["regions"];used=next_temperatures(used,new)
    raise RuntimeError("Coupled thermal field did not converge within max iterations")

def verify_result(r):
    assert r["schema"]=="ipb-coupled-thermal-field-v1" and r["converged"] is True and r["settings"]==SETTINGS
    assert (r["shape"],r["mode"],r["cooling"]) in CASES and r["case"]==key(r["shape"],r["mode"],r["cooling"])
    assert r["base_run_id"]==BASE_RUN and r["base_commit_sha"]==BASE_SHA
    if "initial_source_provenance" in r:
        from study_publication import check_upstream
        p=r["initial_source_provenance"]
        check_upstream(dict(source_provenance=p,source_run_id=p["workflow_run_id"],
                            source_run_attempt=p["workflow_run_attempt"],source_commit_sha=p["source_commit_sha"]),"thermal-raw")
        assert r["initial_source_result"]["job"]==job_for(r["shape"],r["mode"])
    hist=r["history"];assert 2<=len(hist)<=SETTINGS["max_iterations"]
    used=initial_temperatures();previous=None
    for n,a in enumerate(hist,1):
        assert a["iteration"]==n and differences(used,a["input_temperatures_C"])<1e-8
        assert len(a["regions"])==6 and len(a["phase_heat_balance"])==3
        assert all(v["loss_mapping_relative_error"]<.001 and v["J_formula_relative_error"]<.001 for v in a["regions"])
        assert all(v["relative_residual"]<1e-6 for v in a["phase_heat_balance"])
        new=temperatures(a["regions"]);assert differences(new,a["computed_temperatures_C"])<1e-8
        assert abs(differences(used,new)-a["temperature_residual_K"])<1e-8
        ref=loss_change(previous,a["regions"])
        if ref is None:assert a["loss_relative_change"] is None
        else:assert abs(ref-a["loss_relative_change"])<1e-10
        if r["cooling"]=="surface":
            d=a["radiation"];ng=d["groups_per_phase"]
            assert ng in (2,5) and len(d["net_outgoing_W_per_m"])==3*ng
            assert d["raw_reciprocity_error"]<.005 and d["max_view_factor_correction"]<.01
            for i in range(3):
                v=d["net_outgoing_W_per_m"][i*ng:(i+1)*ng];assert abs(sum(v))<1e-7*max(1,sum(map(abs,v)))
        else:assert "radiation" not in a
        if n<len(hist):assert not converged(a)
        previous=a["regions"]
        if n<len(hist):used=next_temperatures(used,new)
    assert converged(hist[-1]) and differences(used,r["final_job"]["materials"]["phase_temperatures_C"])<1e-8
    return r

def summarize(root,out):
    rows=[verify_result(gs.read(root/key(*c)/"result.json")) for c in CASES]
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",{"schema":"ipb-coupled-thermal-field-study-v1","cases":rows})
    lines=["# Coupled distributed temperature field","",
           "Six area-mean electrical temperatures; distributed Joule sources and nonlinear thermal FEM. Surface model adds group radiosity and temperature-dependent effective gap convection; outside h stays fixed.","",
           "| Case | Iterations | Initial P W/m | Final P W/m | Max conductor C | Max shell C | Max shell span K | Final residual K |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        h=r["history"];a=h[-1];main=[v for v in a["regions"] if v["region"]=="main"];shell=[v for v in a["regions"] if v["region"]=="shell"]
        lines.append(f"| {r['case']} | {len(h)} | {h[0]['total_loss_W_per_m']:.6g} | {a['total_loss_W_per_m']:.6g} | {max(v['max_C'] for v in main):.5f} | {max(v['max_C'] for v in shell):.5f} | {max(v['span_K'] for v in shell):.5f} | {a['temperature_residual_K']:.6g} |")
    lines+=["","Fixed and surface models differ in both internal radiation and convection. Differences are model sensitivity, not measured temperature error.",
        "No CFD, local radiative view factors per FE node, interphase thermal coupling or spatial conductivity within one metal region."]
    text="\n".join(lines)+"\n";(out/"REPORT.md").write_text(text,encoding="utf-8");print(text,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("couple","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--initial",type=Path);p.add_argument("--out",type=Path)
    p.add_argument("--shape",choices=("circular","four_angles"));p.add_argument("--mode",choices=("bonded","isolated"));p.add_argument("--cooling",choices=("fixed","surface"));p.add_argument("--femm-exe")
    p.add_argument("--source-run-metadata",type=Path);p.add_argument("--repo")
    a=p.parse_args()
    if a.task=="couple":couple(a.root,a.initial,a.shape,a.mode,a.cooling,a.femm_exe,a.source_run_metadata,a.repo)
    else:summarize(a.root,a.out)
