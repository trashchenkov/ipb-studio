#!/usr/bin/env python3
"""User-defined floating shell network using new FEMM basis and direct solves.

One uniform cross-section (arbitrary supported geometry and metal laws),
up to six longitudinal segments, three finite nonnegative resistances to a
local floating node at each station. No earth/metal return; no thermal coupling.
"""
import argparse
import copy
import hashlib
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import distributed_thermal as dt
import geometry_study as gs
import shell_connection_study as sc
import shell_intermediate_study as si
from material_properties import phase_resistivity
from publish_distributed_thermal import compare
from numeric_validation import same_numeric

SCHEMA="ipb-shell-network-job-v1"
RESULT="ipb-shell-network-result-v1"
BASIS=("isolated","basis_a","basis_b","bonded")
PHASES="ABC"

def validate(request):
    dt.keys(request,("schema","electromagnetic_job","lengths_m","links_microohm"))
    if request["schema"]!=SCHEMA:raise ValueError("Unknown shell network schema")
    job,_=dt.validate_nominal_job(request["electromagnetic_job"])
    lengths=request["lengths_m"];links=request["links_microohm"]
    n=si.parameters(lengths,links)
    if n>6 or sum(lengths)>10000:raise ValueError("Network pilot supports 1..6 sections and total length <=10000 m")
    if any(v>1e8 for row in links for v in row):raise ValueError("Link exceeds 1e8 microohm; open links are not represented by infinity")
    return job,copy.deepcopy(lengths),copy.deepcopy(links)

def prescribed_job(base,mode,I=None):
    j=copy.deepcopy(base)
    j["electrical"]["mode"]=mode
    if mode=="prescribed_shells":
        if I is None or len(I)!=3:raise ValueError("Missing shell phasors")
        j["electrical"]["shell_phasors_rms_A"]=sc.cv(I)
    elif I is not None:raise ValueError("Unexpected shell phasors")
    j["require_circuit_diagnostics"]=True
    return j

def basis_job(base,name):
    if name not in BASIS:raise ValueError("Unknown basis job")
    if name in ("isolated","bonded"):return prescribed_job(base,name)
    a=sc.BASIS_A
    I=[a+0j,0j,-a+0j] if name=="basis_a" else [0j,a+0j,-a+0j]
    return prescribed_job(base,"prescribed_shells",I)

def preflight(request):
    base,L,R=validate(request)
    with tempfile.TemporaryDirectory() as d:
        for name in BASIS:
            folder=Path(d)/name;folder.mkdir()
            p=folder/"job.json";gs.dump(p,basis_job(base,name))
            subprocess.run([sys.executable,str(gs.HERE/"generate.py"),"--job",str(p),"--outdir",str(folder)],check=True)
    return dict(schema="ipb-shell-network-preflight-v1",sections=len(L),
                femm_solves=4+len(L),physical_length_m=sum(L),
                supported_topology="floating three-shell contacts; uniform cross-section; no external return")

def read_direct(folder,expected,root):
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    p=folder/"ipb_result.json";raw=gs.read(p)
    assert same_numeric(raw["job"],expected), "Unexpected direct FEMM job"
    r=raw["result"];m=expected["materials"];mode=expected["electrical"]["mode"]
    rows=r["regions"]
    assert len(rows)==6 and {(x["phase"],x["region"]) for x in rows}=={(ph,k) for ph in PHASES for k in ("main","shell")}
    areas=gs.metal_areas(expected["geometry"]);currents={};losses={}
    for x in rows:
        ph,k=x["phase"],x["region"];area=x["area_mm2"]
        I=complex(x["I_re_peak_A"],x["I_im_peak_A"])/math.sqrt(2)
        assert abs(area/areas[k]-1)<.003
        lower=abs(I)**2*phase_resistivity(m,k,ph)/(area*1e-6)
        P=x["P_W_per_m"];assert math.isfinite(P) and P>=0 and P+max(.01,.005*lower)>=lower
        currents[k,ph]=I;losses[k,ph]=P
    shell=[currents["shell",ph] for ph in PHASES]
    assert abs(sum(shell))<.15
    if mode=="isolated":assert max(map(abs,shell))<.15
    if mode=="prescribed_shells":
        target=sc.uv(expected["electrical"]["shell_phasors_rms_A"])
        assert sc.vnorm(sc.subtract(shell,target))<max(.15,1e-5*sc.vnorm(target))
    circuits={c["circuit"]:c for c in r["circuits"]}
    main_names=[f"phase_{i}" for i in range(1,4)]
    shell_names=["bonded_shells"] if mode=="bonded" else [f"{'prescribed' if mode=='prescribed_shells' else 'isolated'}_shell_{i}" for i in range(1,4)]
    assert set(circuits)==set(main_names+shell_names)
    def I(name):
        c=circuits[name];return complex(c["I_re_peak_A"],c["I_im_peak_A"])/math.sqrt(2)
    def V(name):
        c=circuits[name];return complex(c["V_re_V"],c["V_im_V"])/math.sqrt(2)
    main=[currents["main",ph] for ph in PHASES]
    assert sc.vnorm(sc.subtract([I(k) for k in main_names],main))<.15
    if mode!="bonded":assert sc.vnorm(sc.subtract([I(k) for k in shell_names],shell))<.15
    total=sum(losses.values());power=sum((V(k)*I(k).conjugate()).real for k in circuits)
    assert abs(power-total)<=max(.05,.005*total),"Terminal power does not match FEMM losses"
    main_power=sum((V(k)*I(k).conjugate()).real for k in main_names)
    forces=r["forces"];assert len(forces)==6
    f=raw["field"];assert f["unit"]=="T" and f["metadata"]["quantity"]=="RMS vector magnitude of magnetic induction"
    return dict(job=expected,source=str(p.relative_to(root).as_posix()),source_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        shell_current_rms_A=sc.cv(shell),shell_voltage_rms_V_per_m=sc.cv([V(k) for k in shell_names]),
        main_current_rms_A=sc.cv(main),main_voltage_rms_V_per_m=sc.cv([V(k) for k in main_names]),
        losses_W_per_m={k:sum(losses[k,ph] for ph in PHASES) for k in ("main","shell")} | {"total":total},
        source_power_W_per_m=power,main_terminal_power_W_per_m=main_power,
        field_grid_peak_T=max(f["values"]),forces=forces)

def identify(records,L):
    voltages=[sc.uv(records[k]["shell_voltage_rms_V_per_m"]) for k in ("isolated","basis_a","basis_b")]
    d0,Z,reciprocity=sc.identify(*voltages)
    model={"source_loop_voltage_V_per_m":sc.cv(d0),"loop_impedance_ohm_per_m":[sc.cv(row) for row in Z],
           "basis_A_rms":sc.BASIS_A,"reciprocity_relative":reciprocity}
    base={"model":model}
    predicted=si.solve(base,[sum(L)],[[0,0,0],[0,0,0]])[0]
    bonded=sc.uv(records["bonded"]["shell_current_rms_A"])
    scale=max(1.,sc.vnorm(bonded),.001*records["bonded"]["job"]["electrical"]["phase_current_rms_A"])
    error=sc.vnorm(sc.subtract(predicted,bonded))/scale
    assert error<.005,"Zero-contact-resistance oracle failed"
    model["ideal_bonded_current_relative_error"]=error
    return base

def evaluate(root,request):
    base,L,R=validate(request)
    records={name:read_direct(root/"basis"/name,basis_job(base,name),root) for name in BASIS}
    network=identify(records,L)
    I=si.solve(network,L,R);sections=[]
    d0=sc.uv(network["model"]["source_loop_voltage_V_per_m"])
    Z=[sc.uv(row) for row in network["model"]["loop_impedance_ohm_per_m"]]
    for k,(length,cur) in enumerate(zip(L,I),1):
        folder=root/"sections"/f"{k:03d}"
        actual=read_direct(folder,prescribed_job(base,"prescribed_shells",cur),root)
        actual_I=sc.uv(actual["shell_current_rms_A"]);V=sc.uv(actual["shell_voltage_rms_V_per_m"])
        expected_loop=[x+y for x,y in zip(d0,sc.mm(Z,cur[:2]))]
        error=sc.vnorm(sc.subtract(sc.loops(V),expected_loop))/max(.001,sc.vnorm(d0),sc.vnorm(expected_loop))
        assert error<.001,"Fresh FEMM shell loop response mismatch"
        actual.update(index=k,length_m=length,loop_voltage_relative_error=error,
                      requested_shell_current_rms_A=sc.cv(cur),
                      section_metal_loss_W=length*actual["losses_W_per_m"]["total"])
        sections.append(actual)
    actual_I=[sc.uv(r["shell_current_rms_A"]) for r in sections]
    V=[sc.uv(r["shell_voltage_rms_V_per_m"]) for r in sections]
    metal=sum(s["section_metal_loss_W"] for s in sections)
    balances=si.closure(network,L,R,actual_I,V,metal)
    main_power=sum(l*s["main_terminal_power_W_per_m"] for l,s in zip(L,sections))
    residual=main_power-balances["total_losses_W"]
    assert abs(residual)<.005*max(1.,balances["total_losses_W"]),"Complete source-power balance"
    return dict(schema=RESULT,requested_job=request,model=network["model"],basis=records,sections=sections,
                checks={**balances,"main_source_power_W":main_power,"complete_power_residual_W":residual},
                limitations=["Uniform cross-section and fixed temperatures along all sections.",
                             "Floating station nodes, no external metallic/earth return; no local contact fields.",
                             "Harmonic electromagnetic analysis only. Link power is not contact temperature.",
                             "Numerical checks do not certify allowable operating or fault loads."])

def read_basis(root,base):
    return {name:read_direct(root/"basis"/name,basis_job(base,name),root) for name in BASIS}

def run_one(folder,job,femm_exe):
    folder.mkdir(parents=True,exist_ok=False)
    p=folder/"requested-section.json";gs.dump(p,job)
    subprocess.run(["node",str(gs.HERE/"run.js"),"--job",str(p),"--outdir",str(folder),
        "--femm-exe",str(femm_exe),"--python",sys.executable,"--solver-timeout-minutes","30"],check=True)

def write_report(result,path):
    m=result["model"];c=result["checks"]
    lines=["# User-defined shell network — verified direct FEMM","",
        f"Basis reciprocity relative: {m['reciprocity_relative']:.8g}. Ideal bonded oracle relative: {m['ideal_bonded_current_relative_error']:.8g}.",
        "", "| Section | Length m | Shell A RMS A | Shell B RMS A | Shell C RMS A | Metal losses W/m | Direct loop error % |",
        "|---:|---:|---:|---:|---:|---:|---:|"]
    for s in result["sections"]:
        a,b,d=map(abs,sc.uv(s["shell_current_rms_A"]))
        lines.append(f"| {s['index']} | {s['length_m']:.7g} | {a:.8g} | {b:.8g} | {d:.8g} | {s['losses_W_per_m']['total']:.8g} | {100*s['loop_voltage_relative_error']:.6g} |")
    lines+=["",f"Metal loss {c['metal_losses_W']:.8g} W; contacts {c['link_losses_W']:.8g} W; total {c['total_losses_W']:.8g} W.",
        f"KCL residual {c['max_kcl_residual_A']:.8g} A; max KVL relative residual {max(c['section_loop_residual_relative']):.8g}; complete power residual {c['complete_power_residual_W']:.8g} W.",
        "",*result["limitations"]]
    report="\n".join(lines)+"\n";path.write_text(report,encoding="utf-8");print(report,flush=True)

def run(request,root,femm_exe):
    base,L,R=validate(request);preflight(request)
    root.mkdir(parents=True,exist_ok=False);gs.dump(root/"requested-job.json",request)
    for name in BASIS:run_one(root/"basis"/name,basis_job(base,name),femm_exe)
    network=identify(read_basis(root,base),L)
    for i,cur in enumerate(si.solve(network,L,R),1):
        run_one(root/"sections"/f"{i:03d}",prescribed_job(base,"prescribed_shells",cur),femm_exe)
    result=evaluate(root,request)
    write_report(result,root/"REPORT.md")
    tmp=root/"result.tmp.json";gs.dump(tmp,result);tmp.replace(root/"result.json")
    return result

def verify(root):
    saved=gs.read(root/"result.json")
    request=gs.read(root/"requested-job.json")
    assert saved["schema"]==RESULT and saved["requested_job"]==request
    replay=evaluate(root,request)
    compare(saved,replay)
    print("Network result and raw FEMM outputs verified",flush=True)
    return saved

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("preflight","run","verify"))
    p.add_argument("--job",type=Path);p.add_argument("--root",type=Path);p.add_argument("--femm-exe",type=Path);a=p.parse_args()
    if a.task=="preflight":print(preflight(gs.read(a.job)))
    elif a.task=="run":run(gs.read(a.job),a.root,a.femm_exe)
    else:verify(a.root)
