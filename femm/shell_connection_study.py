#!/usr/bin/env python3
"""Reduced FEMM field/circuit coupling for floating, end-bonded IPB shells.

Three separate solid circuits at fixed main excitation. A zero-net-shell-current
solution and two independent balanced shell excitations identify a 2x2 complex
loop impedance per metre. A separate bonded solve is the R=0 oracle.
Finite end resistances are tested by *fresh* field solves with the computed
current phasors. All voltages/currents in this module are RMS.
"""
import argparse
import copy
import itertools
import math
from pathlib import Path
import subprocess
import sys
import geometry_study as gs

LENGTH_M=100.0
BASIS_A=10000.0
RESISTANCES_MOHM=(0,1,10,100,1000)
BASIS=("isolated","basis_a","basis_b","bonded")
CASE_PREFIX="r"
PHASES="ABC"

def cpack(z):return {"re":z.real,"im":z.imag}
def cunpack(p):return complex(p["re"],p["im"])
def cv(v):return [cpack(z) for z in v]
def uv(v):return [cunpack(z) for z in v]
def vnorm(v):return math.sqrt(sum(abs(z)**2 for z in v))
def loops(v):return [v[0]-v[2],v[1]-v[2]]
def full(q):return [q[0],q[1],-q[0]-q[1]]
def mm(a,b):return [sum(x*y for x,y in zip(row,b)) for row in a]
def subtract(a,b):return [x-y for x,y in zip(a,b)]

def job_for(mode,currents=None):
    j=gs.make_job("four_angles","row","isolated",2)
    j["electrical"]["mode"]=mode
    if mode=="prescribed_shells":
        assert currents is not None and abs(sum(currents))<1e-6
        j["electrical"]["shell_phasors_rms_A"]=cv(currents)
    j["require_circuit_diagnostics"]=True
    return j

def basis_job(name):
    if name in ("isolated","bonded"):return job_for(name)
    q=[BASIS_A+0j,0j] if name=="basis_a" else [0j,BASIS_A+0j]
    return job_for("prescribed_shells",full(q))

def read_case(folder,expected):
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    result=gs.read(folder/"ipb_result.json")
    assert result["job"]==expected,f"Unexpected job {folder}"
    p=result["result"];m=expected["electrical"]["mode"]
    rows={r["region"]+r["phase"]:r for r in p["regions"]}
    assert len(rows)==6 and len(p["forces"])==6
    areas=gs.metal_areas(expected["geometry"])
    for r in rows.values():
        assert abs(r["area_mm2"]/areas[r["region"]]-1)<.002
    shell=[complex(rows["shell"+ph]["I_re_peak_A"],rows["shell"+ph]["I_im_peak_A"])/math.sqrt(2) for ph in PHASES]
    assert abs(sum(shell))<.15,"Shell current balance"
    circ={c["circuit"]:c for c in p["circuits"]}
    def currents(name):
        c=circ[name]
        return complex(c["I_re_peak_A"],c["I_im_peak_A"])/math.sqrt(2)
    def voltage(name):
        c=circ[name]
        return complex(c["V_re_V"],c["V_im_V"])/math.sqrt(2)
    prefix="prescribed" if m=="prescribed_shells" else "isolated"
    names=["bonded_shells"] if m=="bonded" else [f"{prefix}_shell_{i}" for i in range(1,4)]
    v=[voltage(n) for n in names]
    if m!="bonded":
        assert max(abs(currents(n)-z) for n,z in zip(names,shell))<.15
    # Real power of all terminal circuits must reproduce the Joule integral
    # for a 1 m section. This guards the voltage sign and peak/RMS convention.
    source_power=sum((voltage(n)*currents(n).conjugate()).real for n in names+[f"phase_{i}" for i in range(1,4)])
    loss={k:sum(r["P_W_per_m"] for r in rows.values() if r["region"]==k) for k in ("main","shell")}
    loss["total"]=loss["main"]+loss["shell"]
    assert abs(source_power-loss["total"])<=max(.05,.005*loss["total"]),f"Real power mismatch {folder}: {source_power} != {loss['total']}"
    samples,mesh=gs.raw_probes(folder,expected)
    return {"job":expected,"shell_current_rms_A":cv(shell),"shell_voltage_rms_V_per_m":cv(v),
            "losses_W_per_m":loss,"circuit_real_power_W_per_m":source_power,
            "external_samples_mT":samples,"Bmax_3m_mT":max(samples[:24]),
            "Bmax_4m_mT":max(samples[24:48]),"Bmax_5m_mT":max(samples[48:]),"mesh":mesh,"forces":p["forces"]}

def identify(v0,va,vb):
    d0=loops(v0)
    a=[z/BASIS_A for z in subtract(loops(va),d0)]
    b=[z/BASIS_A for z in subtract(loops(vb),d0)]
    Z=[[a[0],b[0]],[a[1],b[1]]]
    scale=max(abs(z) for row in Z for z in row)
    assert scale>0
    # Reciprocity of the projected passive impedance, independent of reference.
    reciprocity=abs(Z[0][1]-Z[1][0])/scale
    assert reciprocity<.005,f"Loop reciprocity residual {reciprocity}"
    # Positive Hermitian real part is required for dissipative loads.
    a,b=Z[0][0].real,Z[1][1].real
    c=(Z[0][1]+Z[1][0].conjugate())/2
    assert a>0 and b>0 and a*b>abs(c)**2,"Non-passive identified loop impedance"
    return d0,Z,reciprocity

def solve(d0,Z,R_ohm,length=LENGTH_M):
    """R is total end-branch resistance per shell (sum of its two end links).
    The two floating common nodes are distinct, with no ground return.
    L*loop(V) + R*loop(I)=0 and I_C=-I_A-I_B.
    The projected resistance matrix is R*[[2,1],[1,2]].
    """
    assert R_ohm>=0 and length>0
    a=length*Z[0][0]+2*R_ohm;b=length*Z[0][1]+R_ohm
    c=length*Z[1][0]+R_ohm;d=length*Z[1][1]+2*R_ohm
    f,g=-length*d0[0],-length*d0[1];det=a*d-b*c
    assert abs(det)>1e-30
    return full([(f*d-b*g)/det,(a*g-f*c)/det])

def identify_files(root,out):
    records={n:read_case(root/n,basis_job(n)) for n in BASIS}
    v0,va,vb=[uv(records[n]["shell_voltage_rms_V_per_m"]) for n in ("isolated","basis_a","basis_b")]
    d0,Z,recip=identify(v0,va,vb)
    bonded=uv(records["bonded"]["shell_current_rms_A"])
    predicted=solve(d0,Z,0)
    discrepancy=vnorm(subtract(predicted,bonded))/max(1,vnorm(bonded))
    assert discrepancy<.005,f"R=0 does not reproduce bonded current: {discrepancy}"
    out.mkdir(parents=True,exist_ok=True)
    data={"schema":"ipb-shell-loop-impedance-v1","length_m":LENGTH_M,"basis_A_rms":BASIS_A,
          "source_loop_voltage_V_per_m":cv(d0),"loop_impedance_ohm_per_m":[cv(row) for row in Z],
          "reciprocity_residual":recip,"bonded_current_relative_error":discrepancy,
          "basis_records":records,"settings":[{"case":f"r{r}","resistance_mohm_per_shell":r,
            "shell_phasors_rms_A":cv(solve(d0,Z,r/1000))} for r in RESISTANCES_MOHM]}
    gs.dump(out/"identification.json",data)
    print("Loop impedance identified; R=0 current relative residual:",discrepancy,flush=True)

def model_job(model,r):
    assert r in RESISTANCES_MOHM
    d0=uv(model["source_loop_voltage_V_per_m"]);Z=[uv(row) for row in model["loop_impedance_ohm_per_m"]]
    return job_for("prescribed_shells",solve(d0,Z,r/1000))

def compare_case(model,r,folder):
    record=read_case(folder,model_job(model,r))
    I=uv(record["shell_current_rms_A"]);V=uv(record["shell_voltage_rms_V_per_m"])
    R=r/1000;L=model["length_m"]
    assert L==LENGTH_M
    loop_v=loops(V);loop_r=loops([R*z for z in I])
    residual=[L*v+w for v,w in zip(loop_v,loop_r)]
    source_scale=max(1,L*vnorm(uv(model["source_loop_voltage_V_per_m"])))
    relative=vnorm(residual)/source_scale
    assert relative<.001,f"Direct FEMM + end resistance loop residual {relative}"
    end_loss=R*sum(abs(z)**2 for z in I)
    # Shell longitudinal terminal real power is supplied by the induced field
    # and dissipated in the end connections: P_shell_terminal + P_end = 0.
    closure=L*sum((v*z.conjugate()).real for v,z in zip(V,I))+end_loss
    scale=max(1,end_loss,L*record["losses_W_per_m"]["shell"])
    assert abs(closure)<.005*scale,f"End power closure {closure}"
    record.update(resistance_mohm_per_shell=r,loop_residual_V=cv(residual),
        loop_residual_relative=relative,end_losses_W=end_loss,
        end_power_balance_residual_W=closure,
        system_total_losses_W=L*record["losses_W_per_m"]["total"]+end_loss)
    return record

def summary(root,model,out):
    rows=[compare_case(model,r,root/f"r{r}") for r in RESISTANCES_MOHM]
    ideal=model["basis_records"]["bonded"];isolated=model["basis_records"]["isolated"]
    zero=rows[0]
    delta=max(abs(a-b) for a,b in zip(zero["external_samples_mT"],ideal["external_samples_mT"]))
    field_rel=delta/max(ideal["external_samples_mT"])
    loss_rel=abs(zero["losses_W_per_m"]["total"]/ideal["losses_W_per_m"]["total"]-1)
    assert field_rel<.02 and loss_rel<.005,"R=0 direct field differs from ideal bonded reference"
    # The high R case is not declared isolated; retain actual departure.
    high=rows[-1];high_current=vnorm(uv(high["shell_current_rms_A"]))/max(1,vnorm(uv(ideal["shell_current_rms_A"])))
    out.mkdir(parents=True,exist_ok=True)
    data={"schema":"ipb-end-resistance-study-v1","model":model,"cases":rows,
          "zero_R_field_relative_error":field_rel,"zero_R_loss_relative_error":loss_rel,
          "highest_R_current_fraction_of_ideal_bonded":high_current,
          "limitations":["synthetic 100 m uniform section; identical purely resistive branches at both ends",
             "R is total per shell, split equally between two end links",
             "no external ground return, no intermediate connections or longitudinal field variation",
             "2 mm metal mesh and 12 m finite domain; external-field convergence remains open",
             "not a measured contact resistance or thermal/mechanical qualification"]}
    gs.dump(out/"study.json",data)
    lines=["# Finite end resistance of IPB shells","",
           "Four-angle row geometry, 20 kA RMS balanced ABC, 50 Hz, uniform section length 100 m.",
           "Equal total branch resistance per shell; half at each end, common floating nodes, no ground return.",
           "These are synthetic resistance settings, not contact measurements. All finite cases are direct FEMM re-solves.","",
           "| R per shell mOhm | Max shell current kA RMS | Shell loss W/m | End loss kW | Bmax 3 m uT | Bmax 5 m uT | Loop residual % |",
           "|---:|---:|---:|---:|---:|---:|---:|"]
    for a in rows:
        lines.append(f"| {a['resistance_mohm_per_shell']} | {max(map(abs,uv(a['shell_current_rms_A'])))/1000:.6g} | {a['losses_W_per_m']['shell']:.6g} | {a['end_losses_W']/1000:.6g} | {a['Bmax_3m_mT']*1000:.6g} | {a['Bmax_5m_mT']*1000:.6g} | {100*a['loop_residual_relative']:.6g} |")
    lines+=["",f"Independent ideal bonded solution: Bmax 3m = {ideal['Bmax_3m_mT']*1000:.6g} uT.",
           f"Independent isolated solution: Bmax 3m = {isolated['Bmax_3m_mT']*1000:.6g} uT.",
           f"R=0: relative shell-current error = {100*model['bonded_current_relative_error']:.6g}%, external field error / max = {100*field_rel:.6g}%, total loss error = {100*loss_rel:.6g}%.",
           "The longitudinal impedance is per metre, not an arbitrary series resistance of the 2D section.",
           "Current and voltage balance, passivity, reciprocity and real power balance checked. No local end fields, grounding or intermediate bonds are modeled."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("task",choices=("prepare-basis","identify","prepare-case","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    p.add_argument("--model",type=Path);p.add_argument("--resistance-mohm",type=int,choices=RESISTANCES_MOHM)
    a=p.parse_args()
    if a.task=="prepare-basis":
        for name in BASIS:
            d=a.root/name;d.mkdir(parents=True,exist_ok=True);gs.dump(d/"job.json",basis_job(name))
    elif a.task=="identify":identify_files(a.root,a.out)
    else:
        model=gs.read(a.model)
        assert model["schema"]=="ipb-shell-loop-impedance-v1"
        if a.task=="prepare-case":
            a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",model_job(model,a.resistance_mohm))
        else:summary(a.root,model,a.out)
if __name__=="__main__":main()
