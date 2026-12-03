#!/usr/bin/env python3
"""Controlled harmonic AB fault-load study, not a switching transient.
20/100 kA are imposed RMS test currents, not calculated network fault levels.
All six cases use the same four-angle row geometry, material law and boundary.
"""
import argparse
import json
import math
from pathlib import Path
import force_study as fs
import geometry_study as gs

MODES=("bonded","isolated")
STATES=((20,2),(100,2),(100,1))
EXPECTED={(m,ka,h) for m in MODES for ka,h in STATES}
KEYS=fs.COMPONENTS
SCALE_FACTOR=25.0

def key(mode,ka,h):
    return f"ab-{mode}-{ka}ka-h{h}"

def job_for(mode,ka,h):
    assert (mode,ka,h) in EXPECTED
    j=fs.job_for("four_angles","row",mode,h)
    current=ka*1000
    j["electrical"].update(phase_current_rms_A=current,
        fault_phasors_rms_A=[{"re":current,"im":0},{"re":-current,"im":0},{"re":0,"im":0}])
    j["fault_case"]={"type":"harmonic_section","scenario":"controlled_AB",
        "section":"AB_periodic_ac","series":"ab_force_density_scaling",
        "note":"Imposed balanced two-phase AC currents. Not network-derived fault level, not a switching transient."}
    j["require_circuit_diagnostics"]=True
    return j

def prepare(root,mode,ka,h):
    root.mkdir(parents=True,exist_ok=True)
    gs.dump(root/"job.json",job_for(mode,ka,h))

def coefficients(r):
    return [r[k] for k in KEYS]

def magnitude(v):
    return math.sqrt(sum(x*x for x in v))

def sampled_peak(r):
    c=coefficients(r)
    d=(c[0],c[1],complex(c[2],c[3]),complex(c[4],c[5]))
    # 0.25 electrical degrees over one complete force period.
    return max(math.hypot(*fs.at_angle(d,math.pi*i/720)) for i in range(720))

def items_by_key(s,field):
    return {(r["phase"],r.get("profile") if field=="profiles" else r["region"]):r for r in s[field]}

def compare_vectors(old,new,factor,field):
    a,b=items_by_key(old,field),items_by_key(new,field)
    assert set(a)==set(b)
    rows=[]
    for k in sorted(a):
        x,y=coefficients(a[k]),coefficients(b[k])
        delta=magnitude([factor*u-v for u,v in zip(x,y)])
        rows.append({"phase":k[0],"element":k[1],"delta_N_per_m":delta,
                     "reference_coefficient_norm_N_per_m":magnitude(y)})
    peak=max(v["reference_coefficient_norm_N_per_m"] for v in rows)
    worst=max(v["delta_N_per_m"] for v in rows)
    return {"max_delta_N_per_m":worst,
            "normalized_by_max_reference_percent":100*worst/peak if peak>1e-12 else None,
            "individual":rows}

def compare_sectors(old,new,factor):
    a,b=items_by_key(old,"regions"),items_by_key(new,"regions")
    rows=[]
    for k in sorted(a):
        values=[]
        for component in ("radial","tangential"):
            # L1 of signed harmonic-coefficient differences over 72 sectors.
            # Normalize by the L1 reference magnitude, not a cancelling net load.
            x=[q[component] for q in a[k]["sectors"]]
            y=[q[component] for q in b[k]["sectors"]]
            error=sum(magnitude([factor*u-v for u,v in zip(p,q)]) for p,q in zip(x,y))
            scale=sum(magnitude(q) for q in y)
            values.append({"component":component,"delta_L1_N_per_m":error,
                           "reference_L1_N_per_m":scale,
                           "relative_percent":100*error/scale if scale>1e-12 else None})
        rows.append({"phase":k[0],"region":k[1],"components":values})
    return rows

def compare(old,new,factor,label):
    return {"comparison":label,"scale_factor":factor,
            "regions":compare_vectors(old,new,factor,"regions"),
            "profiles":compare_vectors(old,new,factor,"profiles"),
            "sectors":compare_sectors(old,new,factor)}

def summary(root,out):
    actual={}
    for f in root.rglob("force-study.json"):
        s=gs.read(f);j=s["job"];m=j["electrical"]["mode"];ka=j["electrical"]["phase_current_rms_A"]//1000;h=j["solver"]["mesh_mm"]
        k=(m,ka,h)
        assert k in EXPECTED and k not in actual and j==job_for(*k),f"Unexpected or duplicate job {f}"
        assert s["schema"]=="ipb-force-density-v1" and len(s["regions"])==6 and len(s["profiles"])==12
        for item in s["regions"]+s["profiles"]:
            assert set(item["validation"])==set(KEYS)
            assert all(0<=q["absolute_error_N_per_m"]<=q["tolerance_N_per_m"] for q in item["validation"].values())
        actual[k]=s
    assert set(actual)==EXPECTED,f"Missing {EXPECTED-set(actual)}"
    rows=[];comparisons=[]
    for m in MODES:
        for ka,h in STATES:
            s=actual[m,ka,h]
            region_rows=[{"phase":r["phase"],"region":r["region"],
                "mean_magnitude_N_per_m":math.hypot(r[KEYS[0]],r[KEYS[1]]),
                "sampled_peak_N_per_m":sampled_peak(r)} for r in s["regions"]]
            profile_rows=[{"phase":r["phase"],"profile":r["profile"],
                "mean_magnitude_N_per_m":math.hypot(r[KEYS[0]],r[KEYS[1]]),
                "sampled_peak_N_per_m":sampled_peak(r)} for r in s["profiles"]]
            rows.append({"case":key(m,ka,h),"mode":m,"current_kA_rms":ka,"mesh_mm":h,
                         "regions":region_rows,"profiles":profile_rows})
        scaling=compare(actual[m,20,2],actual[m,100,2],SCALE_FACTOR,"20 -> 100 kA at fixed mesh")
        refinement=compare(actual[m,100,2],actual[m,100,1],1,"metal mesh 2 -> 1 mm at 100 kA")
        for c in (scaling,refinement):
            c["mode"]=m
            comparisons.append(c)
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-ab-harmonic-force-study-v1","cases":rows,
        "comparisons":comparisons,"force_peak_sample_step_electrical_deg":.25,
        "limitations":["synthetic imposed currents, not calculated fault levels","no aperiodic component",
                       "fixed conductivity and temperature","finite outer boundary; air mesh not refined",
                       "sector integration, not local corner-peak convergence","not stress or withstand verification"]})
    lines=["# AB harmonic force-load study","",
        "Four-angle conductors, row, 50 Hz. Imposed RMS currents (I, -I, 0).",
        "The 20 and 100 kA values are a controlled scaling test, not a network short-circuit calculation.",
        "Fixed temperatures 105/95 C; outer radius 12 m; air mesh unchanged.",
        "Sampled peaks use 0.25 electrical degree steps, not a guaranteed continuous maximum.","",
        "| Mode | RMS kA | Metal mm | Max mean conductor N/m | Max mean shell N/m | Max mean profile N/m | Max sampled profile N/m |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        peak=lambda items,k:max(q[k] for q in items)
        main=[q for q in r["regions"] if q["region"]=="main"];shell=[q for q in r["regions"] if q["region"]=="shell"]
        lines.append(f"| {r['mode']} | {r['current_kA_rms']} | {r['mesh_mm']} | {peak(main,'mean_magnitude_N_per_m'):.6g} | {peak(shell,'mean_magnitude_N_per_m'):.6g} | {peak(r['profiles'],'mean_magnitude_N_per_m'):.6g} | {peak(r['profiles'],'sampled_peak_N_per_m'):.6g} |")
    lines+=["","## Scaling and mesh sensitivity","",
        "At fixed conductivity, permeability and mesh, the linear field problem predicts J and B proportional to current, and force proportional to current squared. The 20 -> 100 kA comparison therefore uses a factor of 25. Numerical discrepancies are reported, not silently suppressed.",
        "Vector discrepancies use Euclidean norms of the six force coefficients, normalized by the largest reference norm across regions/profiles. Sector discrepancies use sums of local coefficient norms; all separate values are retained in study.json.","",
        "| Mode | Change | Region max normalized delta % | Profile max normalized delta % | Worst sector L1 relative % |",
        "|---|---|---:|---:|---:|"]
    def fmt(v):return "n/a" if v is None else f"{v:.6g}"
    for c in comparisons:
        sectors=[v["relative_percent"] for row in c["sectors"] for v in row["components"] if v["relative_percent"] is not None]
        lines.append(f"| {c['mode']} | {c['comparison']} | {fmt(c['regions']['normalized_by_max_reference_percent'])} | {fmt(c['profiles']['normalized_by_max_reference_percent'])} | {fmt(max(sectors) if sectors else None)} |")
    lines+=["","The finite-domain and exterior-air sensitivity of the previous nominal study remains unresolved at the 1% screen. This is a separate diagnostic under fixed boundary conditions. No aperiodic current, heating during fault, structural stress or mechanical withstand is calculated."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--mode",choices=MODES);p.add_argument("--current-ka",type=int,choices=(20,100));p.add_argument("--mesh",type=int,choices=(1,2));p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":prepare(a.root,a.mode,a.current_ka,a.mesh)
    else:summary(a.root,a.out)
