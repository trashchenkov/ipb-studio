#!/usr/bin/env python3
"""Six unequal floating end links; units: individual links in microohms.

All six resistances are independent inputs. Only their phase-wise sums
affect the longitudinal currents in this particular floating topology.
The power in each link is computed separately. No end-field model.
"""
import argparse
import math
from pathlib import Path
import shell_connection_study as sc
import shell_length_study as sl
import geometry_study as gs

LENGTH_RUN=47174125044
LENGTH_SHA="1dc2e89df61401c22efd2711d57e3792ed4204a5"
LENGTH_PATH=Path(__file__).resolve().parents[1]/"studies"/"shell-length"/f"run-{LENGTH_RUN}.json"
LENGTH_M=100
CONTACTS=("A_start","B_start","C_start","A_end","B_end","C_end")
CASES={
    "equal10":(10,10,10,10,10,10),
    "b_start50":(10,50,10,10,10,10),
    "b_start100":(10,100,10,10,10,10),
    "b_start200":(10,200,10,10,10,10),
    "b_start1000":(10,1000,10,10,10,10),
    "b_end200":(10,10,10,10,200,10),
    "a_start200":(200,10,10,10,10,10),
    "c_start200":(10,10,200,10,10,10)
}
SOURCE={
    "title":"EPRI, Nuclear Maintenance Applications Center: Isolated Phase Bus Maintenance Guide: Update to TR-112784",
    "report":"1015057",
    "year":2007,
    "url":"https://restservice.epri.com/publicdownload/000000000001015057/0/Product",
    "references":["Section 11.4.2, p. 11-16: micro-ohm joint measurements and deterioration trends",
                  "Table 11-1, p. 11-11: 200 microohm maintenance guideline for ground connections, not end-bond links"],
    "interpretation":"Microohm scale is literature-informed. All six-link resistance settings are synthetic; no OEM limit or measured end-link resistance is inferred."
}

def load_sources():
    base=sl.load_base()
    length=gs.read(LENGTH_PATH)
    p=length["provenance"]
    assert p["workflow_run_id"]==LENGTH_RUN and p["source_commit_sha"]==LENGTH_SHA
    assert length["schema"]=="ipb-shell-length-study-v1" and length["base_run_id"]==sl.BASE_RUN and length["base_commit_sha"]==sl.BASE_SHA
    response=length["response"]
    assert response["schema"]=="ipb-shell-linear-response-v1" and response["base_run_id"]==sl.BASE_RUN
    assert response["basis_A_rms"]==sc.BASIS_A
    for r in base["cases"]:
        sl.errors(sl.predict(base,response,base["model"]["length_m"],r["resistance_mohm_per_shell"]),r)
    for r in length["cases"]:
        sl.errors(sl.predict(base,response,r["length_m"],r["resistance_mohm_per_shell"]),r["actual"])
    return base,response

def resistance_values(values):
    if not isinstance(values,(tuple,list)) or len(values)!=6:
        raise ValueError("Expected six resistances (ABC start, ABC end)")
    if any(type(r) not in (int,float) or not math.isfinite(r) or r<0 for r in values):
        raise ValueError("Each link must have a finite nonnegative resistance")
    return [(values[k]+values[k+3])*1e-6 for k in range(3)]

def current_for(base,L,values):
    if type(L) not in (float,int) or not math.isfinite(L) or L<=0:
        raise ValueError("Positive physical length required")
    a,b,c=resistance_values(values)
    m=base["model"]
    Z=[sc.uv(row) for row in m["loop_impedance_ohm_per_m"]]
    # Add the projected end impedance per metre; then solve the R=0 equation.
    Z[0][0]+=(a+c)/L;Z[0][1]+=c/L
    Z[1][0]+=c/L;Z[1][1]+=(b+c)/L
    return sc.solve(sc.uv(m["source_loop_voltage_V_per_m"]),Z,0,L)

def powers(I,values):
    return [r*1e-6*abs(I[k%3])**2 for k,r in enumerate(values)]

def predict(base,response,L,values):
    R=resistance_values(values)
    I=current_for(base,L,values)
    basis=response["basis"];qa,qb=I[0]/sc.BASIS_A,I[1]/sc.BASIS_A
    def blend(arr):
        a,b,c=map(sc.cunpack,arr)
        return sl.interpolate(a,b,c,qa,qb)
    B=[]
    for k in range(72):
        bx,by=[blend([basis[n]["probe_B_rms_T"][k][j] for n in sl.NAMES]) for j in (0,1)]
        B.append(1000*math.hypot(abs(bx),abs(by)))
    V=[blend([basis[n]["terminal_voltage_rms_V_per_m"][i] for n in sl.NAMES]) for i in range(6)]
    main=[20000*complex(math.cos(a),math.sin(a)) for a in (0,-2*math.pi/3,2*math.pi/3)]
    P=sum((v*z.conjugate()).real for v,z in zip(V,main+I))
    links=powers(I,values);end=sum(links)
    res=sc.vnorm([L*v+w for v,w in zip(sc.loops(V[3:]),sc.loops([r*z for r,z in zip(R,I)]))])
    den=max(1,L*sc.vnorm(sc.uv(base["model"]["source_loop_voltage_V_per_m"])))
    assert res/den<.001
    assert P>=0 and all(math.isfinite(x) for x in B+links)
    return {"shell_current_rms_A":sc.cv(I),"external_samples_mT":B,
        "section_loss_W_per_m":P,"link_losses_W":links,"end_losses_W":end,
        "total_losses_W":L*P+end,"terminal_voltage_rms_V_per_m":sc.cv(V)}

def job_for(base,case):
    values=CASES[case]
    j=sc.job_for("prescribed_shells",current_for(base,LENGTH_M,values))
    j["shell_connection"]={"type":"floating_unequal_end_resistances",
        "physical_length_m":LENGTH_M,"contact_order":list(CONTACTS),
        "contact_resistances_microohm":list(values),"basis_run_id":sl.BASE_RUN,
        "response_run_id":LENGTH_RUN}
    return j

def validate_direct(base,response,folder,case):
    values=CASES[case];R=resistance_values(values);L=LENGTH_M
    actual=sc.read_case(folder,job_for(base,case))
    I=sc.uv(actual["shell_current_rms_A"]);V=sc.uv(actual["shell_voltage_rms_V_per_m"])
    link_losses=powers(I,values);end=sum(link_losses)
    scale=max(1,L*sc.vnorm(sc.uv(base["model"]["source_loop_voltage_V_per_m"])))
    residual=sc.vnorm([L*v+w for v,w in zip(sc.loops(V),sc.loops([r*z for r,z in zip(R,I)]))])/scale
    assert residual<.001
    closure=L*sum((v*z.conjugate()).real for v,z in zip(V,I))+end
    assert abs(closure)<.005*max(1,end,L*actual["losses_W_per_m"]["shell"])
    prediction=predict(base,response,L,values)
    comparison=sl.errors(prediction,actual)
    return {"case":case,"length_m":L,"contact_resistances_microohm":list(values),"actual":actual,
        "link_losses_W":link_losses,"end_losses_W":end,
        "total_losses_W":L*actual["losses_W_per_m"]["total"]+end,
        "loop_residual_relative":residual,"end_power_balance_residual_W":closure,"comparison":comparison}

def summarize(root,out,base,response):
    rows=[validate_direct(base,response,root/name,name) for name in CASES]
    # Same phase sums: moving the B resistance to the other end changes
    # local heat allocation but not the uniform-section fields/currents.
    a,b=[next(q for q in rows if q["case"]==n) for n in ("b_start200","b_end200")]
    assert sc.vnorm(sc.subtract(sc.uv(a["actual"]["shell_current_rms_A"]),sc.uv(b["actual"]["shell_current_rms_A"])))<.15
    assert max(abs(x-y) for x,y in zip(a["actual"]["external_samples_mT"],b["actual"]["external_samples_mT"]))<1e-6
    assert abs(a["end_losses_W"]-b["end_losses_W"])<1
    assert abs(a["link_losses_W"][1]-b["link_losses_W"][4])<1
    data={"schema":"ipb-unequal-end-resistance-study-v1","base_run_id":sl.BASE_RUN,
        "response_run_id":LENGTH_RUN,"response_commit_sha":LENGTH_SHA,
        "contact_order":list(CONTACTS),"length_m":LENGTH_M,"source":SOURCE,"cases":rows,
        "limitations":["same floating end nodes and uniform cross-section; no external ground return",
        "only phase-wise sums affect longitudinal currents, individual link losses depend on location",
        "fixed 20 kA RMS, 50 Hz and 105/95 C; no local end fields, contact temperature or thermal feedback",
        "research settings, not manufacturer resistance limits; finite-domain uncertainty remains"]}
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",data)
    lines=["# Unequal end-link resistance study","",
        "100 m, four-angle conductors, 20 kA RMS, 50 Hz. Six individual resistances in microohms (ABC start, ABC end).",
        "EPRI 1015057 (2007), section 11.4.2 and Table 11-1 motivate the microohm scale; 200 microohms is a ground-connection maintenance guideline, NOT an end-link criterion.",
        "All settings are hypothetical. Local temperatures cannot be inferred from these losses without a thermal model.","",
        "| Case | Max shell current kA | Bmax at 3 m uT | End losses kW | Max single-link loss kW | Total loss kW | Field error / peak % |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        a=r["actual"]
        lines.append(f"| {r['case']} | {max(map(abs,sc.uv(a['shell_current_rms_A'])))/1000:.6g} | {a['Bmax_3m_mT']*1000:.6g} | {r['end_losses_W']/1000:.6g} | {max(r['link_losses_W'])/1000:.6g} | {r['total_losses_W']/1000:.6g} | {r['comparison']['field_error_over_peak']*100:.6g} |")
    lines+=["","Independent direct FEMM solutions verify 72 field probes, total distributed loss, loop voltage and power closure.",
        "B-start200 versus B-end200: currents, fields and total losses agree; the local link losses exchange ends.",
        "No ground return, longitudinal variation, 3D end fields, thermal qualification or manufacturer limit is claimed."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--case",choices=CASES);p.add_argument("--out",type=Path)
    a=p.parse_args();base,response=load_sources()
    if a.task=="prepare":
        a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",job_for(base,a.case))
    else:summarize(a.root,a.out,base,response)
