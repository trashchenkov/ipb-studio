#!/usr/bin/env python3
"""Explicit metallic return conductor: 4-wire cross-section, 3 loop currents.

The return conductor is in the field domain. Its net current balances the
three shell currents; the three prescribed main currents sum to zero.
This is not a conductive-earth or ground-grid calculation.
"""
import argparse
import csv
import math
import subprocess
import sys
from pathlib import Path
import geometry_study as gs
import shell_connection_study as sc
import shell_intermediate_study as si

BASIS_A=10000.0
LENGTH_M=100.0
RETURN={"center_mm":[0,-2200],"radius_mm":25,"rho20_ohm_m":1.724e-8,"alpha_per_K":.00393,"temperature_C":75}
BASIS=("zero","a","b","c","floating","ideal")
CASES={
    "one_point":{"shell_links_microohm":[[10,1000,10],[10,10,10]],"return_links_microohm":[0,None]},
    "two_point_ideal":{"shell_links_microohm":[[0,0,0],[0,0,0]],"return_links_microohm":[0,0]},
    "two_point_equal":{"shell_links_microohm":[[10,10,10],[10,10,10]],"return_links_microohm":[10,10]},
    "two_point_defect":{"shell_links_microohm":[[10,1000,10],[10,10,10]],"return_links_microohm":[10,10]},
    "two_point_resistive":{"shell_links_microohm":[[10,1000,10],[10,10,10]],"return_links_microohm":[1000,1000]}
}
def qfull(q):return list(q)+[-sum(q)]
def diff(v):return [z-v[3] for z in v[:3]]
def current(r):return complex(r["I_re_peak_A"],r["I_im_peak_A"])/math.sqrt(2)
def voltage(r):return complex(r["V_re_V"],r["V_im_V"])/math.sqrt(2)

def job_for(mode,q=None):
    j=gs.make_job("four_angles","row","isolated",2)
    j["electrical"]["mode"]=mode
    if mode=="prescribed_return":j["electrical"]["shell_phasors_rms_A"]=sc.cv(q)
    j["return_path"]=RETURN.copy()
    j["require_circuit_diagnostics"]=True
    return j

def basis_job(name):
    if name=="ideal":return job_for("bonded_return")
    if name=="floating":return job_for("floating_return")
    q=[0j]*3
    if name!="zero":q["abc".index(name)]=complex(BASIS_A)
    return job_for("prescribed_return",q)

def read(folder,expected):
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    data=gs.read(folder/"ipb_result.json")
    assert data["schema"]=="ipb-return-section-result-v1" and data["job"]==expected
    res=data["result"];mode=expected["electrical"]["mode"]
    rows={r["region"]+r["phase"]:r for r in res["regions"]}
    assert len(rows)==7 and len(res["forces"])==7
    areas=gs.metal_areas(expected["geometry"]);areas["return"]=math.pi*RETURN["radius_mm"]**2
    for r in rows.values():assert abs(r["area_mm2"]/areas[r["region"]]-1)<.002
    I=[current(rows["shell"+p]) for p in "ABC"]+[current(rows["returnG"])]
    assert abs(sum(I))<.2
    c={r["circuit"]:r for r in res["circuits"]}
    if mode=="bonded_return":V=[voltage(c["bonded_return"])]*4
    elif mode=="floating_return":V=[voltage(c["bonded_shells"])]*3+[voltage(c["return_wire"])]
    else:
        names=[f"prescribed_shell_{i}" for i in range(1,4)]+["return_wire"]
        V=[voltage(c[n]) for n in names]
        assert max(abs(current(c[n])-v) for n,v in zip(names,I))<.15
    P={k:sum(r["P_W_per_m"] for r in rows.values() if r["region"]==k) for k in ("main","shell","return")}
    P["total"]=sum(P.values())
    pin=sum((voltage(r)*current(r).conjugate()).real for r in c.values())
    assert abs(pin-P["total"])<max(.05,.005*P["total"]),"Terminal power mismatch"
    samples,mesh=gs.raw_probes(folder,expected)
    with (folder/f"external_{mode}.csv").open(newline="",encoding="utf-8-sig") as f:
        B=[sc.cv([complex(float(r[k+"_re_T"]),float(r[k+"_im_T"]))/math.sqrt(2) for k in ("Bx","By")]) for r in csv.DictReader(f)]
    assert len(B)==72
    return {"job":expected,"currents_rms_A":sc.cv(I),"loop_conductor_voltage_rms_V_per_m":sc.cv(V),
        "terminal_voltage_rms_V_per_m":sc.cv([voltage(c[f"phase_{i}"]) for i in range(1,4)]+V),
        "losses_W_per_m":P,"external_samples_mT":samples,"probe_B_rms_T":B,"mesh":mesh,"forces":res["forces"]}

def identify(records):
    d=diff(sc.uv(records["zero"]["loop_conductor_voltage_rms_V_per_m"]))
    columns=[[z/BASIS_A for z in sc.subtract(diff(sc.uv(records[n]["loop_conductor_voltage_rms_V_per_m"])),d)] for n in "abc"]
    Z=[[columns[j][i] for j in range(3)] for i in range(3)]
    scale=max(abs(z) for row in Z for z in row)
    err=max(abs(Z[i][j]-Z[j][i]) for i in range(3) for j in range(3))/scale
    assert err<.005,"Reciprocity"
    # Hermitian real-power matrix: positive definite by Cholesky.
    H=[[(Z[i][j]+Z[j][i].conjugate())/2 for j in range(3)] for i in range(3)]
    C=[[0j]*3 for _ in range(3)]
    for i in range(3):
        for j in range(i+1):
            v=H[i][j]-sum(C[i][k]*C[j][k].conjugate() for k in range(j))
            if i==j:
                assert v.real>0 and abs(v.imag)<1e-10
                C[i][j]=math.sqrt(v.real)
            else:C[i][j]=v/C[j][j]
    return {"schema":"ipb-metallic-return-basis-v1","source_loop_voltage_V_per_m":sc.cv(d),
        "loop_impedance_ohm_per_m":[sc.cv(row) for row in Z],"reciprocity_residual":err,
        "basis_A_rms":BASIS_A,"basis_records":records}

def solve(model,L,shell_links,return_links):
    assert L>0 and len(shell_links)==2 and all(len(r)==3 for r in shell_links)
    r=[(shell_links[0][i]+shell_links[1][i])*1e-6 for i in range(3)]
    assert all(math.isfinite(x) and x>=0 for x in r)
    Z=[sc.uv(row) for row in model["loop_impedance_ohm_per_m"]];d=sc.uv(model["source_loop_voltage_V_per_m"])
    A=[[L*Z[i][j]+(r[i] if i==j else 0) for j in range(3)] for i in range(3)]
    b=[-L*v for v in d]
    if None in return_links:
        # One or zero attachment: no longitudinal return current. Project
        # q onto [x,y,-x-y]; unknown common-mode loop voltage cancels.
        P=[[1,0],[0,1],[-1,-1]]
        T=[[sum(P[k][i]*A[k][l]*P[l][j] for k in range(3) for l in range(3)) for j in range(2)] for i in range(2)]
        rhs=[sum(P[k][i]*b[k] for k in range(3)) for i in range(2)]
        x=si.gauss(T,rhs);q=sc.full(x)
    else:
        rg=sum(return_links)*1e-6
        assert all(math.isfinite(x) and x>=0 for x in return_links)
        q=si.gauss([[a+rg for a in row] for row in A],b)
    return qfull(q)

def prepare_model(root,out):
    records={n:read(root/n,basis_job(n)) for n in BASIS}
    model=identify(records)
    for n,ground in [("ideal",[0,0]),("floating",[0,None])]:
        p=solve(model,LENGTH_M,[[0]*3,[0]*3],ground)
        actual=sc.uv(records[n]["currents_rms_A"])
        err=sc.vnorm(sc.subtract(p,actual))/max(1,sc.vnorm(actual))
        assert err<.005,f"{n} reference current error {err}"
        model[n+"_current_relative_error"]=err
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"model.json",model)
    print("Identified explicit-return loop impedance; both independent limiting cases passed.",flush=True)

def direct_job(model,name):
    c=CASES[name];I=solve(model,LENGTH_M,**{"shell_links":c["shell_links_microohm"],"return_links":c["return_links_microohm"]})
    j=job_for("prescribed_return",I[:3]);j["shell_connection"]={"type":"metallic_return","case":name,"length_m":LENGTH_M,**c}
    return j

def prediction(model,I):
    records=model["basis_records"];q=I[:3]
    def blend(arr):
        vals=sc.uv(arr)
        return vals[0]+sum(q[k]/BASIS_A*(vals[k+1]-vals[0]) for k in range(3))
    names=("zero","a","b","c")
    B=[1000*math.hypot(*[abs(blend([records[n]["probe_B_rms_T"][k][j] for n in names])) for j in (0,1)]) for k in range(72)]
    V=[blend([records[n]["terminal_voltage_rms_V_per_m"][j] for n in names]) for j in range(7)]
    main=[20000*complex(math.cos(a),math.sin(a)) for a in (0,-2*math.pi/3,2*math.pi/3)]
    P=sum((v*i.conjugate()).real for v,i in zip(V,main+I))
    return B,P

def summary(root,model,out):
    rows=[]
    for name,c in CASES.items():
        actual=read(root/name,direct_job(model,name));I=sc.uv(actual["currents_rms_A"]);V=sc.uv(actual["loop_conductor_voltage_rms_V_per_m"])
        B,P=prediction(model,solve(model,LENGTH_M,c["shell_links_microohm"],c["return_links_microohm"]))
        target=actual["external_samples_mT"];field=max(abs(x-y) for x,y in zip(B,target))/max(target)
        loss=abs(P/actual["losses_W_per_m"]["total"]-1)
        assert field<.005 and loss<.005
        r=[sum(v[k] for v in c["shell_links_microohm"])*1e-6 for k in range(3)]
        rg=c["return_links_microohm"];opened=None in rg
        drops=[LENGTH_M*V[k]+r[k]*I[k] for k in range(3)]
        if opened:
            assert abs(I[3])<.05
            residual=[v-drops[2] for v in drops[:2]]
        else:residual=[v-LENGTH_M*V[3]-sum(rg)*1e-6*I[3] for v in drops]
        relative=sc.vnorm(residual)/max(1,LENGTH_M*sc.vnorm(sc.uv(model["source_loop_voltage_V_per_m"])))
        link=sum(r[k]*abs(I[k])**2 for k in range(3))+(0 if opened else sum(rg)*1e-6*abs(I[3])**2)
        closure=LENGTH_M*sum((v*i.conjugate()).real for v,i in zip(V,I))+link
        assert relative<.001 and abs(closure)<.005*max(1,link,LENGTH_M*actual["losses_W_per_m"]["total"])
        rows.append({"case":name,**c,"actual":actual,"field_error_over_peak":field,"section_loss_error":loss,
            "loop_residual_relative":relative,"link_loss_W":link,"power_residual_W":closure})
    data={"schema":"ipb-metallic-return-study-v1","length_m":LENGTH_M,"return_path":RETURN,"model":model,"cases":rows,
        "limitations":["explicit metallic copper conductor in air, no conductive soil or station grid",
        "open end means absent connection; no extra longitudinal return current in the one-point case",
        "geometry/resistances hypothetical; fixed temperatures; 2D field away from terminals"]}
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",data)
    lines=["# Metallic return path pilot","",
           "100 m, 20 kA RMS, 50 Hz; explicit Cu round conductor at (0,-2200) mm, radius 25 mm, 75 C.",
           "Agrawal §31.2.2 and §31.3 describe single-point grounding and a separate ground bus.",
           "This is a hypothetical metallic return path, not a station grounding grid or an earth-fault calculation.","",
           "| Case | Return current A RMS | Max shell current kA | Bmax 3 m uT | Return loss W/m | End links kW | Field error / peak % |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        a=row["actual"];I=sc.uv(a["currents_rms_A"])
        lines.append(f"| {row['case']} | {abs(I[3]):.6g} | {max(map(abs,I[:3]))/1000:.6g} | {max(a['external_samples_mT'][:24])*1000:.6g} | {a['losses_W_per_m']['return']:.6g} | {row['link_loss_W']/1000:.6g} | {row['field_error_over_peak']*100:.6g} |")
    lines+=["",f"Ideal shared four-conductor reference current error: {model['ideal_current_relative_error']*100:.6g}%.",
        f"Floating shells with open return reference current error: {model['floating_current_relative_error']*100:.6g}%.",
        "No ground potential rise, touch/step voltage, ground fault, soil current, or thermal qualification is predicted."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("prepare-basis","identify","prepare-case","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path);p.add_argument("--model",type=Path);p.add_argument("--case",choices=CASES)
    a=p.parse_args()
    if a.task=="prepare-basis":
        for n in BASIS:
            folder=a.root/n;folder.mkdir(parents=True,exist_ok=True);gs.dump(folder/"job.json",basis_job(n))
    elif a.task=="identify":prepare_model(a.root,a.out)
    elif a.task=="prepare-case":
        a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",direct_job(gs.read(a.model),a.case))
    else:summary(a.root,gs.read(a.model),a.out)
