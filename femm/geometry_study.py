#!/usr/bin/env python3
"""Controlled 2 x 2 x 2 x 3 nominal harmonic IPB experiment.
All cases have equal metal area, current, temperatures and shell geometry.
This is a numerical study, not experimental validation or fault withstand.
"""
from __future__ import annotations
import argparse
import copy
import csv
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys

from geometry import four_angles, phase_centers

HERE=Path(__file__).resolve().parent
SHAPES=("circular","four_angles")
LAYOUTS=("row","triangle")
MODES=("bonded","isolated")
MESHES=(4,2,1)
RADII=(3000,4000,5000)
ANGLES=24
SCREEN_PERCENT=1.0  # engineering screening threshold, not certification


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def points():
    return [[round(r*math.cos(2*math.pi*k/ANGLES),9),round(r*math.sin(2*math.pi*k/ANGLES),9)]
            for r in RADII for k in range(ANGLES)]


def case_id(shape,layout,mode,h):
    return f"{shape}-{layout}-{mode}-h{h}"


def make_job(shape,layout,mode,h):
    assert shape in SHAPES and layout in LAYOUTS and mode in MODES and h in MESHES
    job=read(HERE/("example_job.json" if shape=="circular" else "four_angles_job.json"))
    g=job["geometry"]
    p=g["phase_pitch_mm"]
    if layout=="triangle":
        g["phase_centers_mm"]=[[-p/2,-p*math.sqrt(3)/6],[p/2,-p*math.sqrt(3)/6],[0,p*math.sqrt(3)/3]]
    job["electrical"]["mode"]=mode
    job["solver"].update(mesh_mm=h,external_probe_points_mm=points())
    assert "thermal" not in job and "fault_case" not in job
    return job


def metal_areas(g):
    r=g["shell_outer_diameter_mm"]/2
    wall=g["shell_wall_mm"]
    shell=math.pi*wall*(2*r-wall)
    if g.get("conductor_shape","circular")=="four_angles":
        _,main=four_angles(g,r-wall)
    else:
        t=g["conductor_wall_mm"]
        main=math.pi*t*(g["conductor_outer_diameter_mm"]-t)
    return {"main":main,"shell":shell}


def prepare(root,shape,layout,mode):
    for h in MESHES:
        folder=root/case_id(shape,layout,mode,h)
        folder.mkdir(parents=True,exist_ok=True)
        dump(folder/"job.json",make_job(shape,layout,mode,h))
        print(folder.name,flush=True)


def raw_probes(folder,job):
    mode=job["electrical"]["mode"]
    with (folder/f"external_{mode}.csv").open(newline="",encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    expected=job["solver"]["external_probe_points_mm"]
    assert len(rows)==len(expected)
    samples=[]
    for i,(row,(x,y)) in enumerate(zip(rows,expected)):
        assert int(row["index"])==i
        assert abs(float(row["x_mm"])-x)<1e-5 and abs(float(row["y_mm"])-y)<1e-5
        v=[float(row[k]) for k in ("Bx_re_T","Bx_im_T","By_re_T","By_im_T")]
        assert all(math.isfinite(z) for z in v)
        samples.append(math.sqrt(sum(z*z for z in v)/2)*1000)
    with (folder/f"mesh_{mode}.csv").open(newline="",encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==1
    mesh={k:int(rows[0][k]) for k in ("nodes","elements")}
    assert mesh["elements"]>0 and mesh["nodes"]>0
    return samples,mesh


def check_case(folder,shape,layout,mode,h,expected_job=None,case_name=None):
    # Recompute core result from raw CSV files and compare with archived JSON.
    subprocess.run([sys.executable,str(HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    result=read(folder/"ipb_result.json")
    job=make_job(shape,layout,mode,h) if expected_job is None else expected_job
    assert result["job"]==job, f"Unexpected job: {folder}"
    regions=result["result"]["regions"]
    forces=result["result"]["forces"]
    areas=metal_areas(job["geometry"])
    material=job["materials"]
    current=job["electrical"]["phase_current_rms_A"]
    max_area_error=0
    max_phase_error=0
    shell_currents=[]
    phase_rows=[]
    for row in regions:
        kind,phase=row["region"],row["phase"]
        actual=complex(row["I_re_peak_A"],row["I_im_peak_A"])/math.sqrt(2)
        area=row["area_mm2"]
        err=abs(area/areas[kind]-1)
        max_area_error=max(err,max_area_error)
        assert err<.002, f"Area error {folder.name} {kind} {phase}: {err}"
        if kind=="main":
            phi=math.radians((0,-120,120)["ABC".index(phase)])
            target=current*complex(math.cos(phi),math.sin(phi))
            max_phase_error=max(max_phase_error,abs(actual-target))
            assert abs(actual-target)<=max(10,.01*current)
        else:
            shell_currents.append(actual)
        temp=material["conductor_C" if kind=="main" else "shell_C"]
        rho=material["rho20_ohm_m"]*(1+material["alpha_per_K"]*(temp-20))
        floor=abs(actual)**2*rho/(area*1e-6)
        # For homogeneous material P >= rho |I_rms|²/S by Cauchy-Schwarz.
        assert row["P_W_per_m"]+max(.01,.005*floor)>=floor, f"Ohmic bound violated {folder.name} {kind} {phase}"
        phase_rows.append({"region":kind,"phase":phase,"I_rms_re_A":actual.real,"I_rms_im_A":actual.imag,
                           "I_rms_A":abs(actual),"loss_W_per_m":row["P_W_per_m"],"area_mm2":area,
                           "ohmic_lower_bound_W_per_m":floor})
    shell_error=abs(sum(shell_currents)) if mode=="bonded" else max(map(abs,shell_currents))
    assert shell_error<.02*current
    samples,mesh=raw_probes(folder,job)
    rings=[]
    for i,r in enumerate(RADII):
        a=samples[i*ANGLES:(i+1)*ANGLES]
        rings.append({"radius_m":r/1000,"min_mT":min(a),"max_mT":max(a),"mean_mT":sum(a)/len(a),
                      "rms_over_angles_mT":math.sqrt(sum(v*v for v in a)/len(a))})
    losses={k:sum(r["loss_W_per_m"] for r in phase_rows if r["region"]==k) for k in ("main","shell")}
    losses["total"]=losses["main"]+losses["shell"]
    # Compare both force methods on all six regions. Preserve signed components.
    force_delta=[]
    for f in forces:
        for axis in ("Fx","Fy"):
            for part in ("dc","2f_re","2f_im"):
                a=f[f"{axis}_{part}_N_per_m"]
                b=f[f"{axis}_wst_{part}_N_per_m"]
                assert math.isfinite(a) and math.isfinite(b)
                force_delta.append(abs(a-b))
    return {"case":case_name or case_id(shape,layout,mode,h),"shape":shape,"layout":layout,"mode":mode,"mesh_mm":h,
            "shell_mesh_max_mm":min(h,2),"mesh":mesh,"losses_W_per_m":losses,"regions":phase_rows,
            "shell_balance_residual_A":shell_error,"max_phase_current_error_A":max_phase_error,
            "max_relative_area_error":max_area_error,"external_rings":rings,"external_samples_mT":samples,
            "forces":forces,"max_force_method_difference_N_per_m":max(force_delta)}


def relative(a,b):
    return 100*(a-b)/abs(b) if abs(b)>1e-12 else None


def mesh_compare(a,b):
    region_deltas=[relative(x["loss_W_per_m"],y["loss_W_per_m"]) for x,y in zip(
        sorted(a["regions"],key=lambda r:(r["region"],r["phase"])),
        sorted(b["regions"],key=lambda r:(r["region"],r["phase"])))]
    ext=[{"radius_m":x["radius_m"],"delta_max_percent":relative(x["max_mT"],y["max_mT"]),
          "delta_rms_percent":relative(x["rms_over_angles_mT"],y["rms_over_angles_mT"])}
         for x,y in zip(a["external_rings"],b["external_rings"])]
    sample_delta=max(abs(x-y) for x,y in zip(a["external_samples_mT"],b["external_samples_mT"]))
    field_peak=max(b["external_samples_mT"])
    force={}
    for method in ("lorentz","wst"):
        stem="" if method=="lorentz" else "_wst"
        fa=sorted(a["forces"],key=lambda r:(r["region"],r["phase"]))
        fb=sorted(b["forces"],key=lambda r:(r["region"],r["phase"]))
        for part in ("dc","2f"):
            keys=[f"{axis}{stem}_{suffix}_N_per_m" for axis in ("Fx","Fy")
                  for suffix in (("dc",) if part=="dc" else ("2f_re","2f_im"))]
            diff=max(math.sqrt(sum((x[k]-y[k])**2 for k in keys)) for x,y in zip(fa,fb))
            scale=max(math.sqrt(sum(y[k]**2 for k in keys)) for y in fb)
            force[f"{method}_{part}"]={"max_region_delta_N_per_m":diff,
                                       "relative_to_max_reference_region_percent":100*diff/scale if scale>1e-9 else None}
    losses={k:relative(a["losses_W_per_m"][k],b["losses_W_per_m"][k]) for k in ("main","shell","total")}
    # A global comparison cannot establish convergence at corners; this screen is for integrated losses and external field only.
    valid=[abs(x) for x in [*losses.values(),*region_deltas] if x is not None]
    field_percent=100*sample_delta/field_peak if field_peak>1e-12 else None
    passes=bool(valid) and max(valid)<=SCREEN_PERCENT and field_percent is not None and field_percent<=SCREEN_PERCENT
    return {"case":a["case"],"reference":b["case"],"loss_delta_percent":losses,
            "max_region_loss_delta_percent":max(abs(v) for v in region_deltas if v is not None),
            "external_rings":ext,"max_sample_delta_mT":sample_delta,"external_delta_relative_to_max_reference_percent":field_percent,
            "forces":force,"loss_field_screen_pass":passes}


def summary(root,out):
    found={}
    for f in root.rglob("ipb_result.json"):
        key=f.parent.name
        assert key not in found,f"Duplicate result {key}"
        found[key]=f.parent
    expected={case_id(*x):x for x in itertools.product(SHAPES,LAYOUTS,MODES,MESHES)}
    assert set(found)==set(expected),f"Missing {sorted(set(expected)-set(found))}; unexpected {sorted(set(found)-set(expected))}"
    rows=[check_case(found[k],*x) for k,x in expected.items()]
    by_id={r["case"]:r for r in rows}
    comparisons=[]
    for shape,layout,mode in itertools.product(SHAPES,LAYOUTS,MODES):
        for h,ref in ((4,2),(2,1),(4,1)):
            comparisons.append(mesh_compare(by_id[case_id(shape,layout,mode,h)],by_id[case_id(shape,layout,mode,ref)]))
    # One-factor-at-a-time differences on finest mesh. No confounding shape/layout/shell changes.
    effects=[]
    for factor,levels,other in (("shape",SHAPES,itertools.product(LAYOUTS,MODES)),
                                ("layout",LAYOUTS,itertools.product(SHAPES,MODES)),
                                ("mode",MODES,itertools.product(SHAPES,LAYOUTS))):
        for x,y in other:
            def key(level):
                return case_id(*( (level,x,y,1) if factor=="shape" else (x,level,y,1) if factor=="layout" else (x,y,level,1) ))
            a,b=(by_id[key(level)] for level in levels)
            effects.append({"factor":factor,"from":a["case"],"to":b["case"],
                            "loss_change_percent":{k:relative(b["losses_W_per_m"][k],a["losses_W_per_m"][k]) for k in ("main","shell","total")},
                            "Bmax_3m_change_percent":relative(b["external_rings"][0]["max_mT"],a["external_rings"][0]["max_mT"]),
                            "Bmax_3m_from_mT":a["external_rings"][0]["max_mT"],"Bmax_3m_to_mT":b["external_rings"][0]["max_mT"]})
    out.mkdir(parents=True,exist_ok=True)
    dump(out/"study.json",{"schema":"ipb-nominal-geometry-study-v1","cases":rows,"mesh_comparisons":comparisons,
                           "one_factor_effects":effects,"screen_percent":SCREEN_PERCENT,
                           "probes_mm":points(),"boundary_radius_mm":12000,
                           "limitations":["fixed temperature; no thermal field","fixed outer boundary and air mesh","sharp angle corners; local force-density convergence not established","ideal shell connections","no experimental validation"]})
    lines=["# IPB: controlled geometry and mesh comparison","",
           "24 actual nominal harmonic FEMM solves, 20 kA RMS, 50 Hz, 105/95 °C.",
           "Equal metal area, circular enclosures, 12 m boundary. B values are RMS vector magnitude.",
           "Rings at 3/4/5 m use 24 direct FEMM samples each; maxima are sampled, not continuous.",
           "The 4 mm case uses a 2 mm shell mesh cap; air mesh and boundary were not refined.","",
           "| Shape | Layout | Shells | h mm | Elements | Main W/m | Shell W/m | Total W/m | Bmax 3m mT | Bmax 4m mT | Bmax 5m mT |",
           "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        l=r["losses_W_per_m"];b=r["external_rings"]
        lines.append(f"| {r['shape']} | {r['layout']} | {r['mode']} | {r['mesh_mm']} | {r['mesh']['elements']} | {l['main']:.3f} | {l['shell']:.3f} | {l['total']:.3f} | {b[0]['max_mT']:.6f} | {b[1]['max_mT']:.6f} | {b[2]['max_mT']:.6f} |")
    lines+=["","## Mesh refinement (2 mm vs 1 mm)","",
            "Screen: max integrated region loss change and maximum external-field point change normalized by the reference peak <= 1%. Not a certification or a force convergence criterion.","",
            "| Case | Total loss delta % | Worst region loss % | Field delta / peak % | Lorentz DC delta N/m | Lorentz 2f delta N/m | Screen |",
            "|---|---:|---:|---:|---:|---:|---|"]
    def f(v):
        return "n/a" if v is None else f"{v:.5g}"
    for c in comparisons:
        if not c["case"].endswith("-h2"):continue
        lines.append(f"| {c['case']} | {f(c['loss_delta_percent']['total'])} | {f(c['max_region_loss_delta_percent'])} | {f(c['external_delta_relative_to_max_reference_percent'])} | {f(c['forces']['lorentz_dc']['max_region_delta_N_per_m'])} | {f(c['forces']['lorentz_2f']['max_region_delta_N_per_m'])} | {'PASS' if c['loss_field_screen_pass'] else 'REVIEW'} |")
    lines+=["","## Controlled single-factor differences (h=1 mm)","",
            "| Factor | From | To | Total loss change % | Bmax 3m from mT | Bmax 3m to mT | Bmax change % |",
            "|---|---|---|---:|---:|---:|---:|"]
    for e in effects:
        lines.append(f"| {e['factor']} | {e['from']} | {e['to']} | {f(e['loss_change_percent']['total'])} | {f(e['Bmax_3m_from_mT'])} | {f(e['Bmax_3m_to_mT'])} | {f(e['Bmax_3m_change_percent'])} |")
    lines+=["","All individual phase currents, loss bounds, force components, force method differences and probe values are in study.json.",
            "Mesh convergence screening is not validation of the physical geometry or of local force density. Boundary convergence, corner resolution, actual profile data and thermal field remain open."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines),flush=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","summarize"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--shape",choices=SHAPES)
    p.add_argument("--layout",choices=LAYOUTS)
    p.add_argument("--mode",choices=MODES)
    p.add_argument("--out",type=Path,default=Path("geometry-report"))
    a=p.parse_args()
    if a.task=="prepare":prepare(a.root,a.shape,a.layout,a.mode)
    else:summary(a.root,a.out)

if __name__=="__main__":main()
