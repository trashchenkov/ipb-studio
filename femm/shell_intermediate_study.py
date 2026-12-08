#!/usr/bin/env python3
"""Longitudinal sections with floating, resistive three-phase bonding stations.

Each shell is axially continuous. At a station, three independent resistive
links connect the shells to a local floating common node. There is no ground
return and no longitudinal connection between station common nodes. Each
section may use its own linear FEMM cross-section response.
"""
import argparse
import math
from pathlib import Path
import geometry_study as gs
import shell_connection_study as sc
import shell_length_study as sl
import shell_unequal_study as su

PRIOR_RUN=47335831401
PRIOR_SHA="b3cb8dcb067456d78a258acb81c56c385558fd8e"
PRIOR_PATH=Path(__file__).resolve().parents[1]/"studies"/"shell-unequal"/f"run-{PRIOR_RUN}.json"
CASES={
 "symmetric": {"lengths_m":[50,50],"links_microohm":[[10,10,10],[10,10,10],[10,10,10]]},
 "ideal_middle": {"lengths_m":[50,50],"links_microohm":[[10,1000,10],[0,0,0],[10,10,10]]},
 "finite_middle": {"lengths_m":[50,50],"links_microohm":[[10,1000,10],[1000,1000,1000],[10,10,10]]},
 "off_center": {"lengths_m":[20,80],"links_microohm":[[200,10,10],[10,10,10],[10,10,10]]}
}
DIRECT=[(name,i) for name in CASES for i in range(2)]

def parameters(lengths,links):
    if not isinstance(lengths,(tuple,list)) or not 1<=len(lengths)<=20 or any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in lengths):
        raise ValueError("Expected one to twenty positive section lengths")
    if not isinstance(links,(tuple,list)) or len(links)!=len(lengths)+1:
        raise ValueError("Expected n+1 three-link stations")
    for station in links:
        if not isinstance(station,(list,tuple)) or len(station)!=3 or any(type(r) not in (int,float) or not math.isfinite(r) or r<0 for r in station):
            raise ValueError("Three finite nonnegative microohm values per station")
    return len(lengths)

def projected(station):
    a,b,c=[r*1e-6 for r in station]
    return [[a+c,c],[c,b+c]]

def gauss(A,b):
    """Complex dense elimination with partial pivoting; at most 40 unknowns."""
    A=[list(row) for row in A];b=list(b);n=len(b)
    scale=max(abs(v) for row in A for v in row)
    assert scale>0
    for k in range(n):
        p=max(range(k,n),key=lambda i:abs(A[i][k]))
        assert abs(A[p][k])>1e-13*scale,"Singular circuit matrix"
        A[k],A[p]=A[p],A[k];b[k],b[p]=b[p],b[k]
        for i in range(k+1,n):
            f=A[i][k]/A[k][k]
            for j in range(k,n):A[i][j]-=f*A[k][j]
            b[i]-=f*b[k]
    x=[0j]*n
    for i in range(n-1,-1,-1):
        x[i]=(b[i]-sum(A[i][j]*x[j] for j in range(i+1,n)))/A[i][i]
    return x

def solve(base,lengths,links):
    return solve_sections([base]*len(lengths),lengths,links)

def solve_sections(bases,lengths,links):
    """Solve with independently identified per-metre responses per section."""
    n=parameters(lengths,links)
    if len(bases)!=n:raise ValueError("Expected one response per section")
    W=[projected(r) for r in links]
    A=[[0j for _ in range(2*n)] for _ in range(2*n)];b=[]
    for s,L in enumerate(lengths):
        model=bases[s]["model"]
        Z=[sc.uv(row) for row in model["loop_impedance_ohm_per_m"]]
        d=sc.uv(model["source_loop_voltage_V_per_m"])
        for i in range(2):
            b.append(-L*d[i])
            for j in range(2):
                A[2*s+i][2*s+j]=L*Z[i][j]+W[s][i][j]+W[s+1][i][j]
                if s>0:A[2*s+i][2*(s-1)+j]=-W[s][i][j]
                if s<n-1:A[2*s+i][2*(s+1)+j]=-W[s+1][i][j]
    x=gauss(A,b)
    assert sc.vnorm(sc.subtract(sc.mm(A,x),b))<1e-9*max(1,sc.vnorm(b))
    return [sc.full(x[2*s:2*s+2]) for s in range(n)]

def station_quantities(I,links):
    """j flows from each shell into its local common station node.
    j_k=I_(k-1)-I_k; absent axial branches at the ends have zero current.
    """
    n=len(I);zero=[0j]*3;J=[];voltage=[];losses=[]
    for k,r in enumerate(links):
        j=sc.subtract(I[k-1] if k else zero,I[k] if k<n else zero)
        u=[r[i]*1e-6*j[i] for i in range(3)]
        J.append(j);voltage.append(u);losses.append([r[i]*1e-6*abs(j[i])**2 for i in range(3)])
    return J,voltage,losses

def section_response(response,I):
    basis=response["basis"];a,b=I[0]/sc.BASIS_A,I[1]/sc.BASIS_A
    def blend(values):
        x,y,z=map(sc.cunpack,values)
        return sl.interpolate(x,y,z,a,b)
    B=[]
    for k in range(72):
        bx,by=[blend([basis[n]["probe_B_rms_T"][k][j] for n in sl.NAMES]) for j in (0,1)]
        B.append(1000*math.hypot(abs(bx),abs(by)))
    V=[blend([basis[n]["terminal_voltage_rms_V_per_m"][i] for n in sl.NAMES]) for i in range(6)]
    main=[20000*complex(math.cos(a),math.sin(a)) for a in (0,-2*math.pi/3,2*math.pi/3)]
    P=sum((v*z.conjugate()).real for v,z in zip(V,main+I))
    assert P>=0 and all(math.isfinite(x) for x in B)
    return {"shell_current_rms_A":sc.cv(I),"external_samples_mT":B,"section_loss_W_per_m":P,
            "terminal_voltage_rms_V_per_m":sc.cv(V)}

def closure(base,lengths,links,I,V,metal_loss):
    """KVL using actual section terminal voltage gradients, KCL and power."""
    return closure_sections([base]*len(lengths),lengths,links,I,V,metal_loss)

def closure_sections(bases,lengths,links,I,V,metal_loss):
    n=parameters(lengths,links)
    if len(bases)!=n or len(I)!=n or len(V)!=n:
        raise ValueError("Expected one response, current and voltage per section")
    J,U,P=station_quantities(I,links)
    max_kcl=max(abs(sum(x)) for x in I+J)
    residuals=[]
    for s,L in enumerate(lengths):
        # U_k is shell-to-floating-node voltage. Compare phase differences;
        # unknown station common-mode voltages cancel.
        delta=sc.subtract(sc.loops(U[s]),sc.loops(U[s+1]))
        kvl=sc.subtract([L*z for z in sc.loops(V[s])],delta)
        den=max(1,L*sc.vnorm(sc.uv(bases[s]["model"]["source_loop_voltage_V_per_m"])))
        residuals.append(sc.vnorm(kvl)/den)
    link=sum(sum(p) for p in P)
    shell_power=sum(L*sum((v*z.conjugate()).real for v,z in zip(vs,cur)) for L,vs,cur in zip(lengths,V,I))
    assert max_kcl<.3
    assert max(residuals)<.001
    assert abs(shell_power+link)<.005*max(1,link,metal_loss)
    return {"station_current_rms_A":[sc.cv(x) for x in J],"station_link_voltage_rms_V":[sc.cv(x) for x in U],
            "station_link_losses_W":P,"link_losses_W":link,"max_kcl_residual_A":max_kcl,
            "section_loop_residual_relative":residuals,"shell_power_balance_residual_W":shell_power+link,
            "metal_losses_W":metal_loss,"total_losses_W":metal_loss+link}

def predict(base,response,lengths,links):
    I=solve(base,lengths,links)
    sections=[section_response(response,v) for v in I]
    V=[sc.uv(r["terminal_voltage_rms_V_per_m"])[3:] for r in sections]
    total=sum(L*r["section_loss_W_per_m"] for L,r in zip(lengths,sections))
    return {"lengths_m":list(lengths),"links_microohm":[list(r) for r in links],"sections":sections,
            **closure(base,lengths,links,I,V,total)}

def job_for(base,name,i):
    c=CASES[name];L=c["lengths_m"];r=c["links_microohm"]
    j=sc.job_for("prescribed_shells",solve(base,L,r)[i])
    j["shell_connection"]={"type":"floating_intermediate_bonds","case":name,
        "section_index":i,"section_length_m":L[i],"lengths_m":L,"station_links_microohm":r,
        "basis_run_id":sl.BASE_RUN,"response_run_id":su.LENGTH_RUN}
    return j

def load_sources():
    base,response=su.load_sources()
    prior=gs.read(PRIOR_PATH)
    assert prior["schema"]=="ipb-unequal-end-resistance-study-v1"
    assert prior["provenance"]["workflow_run_id"]==PRIOR_RUN and prior["provenance"]["source_commit_sha"]==PRIOR_SHA
    for a in prior["cases"]:
        sl.errors(su.predict(base,response,a["length_m"],a["contact_resistances_microohm"]),a["actual"])
    return base,response,prior

def summarize(root,out,base,response,prior):
    rows=[]
    for name,c in CASES.items():
        L=c["lengths_m"];r=c["links_microohm"];pred=predict(base,response,L,r)
        direct=[sc.read_case(root/f"{name}-s{i}",job_for(base,name,i)) for i in range(len(L))]
        checks=[sl.errors(p,a) for p,a in zip(pred["sections"],direct)]
        I=[sc.uv(a["shell_current_rms_A"]) for a in direct]
        V=[sc.uv(a["shell_voltage_rms_V_per_m"]) for a in direct]
        total=sum(l*a["losses_W_per_m"]["total"] for l,a in zip(L,direct))
        check=closure(base,L,r,I,V,total)
        # The predicted station link currents and heat allocations agree with
        # the independently measured net section currents.
        for a,b in zip(check["station_current_rms_A"],pred["station_current_rms_A"]):
            assert sc.vnorm(sc.subtract(sc.uv(a),sc.uv(b)))<.3
        assert abs(check["link_losses_W"]-pred["link_losses_W"])<max(1,.005*pred["link_losses_W"])
        rows.append({"case":name,**c,"direct_sections":direct,"comparison":checks,"network":check})
    sym=next(a for a in rows if a["case"]=="symmetric")
    assert sc.vnorm(sc.uv(sym["network"]["station_current_rms_A"][1]))<.3
    reference=next(r for r in prior["cases"] if r["case"]=="b_start1000")
    no_middle=predict(base,response,[100],[[10,1000,10],[10,10,10]])
    sl.errors(no_middle["sections"][0],reference["actual"])
    data={"schema":"ipb-intermediate-bonds-study-v1","base_run_id":sl.BASE_RUN,
        "response_run_id":su.LENGTH_RUN,"response_commit_sha":su.LENGTH_SHA,
        "prior_unequal_run_id":PRIOR_RUN,"cases":rows,
        "no_middle_reference":{"source_case":"b_start1000","prediction":no_middle},
        "limitations":["uniform four-angle row cross section and fixed phase currents 20 kA RMS, 50 Hz, 105/95 C",
        "axially continuous shells; all station nodes floating, three resistive links each",
        "piecewise 2D field away from stations, no three-dimensional current spreading or end fields",
        "hypothetical resistances, no thermal feedback, ground return or mechanical qualification"]}
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",data)
    lines=["# Intermediate floating bonding stations","",
           "100 m uniform IPB, 20 kA RMS, same verified cross-section as run 47163476667.",
           "Eight independent direct FEMM cross-section solves. All station currents are computed by current continuity; KVL and power are checked using direct FEMM terminal voltages.",
           "Resistances in microohms are synthetic. Each section is a 2D approximation away from connection locations.","",
           "| Case | Lengths m | Max B at 3 m, section 1 uT | Section 2 uT | Max intermediate link current kA | Intermediate loss kW | All link losses kW | Max field error / peak % |",
           "|---|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        a,b=row["direct_sections"];p=row["network"]
        lines.append(f"| {row['case']} | {row['lengths_m']} | {a['Bmax_3m_mT']*1000:.6g} | {b['Bmax_3m_mT']*1000:.6g} | {max(map(abs,sc.uv(p['station_current_rms_A'][1])))/1000:.6g} | {sum(p['station_link_losses_W'][1])/1000:.6g} | {p['link_losses_W']/1000:.6g} | {100*max(v['field_error_over_peak'] for v in row['comparison']):.6g} |")
    lines+=["",f"No intermediate station, reference b_start1000: Bmax 3 m = {reference['actual']['Bmax_3m_mT']*1000:.6g} uT.",
        "The ideal midpoint may redistribute the shielding effectiveness along the duct; it need not reduce the worst field.",
        "No field value at a joint or thermal rating is inferred."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","summarize"));p.add_argument("--root",type=Path,required=True)
    p.add_argument("--case",choices=CASES);p.add_argument("--section",type=int,choices=(0,1));p.add_argument("--out",type=Path)
    a=p.parse_args();base,response,prior=load_sources()
    if a.task=="prepare":
        a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",job_for(base,a.case,a.section))
    else:summarize(a.root,a.out,base,response,prior)
