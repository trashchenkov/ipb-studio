#!/usr/bin/env python3
"""Continuous shell and explicit metallic-return network.

The cross-section response has three independent loop currents relative to G.
Every station has three finite shell links, and an independent G link which
can be finite (including zero) or absent (None). Open links impose current
continuity in the continuous return conductor, not an arbitrary large R.
"""
import argparse
import math
from pathlib import Path
import geometry_study as gs
import shell_connection_study as sc
import shell_intermediate_study as si
import metallic_return_study as mr

BASE_RUN=47341099866
BASE_SHA="e7a9c803af8c0a93e25c9a93cc239ef492527205"
BASE_PATH=Path(__file__).resolve().parents[1]/"studies"/"metallic-return"/f"run-{BASE_RUN}.json"
CASES={
    "ends_only": {"lengths_m":[50,50],"shell_links_microohm":[[10,1000,10],[10,10,10],[10,10,10]],"return_links_microohm":[10,None,10]},
    "all_stations": {"lengths_m":[50,50],"shell_links_microohm":[[10,1000,10],[10,10,10],[10,10,10]],"return_links_microohm":[10,10,10]},
    "one_attachment": {"lengths_m":[50,50],"shell_links_microohm":[[10,1000,10],[10,10,10],[10,10,10]],"return_links_microohm":[None,10,None]},
    "off_center": {"lengths_m":[20,80],"shell_links_microohm":[[200,10,10],[10,10,10],[10,10,10]],"return_links_microohm":[0,1000,10]}
}

def inputs(L,R,G):
    if not isinstance(L,(list,tuple)) or not 1<=len(L)<=20 or any(type(l) not in (int,float) or not math.isfinite(l) or l<=0 for l in L):
        raise ValueError("Expected 1–20 positive section lengths")
    if not isinstance(R,(list,tuple)) or len(R)!=len(L)+1 or any(not isinstance(r,(list,tuple)) or len(r)!=3 or any(type(v) not in (float,int) or not math.isfinite(v) or v<0 for v in r) for r in R):
        raise ValueError("Expected three finite nonnegative shell links at each station")
    if not isinstance(G,(list,tuple)) or len(G)!=len(R) or any(g is not None and (type(g) not in (int,float) or not math.isfinite(g) or g<0) for g in G):
        raise ValueError("Each G link must be open or finite and nonnegative")

def transform(n,G):
    """q_s=(a_s,b_s,-a_s-b_s-g_s). g_s=I_G.
    g_s is constant between successive closed G attachments and zero
    outside their span. Columns are a basis satisfying every open-link
    constraint exactly, including the all-open and single-attachment cases.
    """
    closed=[k for k,g in enumerate(G) if g is not None]
    intervals=list(zip(closed,closed[1:]))
    m=2*n+len(intervals)
    T=[[0]*m for _ in range(3*n)]
    for s in range(n):
        T[3*s][2*s]=1;T[3*s+1][2*s+1]=1
        T[3*s+2][2*s]=-1;T[3*s+2][2*s+1]=-1
        for k,(a,b) in enumerate(intervals):
            if a<=s<b:T[3*s+2][2*n+k]=-1
    return T

def transpose(T):return [list(row) for row in zip(*T)]

def project(T,v):return sc.mm(transpose(T),v)

def matrix(model,L,R,G):
    return matrix_sections([model]*len(L),L,R,G)

def matrix_sections(models,L,R,G):
    """Assemble independently identified per-section loop responses."""
    inputs(L,R,G);n=len(L)
    if len(models)!=n:raise ValueError("Expected one loop response per section")
    W=[[[1e-6*((r[i] if i==j else 0)+(g or 0)) for j in range(3)] for i in range(3)] for r,g in zip(R,G)]
    A=[[0j]*(3*n) for _ in range(3*n)];b=[]
    for s,l in enumerate(L):
        model=models[s]
        Z=[sc.uv(row) for row in model["loop_impedance_ohm_per_m"]]
        d=sc.uv(model["source_loop_voltage_V_per_m"])
        for i in range(3):
            b.append(-l*d[i])
            for j in range(3):
                A[3*s+i][3*s+j]=l*Z[i][j]+W[s][i][j]+W[s+1][i][j]
                if s:A[3*s+i][3*(s-1)+j]=-W[s][i][j]
                if s<n-1:A[3*s+i][3*(s+1)+j]=-W[s+1][i][j]
    return A,b

def solve(model,L,R,G):
    return solve_sections([model]*len(L),L,R,G)

def solve_sections(models,L,R,G):
    A,b=matrix_sections(models,L,R,G);T=transform(len(L),G);tt=transpose(T)
    AT=[sc.mm(tt,col) for col in transpose(A)]  # columns of T^T A
    left=transpose(AT)
    reduced=[[sum(a*t for a,t in zip(row,col)) for col in tt] for row in left]
    rhs=project(T,b)
    x=si.gauss(reduced,rhs);q=sc.mm(T,x)
    res=project(T,sc.subtract(sc.mm(A,q),b))
    assert sc.vnorm(res)<1e-9*max(1,sc.vnorm(rhs))
    return [mr.qfull(q[3*s:3*s+3]) for s in range(len(L))]

def stations(I,R,G):
    zero=[0j]*4;n=len(I)
    J=[sc.subtract(I[k-1] if k else zero,I[k] if k<n else zero) for k in range(n+1)]
    resistances=[list(r)+[g] for r,g in zip(R,G)]
    U=[[0j if r is None else r*1e-6*j for r,j in zip(row,cur)] for row,cur in zip(resistances,J)]
    losses=[[0. if r is None else r*1e-6*abs(j)**2 for r,j in zip(row,cur)] for row,cur in zip(resistances,J)]
    return J,U,losses

def closure(model,L,R,G,I,V,metal):
    return closure_sections([model]*len(L),L,R,G,I,V,metal)

def closure_sections(models,L,R,G,I,V,metal):
    inputs(L,R,G)
    if len(models)!=len(L) or len(I)!=len(L) or len(V)!=len(L):
        raise ValueError("Expected one response, current and voltage per section")
    J,U,losses=stations(I,R,G)
    kcl=max(abs(sum(v)) for v in I+J)
    open_res=max([abs(J[k][3]) for k,g in enumerate(G) if g is None]+[0])
    # U_G=0 at open stations is only a placeholder, not a physical open
    # terminal voltage. Projection cancels that unobservable voltage exactly.
    residual=[]
    for s,l in enumerate(L):
        residual.extend(sc.subtract([l*z for z in mr.diff(V[s])],sc.subtract(mr.diff(U[s]),mr.diff(U[s+1]))))
    T=transform(len(L),G)
    ref=project(T,[l*z for l,model in zip(L,models)
                   for z in sc.uv(model["source_loop_voltage_V_per_m"])])
    kvl=sc.vnorm(project(T,residual))/max(1,sc.vnorm(ref))
    loss=sum(sum(row) for row in losses)
    power=sum(l*sum((v*i.conjugate()).real for v,i in zip(volts,cur)) for l,volts,cur in zip(L,V,I))
    assert kcl<.4 and open_res<.4 and kvl<.001
    assert abs(power+loss)<.005*max(1,metal,loss),"Global power imbalance"
    return {"station_currents_rms_A":[sc.cv(v) for v in J],"station_losses_W":losses,
        "station_link_voltage_rms_V":[[None if i==3 and G[k] is None else sc.cpack(v) for i,v in enumerate(row)] for k,row in enumerate(U)],
        "max_kcl_residual_A":kcl,"max_open_return_link_current_A":open_res,
        "projected_kvl_relative":kvl,"power_balance_residual_W":power+loss,
        "metal_losses_W":metal,"link_losses_W":loss,"total_losses_W":metal+loss}

def section(model,I):
    B,P=mr.prediction(model,I);records=model["basis_records"]
    names=("zero","a","b","c")
    def blend(arr):
        vals=sc.uv(arr)
        return vals[0]+sum(I[k]/model["basis_A_rms"]*(vals[k+1]-vals[0]) for k in range(3))
    V=[blend([records[n]["terminal_voltage_rms_V_per_m"][j] for n in names]) for j in range(7)]
    assert P>=0
    return {"currents_rms_A":sc.cv(I),"external_samples_mT":B,"section_loss_W_per_m":P,"terminal_voltage_rms_V_per_m":sc.cv(V)}

def predict(model,L,R,G):
    I=solve(model,L,R,G);sections=[section(model,i) for i in I]
    V=[sc.uv(s["terminal_voltage_rms_V_per_m"])[3:] for s in sections]
    metal=sum(l*s["section_loss_W_per_m"] for l,s in zip(L,sections))
    return {"lengths_m":list(L),"shell_links_microohm":[list(r) for r in R],"return_links_microohm":list(G),
            "sections":sections,**closure(model,L,R,G,I,V,metal)}

def load_source(path=BASE_PATH,source_metadata=None,repo=None):
    s=gs.read(path)
    assert s["schema"]=="ipb-metallic-return-study-v1" and s["return_path"]==mr.RETURN
    if source_metadata is None:
        assert s["provenance"]["workflow_run_id"]==BASE_RUN and s["provenance"]["source_commit_sha"]==BASE_SHA
    else:
        from study_publication import upstream_provenance
        assert repo, "Explicit upstream metadata requires its repository"
        p=upstream_provenance(gs.read(source_metadata),repo,"metallic-return")
        for key in ("workflow_run_id","workflow_run_attempt","source_commit_sha","created_at","run_url"):
            assert s["provenance"][key]==p[key], "Upstream archive and API metadata disagree"
    assert [a["case"] for a in s["cases"]]==list(mr.CASES)
    for a in s["cases"]:
        I=mr.solve(s["model"],s["length_m"],a["shell_links_microohm"],a["return_links_microohm"])
        b,p=mr.prediction(s["model"],I)
        assert max(abs(x-y) for x,y in zip(b,a["actual"]["external_samples_mT"]))/max(b)<.005
        assert abs(p/a["actual"]["losses_W_per_m"]["total"]-1)<.005
        assert sc.vnorm(sc.subtract(I,sc.uv(a["actual"]["currents_rms_A"])))<.005*max(1,sc.vnorm(I))
    return s

def job_for(model,name,k,source_run_id=BASE_RUN,source_run_attempt=None):
    c=CASES[name];L=c["lengths_m"];R=c["shell_links_microohm"];G=c["return_links_microohm"]
    I=solve(model,L,R,G)[k];j=mr.job_for("prescribed_return",I[:3])
    j["shell_connection"]={"type":"segmented_metallic_return","case":name,"section_index":k,
        "section_length_m":L[k],"source_run_id":source_run_id,**c}
    if source_run_attempt is not None:
        j["shell_connection"]["source_run_attempt"]=source_run_attempt
    return j

def summarize(root,out,source,source_metadata=None,repo=None):
    provenance=None
    if source_metadata is not None:
        from study_publication import upstream_provenance
        provenance=upstream_provenance(gs.read(source_metadata),repo,"metallic-return")
    source_run=provenance["workflow_run_id"] if provenance else BASE_RUN
    source_attempt=provenance["workflow_run_attempt"] if provenance else None
    model=source["model"];rows=[]
    for name,c in CASES.items():
        L=c["lengths_m"];R=c["shell_links_microohm"];G=c["return_links_microohm"]
        p=predict(model,L,R,G)
        direct=[mr.read(root/f"{name}-s{k}",job_for(model,name,k,source_run,source_attempt)) for k in range(len(L))]
        errors=[]
        for a,b in zip(p["sections"],direct):
            target=b["external_samples_mT"]
            field=max(abs(x-y) for x,y in zip(a["external_samples_mT"],target))/max(target)
            loss=abs(a["section_loss_W_per_m"]/b["losses_W_per_m"]["total"]-1)
            curr=sc.vnorm(sc.subtract(sc.uv(a["currents_rms_A"]),sc.uv(b["currents_rms_A"])))/max(1,sc.vnorm(sc.uv(b["currents_rms_A"])))
            assert max(field,loss,curr)<.005
            errors.append({"field_error_over_peak":field,"section_loss_relative_error":loss,"current_relative_error":curr})
        I=[sc.uv(r["currents_rms_A"]) for r in direct];V=[sc.uv(r["loop_conductor_voltage_rms_V_per_m"]) for r in direct]
        metal=sum(l*r["losses_W_per_m"]["total"] for l,r in zip(L,direct))
        network=closure(model,L,R,G,I,V,metal)
        assert abs(network["link_losses_W"]-p["link_losses_W"])<max(1,.005*p["link_losses_W"])
        rows.append({"case":name,**c,"direct_sections":direct,"comparison":errors,"network":network})
    s={"schema":"ipb-segmented-return-study-v1","source_run_id":BASE_RUN,"source_commit_sha":BASE_SHA,
       "return_path":mr.RETURN,"cases":rows,"limitations":["same uniform cross-section per segment, 20 kA RMS, 50 Hz",
        "continuous four metallic longitudinal branches; no earth conduction or external source",
        "open G attachments impose exact continuity; no voltage assigned to open terminal",
        "piecewise 2D fields away from stations, no 3D end fields or thermal qualification"]}
    if provenance is not None:
        s.update(source_run_id=source_run,source_run_attempt=source_attempt,source_commit_sha=provenance["source_commit_sha"],
                 source_provenance=provenance,source_study=source)
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",s)
    lines=["# Intermediate shell bonds with a continuous metallic return","",
        f"100 m, 20 kA RMS, explicit copper return from study {source_run}. All four schemes use two uniform sections.",
        "Open return attachment is an exact constraint. The same return conductor remains in the FEMM geometry.","",
        "| Case | IG section 1 A | IG section 2 A | Bmax 3m section 1 uT | Bmax 3m section 2 uT | Intermediate G link A | All links kW | Max field error / peak % |",
        "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        a,b=row["direct_sections"];p=row["network"]
        lines.append(f"| {row['case']} | {abs(sc.uv(a['currents_rms_A'])[3]):.6g} | {abs(sc.uv(b['currents_rms_A'])[3]):.6g} | {max(a['external_samples_mT'][:24])*1000:.6g} | {max(b['external_samples_mT'][:24])*1000:.6g} | {abs(sc.uv(p['station_currents_rms_A'][1])[3]):.6g} | {p['link_losses_W']/1000:.6g} | {max(e['field_error_over_peak'] for e in row['comparison'])*100:.6g} |")
    lines+=["","Eight direct FEMM section calculations and global projected KVL, open-link continuity, KCL and power closure verified.",
        "No conductive soil, station grid, ground fault, end-field or contact temperature is simulated."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--source",type=Path,default=BASE_PATH)
    p.add_argument("--case",choices=CASES);p.add_argument("--section",type=int,choices=(0,1));p.add_argument("--out",type=Path)
    p.add_argument("--source-run-metadata",type=Path);p.add_argument("--repo")
    a=p.parse_args();source=load_source(a.source,a.source_run_metadata,a.repo)
    if a.task=="prepare":
        kwargs={"source_run_id":source["provenance"]["workflow_run_id"],"source_run_attempt":source["provenance"]["workflow_run_attempt"]} if a.source_run_metadata else {}
        a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",job_for(source["model"],a.case,a.section,**kwargs))
    else:summarize(a.root,a.out,source,a.source_run_metadata,a.repo)
