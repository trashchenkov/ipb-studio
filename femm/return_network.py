#!/usr/bin/env python3
"""User-defined continuous metallic return and floating shell stations.

Six new FEMM basis solves, then one direct solve per section. All phasors
are RMS outside FEMM. No conductive soil, ground grid, or end fields.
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
import metallic_return_study as mr
import segmented_return_study as sr
import shell_network as sn
from geometry import phase_centers, field_extents
from shell_currents import return_config
from material_properties import phase_resistivity
from publish_distributed_thermal import compare

SCHEMA="ipb-return-network-job-v1"
RESULT="ipb-return-network-result-v1"
BASIS=mr.BASIS

def validate(request):
    dt.keys(request,("schema","electromagnetic_job","return_path","lengths_m","links_microohm","return_links_microohm"))
    if request["schema"]!=SCHEMA:raise ValueError("Unknown return network schema")
    base,_=dt.validate_nominal_job(request["electromagnetic_job"])
    L,R,G=(request[k] for k in ("lengths_m","links_microohm","return_links_microohm"))
    sr.inputs(L,R,G)
    if len(L)>6 or sum(L)>10000:raise ValueError("Expected 1..6 sections, total length <=10000 m")
    if any(v>1e8 for row in R for v in row) or any(v is not None and v>1e8 for v in G):
        raise ValueError("Use null for an open G link, not an excessively large resistance")
    ret=copy.deepcopy(request["return_path"])
    j=copy.deepcopy(base);j["electrical"]["mode"]="bonded_return";j["return_path"]=ret
    return_config(j)
    g=base["geometry"];r=g["shell_outer_diameter_mm"]/2
    centers=phase_centers(g,r);x,y=ret["center_mm"];a=ret["radius_mm"];bound=base["solver"]["outer_radius_mm"]
    if any(math.hypot(x-cx,y-cy)<=r+a for cx,cy in centers):
        raise ValueError("Metallic return touches or overlaps a phase shell")
    if math.hypot(x,y)+a>=bound-500:raise ValueError("Metallic return too near external boundary")
    hx,hy=field_extents(centers,r);hx=max(hx,abs(x)+a+250);hy=max(hy,abs(y)+a+250)
    if math.hypot(hx,hy)/math.cos(math.pi/120)>=bound:raise ValueError("Increase outer radius to contain the return field grid")
    return base,ret,copy.deepcopy(L),copy.deepcopy(R),copy.deepcopy(G)

def job_for(base,ret,mode,I=None):
    j=copy.deepcopy(base);j["electrical"]["mode"]=mode;j["return_path"]=copy.deepcopy(ret)
    if mode=="prescribed_return":
        if I is None or len(I)!=3:raise ValueError("Three shell phasors required")
        j["electrical"]["shell_phasors_rms_A"]=sc.cv(I)
    elif I is not None:raise ValueError("Unexpected shell phasors")
    j["solver"]["include_return_in_field_grid"]=True
    j["require_circuit_diagnostics"]=True
    return j

def basis_job(base,ret,name):
    if name not in BASIS:raise ValueError("Unknown basis")
    if name=="ideal":return job_for(base,ret,"bonded_return")
    if name=="floating":return job_for(base,ret,"floating_return")
    q=[0j]*3
    if name!="zero":q["abc".index(name)]=complex(mr.BASIS_A)
    return job_for(base,ret,"prescribed_return",q)

def preflight(request):
    base,ret,L,R,G=validate(request)
    with tempfile.TemporaryDirectory() as d:
        for name in BASIS:
            folder=Path(d)/name;folder.mkdir()
            p=folder/"job.json";gs.dump(p,basis_job(base,ret,name))
            subprocess.run([sys.executable,str(gs.HERE/"generate.py"),"--job",str(p),"--outdir",str(folder)],check=True)
    return dict(schema="ipb-return-network-preflight-v1",sections=len(L),femm_solves=6+len(L),physical_length_m=sum(L))

def read_direct(folder,expected,root):
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    p=folder/"ipb_result.json";raw=gs.read(p);saved=raw["job"]
    assert raw["schema"]=="ipb-return-section-result-v1"
    if expected["electrical"]["mode"]=="prescribed_return":
        a,b=copy.deepcopy(saved),copy.deepcopy(expected)
        av=sc.uv(a["electrical"].pop("shell_phasors_rms_A"));bv=sc.uv(b["electrical"].pop("shell_phasors_rms_A"))
        assert a==b and sc.vnorm(sc.subtract(av,bv))<=1e-8+1e-10*sc.vnorm(bv)
    else:assert saved==expected
    r=raw["result"];m=saved["materials"];ret=saved["return_path"];mode=saved["electrical"]["mode"]
    rows=r["regions"]
    assert len(rows)==7 and {(x["phase"],x["region"]) for x in rows}=={(ph,k) for ph in "ABC" for k in ("main","shell")}|{("G","return")}
    areas=gs.metal_areas(saved["geometry"]);areas["return"]=math.pi*ret["radius_mm"]**2
    currents={};losses={}
    for x in rows:
        ph,k=x["phase"],x["region"];area=x["area_mm2"];I=mr.current(x)
        assert abs(area/areas[k]-1)<.003
        rho=ret["rho20_ohm_m"]*(1+ret["alpha_per_K"]*(ret["temperature_C"]-20)) if k=="return" else phase_resistivity(m,k,ph)
        floor=abs(I)**2*rho/(area*1e-6);P=x["P_W_per_m"]
        assert math.isfinite(P) and P>=0 and P+max(.01,.005*floor)>=floor
        currents[k,ph]=I;losses[k,ph]=P
    I=[currents["shell",ph] for ph in "ABC"]+[currents["return","G"]]
    assert abs(sum(I))<.2
    c={x["circuit"]:x for x in r["circuits"]}
    main_names=[f"phase_{i}" for i in range(1,4)]
    if mode=="bonded_return":
        names=["bonded_return"];V=[mr.voltage(c[names[0]])]*4
    elif mode=="floating_return":
        names=["bonded_shells","return_wire"];V=[mr.voltage(c[names[0]])]*3+[mr.voltage(c[names[1]])]
        assert abs(I[3])<.05
    else:
        names=[f"prescribed_shell_{i}" for i in range(1,4)]+["return_wire"]
        V=[mr.voltage(c[n]) for n in names]
        assert max(abs(mr.current(c[n])-v) for n,v in zip(names,I))<.15
    assert set(c)==set(main_names+names)
    P={k:sum(v for (region,_),v in losses.items() if region==k) for k in ("main","shell","return")};P["total"]=sum(P.values())
    pin=sum((mr.voltage(x)*mr.current(x).conjugate()).real for x in c.values())
    assert abs(pin-P["total"])<max(.05,.005*P["total"])
    main_power=sum((mr.voltage(c[n])*mr.current(c[n]).conjugate()).real for n in main_names)
    f=raw["field"];assert f["unit"]=="T" and f["metadata"]["quantity"]=="RMS vector magnitude of magnetic induction"
    assert len(r["forces"])==7
    return dict(job=saved,source=p.relative_to(root).as_posix(),source_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        currents_rms_A=sc.cv(I),loop_conductor_voltage_rms_V_per_m=sc.cv(V),
        losses_W_per_m=P,main_terminal_power_W_per_m=main_power,source_power_W_per_m=pin,
        field_grid_peak_T=max(f["values"]),forces=r["forces"])

def identify(records,L):
    model=mr.identify(records)
    for name,G in (("ideal",[0,0]),("floating",[0,None])):
        pred=sr.solve(model,[sum(L)],[[0]*3,[0]*3],G)[0]
        actual=sc.uv(records[name]["currents_rms_A"])
        error=sc.vnorm(sc.subtract(pred,actual))/max(1,sc.vnorm(actual))
        assert error<.005,name+" independent oracle"
        model[name+"_current_relative_error"]=error
    # Basis is stored once, not duplicated in the impedance metadata.
    model.pop("basis_records")
    return model

def basis_records(root,base,ret):
    return {name:read_direct(root/"basis"/name,basis_job(base,ret,name),root) for name in BASIS}

def evaluate(root,request):
    base,ret,L,R,G=validate(request)
    records=basis_records(root,base,ret);model=identify(records,L)
    I=sr.solve(model,L,R,G)
    d=sc.uv(model["source_loop_voltage_V_per_m"]);Z=[sc.uv(row) for row in model["loop_impedance_ohm_per_m"]]
    sections=[]
    for k,(length,cur) in enumerate(zip(L,I),1):
        a=read_direct(root/"sections"/f"{k:03d}",job_for(base,ret,"prescribed_return",cur[:3]),root)
        actual=sc.uv(a["currents_rms_A"])
        assert sc.vnorm(sc.subtract(cur,actual))<max(.2,1e-5*sc.vnorm(cur))
        V=sc.uv(a["loop_conductor_voltage_rms_V_per_m"])
        expected=[x+y for x,y in zip(d,sc.mm(Z,cur[:3]))]
        error=sc.vnorm(sc.subtract(mr.diff(V),expected))/max(.001,sc.vnorm(d),sc.vnorm(expected))
        assert error<.001,"Direct FEMM loop voltage mismatch"
        a.update(index=k,length_m=length,loop_voltage_relative_error=error,requested_currents_rms_A=sc.cv(cur),
                 section_metal_loss_W=length*a["losses_W_per_m"]["total"])
        sections.append(a)
    actual=[sc.uv(a["currents_rms_A"]) for a in sections]
    V=[sc.uv(a["loop_conductor_voltage_rms_V_per_m"]) for a in sections]
    metal=sum(a["section_metal_loss_W"] for a in sections)
    checks=sr.closure(model,L,R,G,actual,V,metal)
    main=sum(l*a["main_terminal_power_W_per_m"] for l,a in zip(L,sections))
    residual=main-checks["total_losses_W"]
    assert abs(residual)<.005*max(1,checks["total_losses_W"])
    return dict(schema=RESULT,requested_job=request,model=model,basis=records,sections=sections,
        checks={**checks,"main_source_power_W":main,"complete_power_residual_W":residual},
        limitations=["Uniform cross-section and fixed temperatures along all sections.",
                     "Four continuous longitudinal branches; local floating nodes; exact open G links.",
                     "No conductive soil, earth fault, station grounding grid, touch/step voltage or contact heating.",
                     "Harmonic cross-sectional fields away from stations; not thermal or mechanical qualification."])

def write_report(result,path):
    c=result["checks"];m=result["model"]
    lines=["# User-defined continuous metallic-return network","",
           f"Reciprocity {m['reciprocity_residual']:.8g}; bonded oracle {m['ideal_current_relative_error']:.8g}; floating oracle {m['floating_current_relative_error']:.8g}.",
           "| Section | Length m | Shell A A RMS | Shell B | Shell C | Return G | Metal W/m | Direct voltage error % |",
           "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in result["sections"]:
        a,b,d,g=map(abs,sc.uv(s["currents_rms_A"]))
        lines.append(f"| {s['index']} | {s['length_m']:.7g} | {a:.8g} | {b:.8g} | {d:.8g} | {g:.8g} | {s['losses_W_per_m']['total']:.8g} | {100*s['loop_voltage_relative_error']:.6g} |")
    lines+=["",f"Metal {c['metal_losses_W']:.8g} W; contacts {c['link_losses_W']:.8g} W; total {c['total_losses_W']:.8g} W.",
            f"KCL {c['max_kcl_residual_A']:.8g} A; open G residual {c['max_open_return_link_current_A']:.8g} A; projected KVL {c['projected_kvl_relative']:.8g}; complete power residual {c['complete_power_residual_W']:.8g} W.",
            "",*result["limitations"]]
    report="\n".join(lines)+"\n";path.write_text(report,encoding="utf-8");print(report,flush=True)

def run(request,root,femm_exe):
    base,ret,L,R,G=validate(request);preflight(request)
    root.mkdir(parents=True,exist_ok=False);gs.dump(root/"requested-job.json",request)
    for name in BASIS:sn.run_one(root/"basis"/name,basis_job(base,ret,name),femm_exe)
    model=identify(basis_records(root,base,ret),L)
    for i,cur in enumerate(sr.solve(model,L,R,G),1):
        sn.run_one(root/"sections"/f"{i:03d}",job_for(base,ret,"prescribed_return",cur[:3]),femm_exe)
    result=evaluate(root,request);write_report(result,root/"REPORT.md")
    tmp=root/"result.tmp.json";gs.dump(tmp,result);tmp.replace(root/"result.json")
    return result

def verify(root):
    saved=gs.read(root/"result.json");request=gs.read(root/"requested-job.json")
    assert saved["schema"]==RESULT and saved["requested_job"]==request
    compare(saved,evaluate(root,request))
    print("Return network and all direct FEMM outputs verified",flush=True)
    return saved

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("preflight","run","verify"))
    p.add_argument("--job",type=Path);p.add_argument("--root",type=Path);p.add_argument("--femm-exe",type=Path);a=p.parse_args()
    if a.task=="preflight":print(preflight(gs.read(a.job)))
    elif a.task=="run":run(gs.read(a.job),a.root,a.femm_exe)
    else:verify(a.root)
