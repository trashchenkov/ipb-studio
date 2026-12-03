#!/usr/bin/env python3
"""Agrawal Example 31.1 rated-current load extensions, not a transient.

Source: K. C. Agrawal, Industrial Power Engineering and Applications
Handbook (2001), Table 13.8, Example 31.1, sections 28.4.2, 32.3.5-6.
122 kA is the one-second short-time rating, not an inferred AB fault current.
113.46 kA is our derived two-conductor test setting, applying the approximate
93% test-current factor from section 32.3.5. No claim of formal type testing.
"""
import argparse
import itertools
import math
from pathlib import Path
import force_study as fs
import fault_force_study as ab
import geometry_study as gs

RATING_A=122000
AB_TEST_A=RATING_A*93//100
MESH_MM=2
SHAPES=("circular","four_angles")
MODES=("bonded","isolated")
REGIMES=("ab_test","abc_rating")
EXPECTED=set(itertools.product(SHAPES,MODES,REGIMES))
SOURCE={
    "author":"K. C. Agrawal",
    "title":"Industrial Power Engineering and Applications Handbook",
    "year":2001,
    "references":[
        {"location":"Table 13.8, p. 13/353 (PDF p. 372)","role":"Typical generator IPB short-time ratings; 500 MW example"},
        {"location":"Example 31.1, p. 31/945 (PDF p. 964)","role":"20 kA design current; 122 kA one-second short-time rating; continuous enclosure"},
        {"location":"Section 32.3.5, p. 32/957 (PDF p. 976)","role":"Two adjacent conductors, approximately 93% of the three-phase test current"},
        {"location":"Section 28.4.2, p. 28/869 (PDF p. 888); section 32.3.6, p. 32/957","role":"Separate consideration of first current peak and dynamic strength"}
    ],
    "rated_short_time_current_A":RATING_A,
    "rated_duration_s":1,
    "ab_test_factor":0.93,
    "derived_ab_test_current_A":AB_TEST_A
}

def key(shape,mode,regime):
    return f"{shape}-{mode}-{regime}"

def job_for(shape,mode,regime):
    assert (shape,mode,regime) in EXPECTED
    j=fs.job_for(shape,"row",mode,MESH_MM)
    if regime=="ab_test":
        current=AB_TEST_A
        phases=[{"re":current,"im":0},{"re":-current,"im":0},{"re":0,"im":0}]
    else:
        current=RATING_A
        phases=[{"re":current*math.cos(a),"im":current*math.sin(a)} for a in (0,-2*math.pi/3,2*math.pi/3)]
    j["electrical"].update(phase_current_rms_A=current,fault_phasors_rms_A=phases)
    j["fault_case"]={
        "type":"harmonic_section","scenario":regime,
        "section":"AB_periodic_ac" if regime=="ab_test" else "ABC_periodic_ac",
        "series":"agrawal_rated_harmonic_force",
        "note":"Prescribed symmetrical RMS phasors based on short-time rating; not a network fault calculation, time-domain withstand or a type test."
    }
    j["require_circuit_diagnostics"]=True
    j["reference_basis"]=SOURCE
    return j

def prepare(root,shape,mode,regime):
    root.mkdir(parents=True,exist_ok=True)
    gs.dump(root/"job.json",job_for(shape,mode,regime))

def stats(rows):
    return {
        "max_mean_N_per_m":max(math.hypot(r[fs.COMPONENTS[0]],r[fs.COMPONENTS[1]]) for r in rows),
        "max_sampled_instantaneous_N_per_m":max(ab.sampled_peak(r) for r in rows)
    } if rows else None

def summary(root,out):
    actual={}
    for f in root.rglob("force-study.json"):
        s=gs.read(f);job=s["job"];k=(job["geometry"].get("conductor_shape","circular"),job["electrical"]["mode"],job["fault_case"]["scenario"])
        assert k in EXPECTED and k not in actual and job==job_for(*k),f"Unexpected job {f}"
        assert s["schema"]=="ipb-force-density-v1" and len(s["regions"])==6 and len(s["profiles"])==(12 if k[0]=="four_angles" else 0)
        for item in s["regions"]+s["profiles"]:
            assert set(item["validation"])==set(fs.COMPONENTS)
            assert all(0<=q["absolute_error_N_per_m"]<=q["tolerance_N_per_m"] for q in item["validation"].values())
        actual[k]=s
    assert set(actual)==EXPECTED,f"Missing {EXPECTED-set(actual)}"
    rows=[]
    for shape,mode,regime in itertools.product(SHAPES,MODES,REGIMES):
        s=actual[shape,mode,regime]
        rows.append({"case":key(shape,mode,regime),"shape":shape,"mode":mode,"regime":regime,
            "current_A_rms":s["job"]["electrical"]["phase_current_rms_A"],
            "main":stats([r for r in s["regions"] if r["region"]=="main"]),
            "shell":stats([r for r in s["regions"] if r["region"]=="shell"]),
            "profiles":stats(s["profiles"])})
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-agrawal-rated-force-study-v1","source":SOURCE,"cases":rows,
        "mesh_mm":MESH_MM,"peak_sample_step_electrical_deg":.25,
        "limitations":["imposed AC currents, no network short-circuit calculation","no aperiodic component or transient heating",
        "fixed temperature; 12 m finite boundary and unresolved external-air sensitivity",
        "equal-area four-angle geometry is an author-defined variant, not a geometry specified by Agrawal",
        "not a mechanical stress or short-time withstand verification"]})
    lines=["# Agrawal-based prescribed harmonic load study","",
        "Source: K. C. Agrawal, Industrial Power Engineering and Applications Handbook (2001).",
        "Example 31.1 (p. 31/945) and Table 13.8 (p. 13/353): one-second rating 122 kA.",
        "AB prescribed current = 0.93 * 122 = 113.46 kA, derived using section 32.3.5 (p. 32/957).",
        "This uses the book's approximate test factor as a controlled input, not a calculated AB fault current.",
        "ABC prescribed balanced RMS phasors at 122 kA. Fixed 2 mm metal mesh, 50 Hz.",
        "Circular source-example geometry versus author-defined equal-area four-angle geometry, row arrangement.",
        "Maxima of resultant magnitude are sampled in 0.25 electrical degree increments; no switching transient.","",
        "| Shape | Shells | Regime | Current kA RMS | Max mean main N/m | Max sampled main N/m | Max sampled shell N/m | Max sampled profile N/m |",
        "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        pf=r["profiles"]
        lines.append(f"| {r['shape']} | {r['mode']} | {r['regime']} | {r['current_A_rms']/1000:g} | {r['main']['max_mean_N_per_m']:.6g} | {r['main']['max_sampled_instantaneous_N_per_m']:.6g} | {r['shell']['max_sampled_instantaneous_N_per_m']:.6g} | "+(f"{pf['max_sampled_instantaneous_N_per_m']:.6g}" if pf else "n/a")+" |")
    lines+=["","The 1 s rating supplies the current reference, not a simulated time interval. No actual short-time withstand, thermal or mechanical verification is implied.",
        "No global 1% accuracy claim: outer-boundary/air-mesh sensitivity remains open."]
    report="\n".join(lines)+"\n"
    (out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--shape",choices=SHAPES);p.add_argument("--mode",choices=MODES);p.add_argument("--regime",choices=REGIMES);p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":prepare(a.root,a.shape,a.mode,a.regime)
    else:summary(a.root,a.out)
