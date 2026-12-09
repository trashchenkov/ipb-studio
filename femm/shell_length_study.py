#!/usr/bin/env python3
"""Length-dependent floating end connections, using an archived FEMM basis.

B and circuit terminal voltages are complex linear responses. The vector RMS
magnitude and real power are formed only after complex superposition.
Independent direct FEMM solves check both the field and loss predictions.
"""
from __future__ import annotations
import argparse
import csv
import math
from pathlib import Path
import itertools
import subprocess
import sys
import geometry_study as gs
import shell_connection_study as sc

BASE_RUN=47163476667
BASE_SHA="1c8771b0c75f028ce563cbbc2abd432868035ebe"
BASE_PATH=Path(__file__).resolve().parents[1]/"studies"/"shell-connections"/f"run-{BASE_RUN}.json"
LENGTHS=(8,50,300)
RESISTANCES=(1,10)
CASES=tuple(itertools.product(LENGTHS,RESISTANCES))
FIELD_TOL=0.005
LOSS_TOL=0.005
NAMES=("isolated","basis_a","basis_b")

def load_base(path=BASE_PATH):
    a=gs.read(path)
    assert a["schema"]=="ipb-end-resistance-study-v1"
    p=a["provenance"]
    assert p["workflow_run_id"]==BASE_RUN and p["source_commit_sha"]==BASE_SHA
    m=a["model"]
    assert m["schema"]=="ipb-shell-loop-impedance-v1" and m["basis_A_rms"]==sc.BASIS_A
    assert m["bonded_current_relative_error"]<.005 and a["zero_R_field_relative_error"]<.02
    for name in NAMES:
        assert m["basis_records"][name]["job"]==sc.basis_job(name)
    return a

def key(L,R):
    return f"l{L}-r{R}"

def current_for(base,L,R):
    assert math.isfinite(L) and L>0 and math.isfinite(R) and R>=0
    m=base["model"];d=sc.uv(m["source_loop_voltage_V_per_m"])
    Z=[sc.uv(row) for row in m["loop_impedance_ohm_per_m"]]
    return sc.solve(d,Z,R/1000,L)

def job_for(base,L,R):
    assert (L,R) in CASES
    job=sc.job_for("prescribed_shells",current_for(base,L,R))
    job["shell_connection"]={"type":"floating_equal_end_resistances","physical_length_m":L,
        "end_resistance_mohm_per_shell":R,"basis_run_id":BASE_RUN}
    return job

def read_csv(path):
    with path.open(newline="",encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def raw_basis(folder,name,base):
    expected=sc.basis_job(name)
    r=sc.read_case(folder,expected)
    previous=base["model"]["basis_records"][name]
    assert sc.vnorm(sc.subtract(sc.uv(r["shell_voltage_rms_V_per_m"]),sc.uv(previous["shell_voltage_rms_V_per_m"])))<1e-7
    assert max(abs(x-y) for x,y in zip(r["external_samples_mT"],previous["external_samples_mT"]))<1e-7
    mode=expected["electrical"]["mode"]
    probe=read_csv(folder/f"external_{mode}.csv")
    assert len(probe)==72
    B=[]
    for q in probe:
        values=[complex(float(q[f"{k}_re_T"]),float(q[f"{k}_im_T"]))/math.sqrt(2) for k in ("Bx","By")]
        assert all(math.isfinite(z.real) and math.isfinite(z.imag) for z in values)
        B.append(sc.cv(values))
    volt=read_csv(folder/f"circuits_{mode}.csv")
    volt={q["circuit"]:complex(float(q["V_re_V"]),float(q["V_im_V"]))/math.sqrt(2) for q in volt}
    prefix="isolated" if mode=="isolated" else "prescribed"
    V=[volt[n] for n in [f"phase_{i}" for i in range(1,4)]+[f"{prefix}_shell_{i}" for i in range(1,4)]]
    return {"probe_B_rms_T":B,"terminal_voltage_rms_V_per_m":sc.cv(V)}

def interpolate(b0,ba,bb,qa,qb):
    return b0+qa*(ba-b0)+qb*(bb-b0)

def predict(base,response,L,R):
    I=current_for(base,L,R)
    basis=response["basis"]
    qa,qb=I[0]/sc.BASIS_A,I[1]/sc.BASIS_A
    names=NAMES
    def blend(values):
        x,y,z=[sc.cunpack(v) for v in values]
        return interpolate(x,y,z,qa,qb)
    B=[]
    for k in range(72):
        bx,by=[blend([basis[n]["probe_B_rms_T"][k][j] for n in names]) for j in (0,1)]
        B.append(1000*math.hypot(abs(bx),abs(by)))
    V=[blend([basis[n]["terminal_voltage_rms_V_per_m"][i] for n in names]) for i in range(6)]
    phase=[20000*complex(math.cos(a),math.sin(a)) for a in (0,-2*math.pi/3,2*math.pi/3)]
    P=sum((v*z.conjugate()).real for v,z in zip(V,phase+I))
    end=R/1000*sum(abs(z)**2 for z in I)
    assert P>=0 and all(math.isfinite(v) for v in B)
    residual=[L*v+w for v,w in zip(sc.loops(V[3:]),sc.loops([R/1000*z for z in I]))]
    scale=max(1,L*sc.vnorm(sc.uv(base["model"]["source_loop_voltage_V_per_m"])))
    assert sc.vnorm(residual)/scale<.001
    return {"shell_current_rms_A":sc.cv(I),"external_samples_mT":B,"section_loss_W_per_m":P,
            "end_losses_W":end,"total_losses_W":L*P+end,
            "terminal_voltage_rms_V_per_m":sc.cv(V)}

def errors(pred,actual):
    B=actual["external_samples_mT"]
    assert len(B)==72 and max(B)>0
    field=max(abs(x-y) for x,y in zip(pred["external_samples_mT"],B))/max(B)
    loss=abs(pred["section_loss_W_per_m"]/actual["losses_W_per_m"]["total"]-1)
    current=sc.vnorm(sc.subtract(sc.uv(pred["shell_current_rms_A"]),sc.uv(actual["shell_current_rms_A"])))/max(1,sc.vnorm(sc.uv(actual["shell_current_rms_A"])))
    assert field<FIELD_TOL,f"Field superposition error {field}"
    assert loss<LOSS_TOL,f"Loss superposition error {loss}"
    assert current<.005,f"Current prediction error {current}"
    return {"field_error_over_peak":field,"section_loss_relative_error":loss,"shell_current_relative_error":current}

def prepare_response(basis,out,base,source_metadata=None,repo=None):
    response={"schema":"ipb-shell-linear-response-v1","base_run_id":BASE_RUN,
              "base_commit_sha":BASE_SHA,"basis_A_rms":sc.BASIS_A,
              "basis":{n:raw_basis(basis/n,n,base) for n in NAMES}}
    if source_metadata is not None:
        from study_publication import upstream_provenance
        assert repo, "Explicit upstream metadata requires its repository"
        provenance=upstream_provenance(gs.read(source_metadata),repo,"shell-basis")
        selection=gs.read(source_metadata.with_name("artifact-selection.json"))
        assert selection["run_id"]==provenance["workflow_run_id"] and selection["run_attempt"]==provenance["workflow_run_attempt"]
        assert selection["source_commit_sha"]==provenance["source_commit_sha"]
        assert selection["artifacts"] and all(r.get("zip_verified") is not False for r in selection["artifacts"])
        response.update(initial_source_provenance=provenance,initial_artifact_selection=selection)
    # All five previous finite-R direct solves are independent of the basis.
    checks=[]
    for actual in base["cases"]:
        R=actual["resistance_mohm_per_shell"];L=base["model"]["length_m"]
        checks.append({"length_m":L,"resistance_mohm_per_shell":R,**errors(predict(base,response,L,R),actual)})
    response["archive_checks"]=checks
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"response.json",response)
    print("Complex field/voltage response reproduced all five archived direct FEMM cases.",flush=True)

def validate_direct(base,response,folder,L,R):
    r=sc.read_case(folder,job_for(base,L,R));I=sc.uv(r["shell_current_rms_A"]);V=sc.uv(r["shell_voltage_rms_V_per_m"])
    resistance=R/1000
    end=resistance*sum(abs(z)**2 for z in I)
    residual=sc.vnorm([L*v+w for v,w in zip(sc.loops(V),sc.loops([resistance*z for z in I]))])
    source_scale=max(1,L*sc.vnorm(sc.uv(base["model"]["source_loop_voltage_V_per_m"])))
    assert residual/source_scale<.001
    closure=L*sum((v*z.conjugate()).real for v,z in zip(V,I))+end
    assert abs(closure)<.005*max(1,end,L*r["losses_W_per_m"]["shell"])
    err=errors(predict(base,response,L,R),r)
    return {"case":key(L,R),"length_m":L,"resistance_mohm_per_shell":R,"actual":r,
            "end_losses_W":end,"total_losses_W":L*r["losses_W_per_m"]["total"]+end,
            "loop_residual_relative":residual/source_scale,"end_power_balance_residual_W":closure,
            "comparison":err}

def summary(root,response,out,base):
    assert response["schema"]=="ipb-shell-linear-response-v1" and response["base_run_id"]==BASE_RUN and response["base_commit_sha"]==BASE_SHA
    rows=[validate_direct(base,response,root/key(L,R),L,R) for L,R in CASES]
    data={"schema":"ipb-shell-length-study-v1","base_run_id":BASE_RUN,"base_commit_sha":BASE_SHA,
          "response":response,"cases":rows,
          "limitations":["fixed four-angle row geometry, 20 kA RMS, 50 Hz, 105/95 C, 2 mm metal mesh, 12 m outer boundary",
                         "L determines longitudinal circuit impedance and integrated losses, not the 2D mesh depth",
                         "short 8 m case tests algebraic coupling only; omitted end effects can be substantial",
                         "no ground return, end fields, intermediate links, thermal feedback or structural qualification"]}
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",data)
    source_label=response["initial_source_provenance"]["run_url"] if "initial_source_provenance" in response else str(BASE_RUN)
    lines=["# Physical length and end resistance of a uniform IPB section","",
        f"Scientific reference model: verified FEMM run {BASE_RUN}. RMS complex field and voltage response extracted from three basis solutions of {source_label}.",
        "The length L enters only the longitudinal circuit equations and total loss integration. FEMM remains a 1 m deep 2D section.",
        "The 8 m case is a mathematical sensitivity check, not a validated short physical duct; finite-length end effects are excluded.","",
        "| L m | R mOhm | Max shell current kA | Bmax at 3 m uT | End loss kW | Total loss kW | Field error / peak % | Section loss error % |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        a=row["actual"];e=row["comparison"]
        lines.append(f"| {row['length_m']} | {row['resistance_mohm_per_shell']} | {max(map(abs,sc.uv(a['shell_current_rms_A'])))/1000:.6g} | {a['Bmax_3m_mT']*1000:.6g} | {row['end_losses_W']/1000:.6g} | {row['total_losses_W']/1000:.6g} | {e['field_error_over_peak']*100:.6g} | {e['section_loss_relative_error']*100:.6g} |")
    lines+=["","All 72 probe magnitudes and total section Joule loss are checked against each direct FEMM solution, not interpolated from magnitudes.",
        "The real power of main and shell terminals equals distributed Joule loss; the end resistance loss is accounted separately.",
        "The existing uncertainty due to finite boundary and air mesh remains. Contact resistances and lengths are synthetic. No thermal steady state is implied."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("task",choices=("response","prepare","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    p.add_argument("--response",type=Path);p.add_argument("--length",type=int,choices=LENGTHS)
    p.add_argument("--resistance",type=int,choices=RESISTANCES)
    p.add_argument("--source-run-metadata",type=Path);p.add_argument("--repo")
    a=p.parse_args();base=load_base()
    if a.task=="response":prepare_response(a.root,a.out,base,a.source_run_metadata,a.repo)
    elif a.task=="prepare":
        a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",job_for(base,a.length,a.resistance))
    else:summary(a.root,gs.read(a.response),a.out,base)
if __name__=="__main__":main()
