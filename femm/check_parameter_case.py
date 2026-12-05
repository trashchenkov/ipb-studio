#!/usr/bin/env python3
"""Verify real FEMM parameter-regression results; not mesh/physical validation."""
import argparse
import json
import math
from pathlib import Path
from geometry_study import metal_areas

HERE=Path(__file__).resolve().parent
CASES=HERE/"parameter_cases"

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def check(folder, name):
    requested=read(CASES/(name+".json"))
    result=read(folder/"ipb_result.json")
    job=result["job"]
    coupled="thermal" in requested
    if coupled:
        assert result["requested_job"]==requested, "Requested job mismatch"
        meta=result["result"]["thermal"]
        assert meta["converged"] is True
        assert meta["max_temperature_residual_C"]<=requested["thermal"]["temperature_tolerance_C"]
        assert meta["max_loss_relative_change"]<=requested["thermal"]["loss_relative_tolerance"]
        assert meta["max_energy_residual_W_per_m"]<1e-5
        iterations=meta["iterations"]
        assert iterations>=2
    else:
        assert job==requested, "Wrong solved job"
        iterations=1
    areas=metal_areas(job["geometry"])
    m=job["materials"]
    rows=result["result"]["regions"]
    assert {(r["phase"],r["region"]) for r in rows}=={(p,k) for p in "ABC" for k in ("main","shell")}
    current=job["electrical"]["phase_current_rms_A"]
    shell=[]
    max_area_error=0.
    max_phase_error=0.
    losses={}
    for r in rows:
        p,k=r["phase"],r["region"]
        actual=complex(r["I_re_peak_A"],r["I_im_peak_A"])/math.sqrt(2)
        area=r["area_mm2"]
        err=abs(area/areas[k]-1)
        max_area_error=max(max_area_error,err)
        # Arc polygon approximation; this is not a mesh convergence test.
        assert err<.003, (name,p,k,"metal area",err)
        if k=="main":
            angle=math.radians((0,-120,120)["ABC".index(p)])
            target=current*complex(math.cos(angle),math.sin(angle))
            max_phase_error=max(max_phase_error,abs(actual-target)/current)
            assert abs(actual-target)/current<.01
        else:
            shell.append(actual)
        temp=m.get("phase_temperatures_C",{}).get(p,m)["conductor_C" if k=="main" else "shell_C"]
        rho=m["rho20_ohm_m"]*(1+m["alpha_per_K"]*(temp-20))
        floor=abs(actual)**2*rho/(area*1e-6)
        power=r["P_W_per_m"]
        assert math.isfinite(power) and power>=0 and power+max(.01,.005*floor)>=floor, (name,p,k,"Joule lower bound")
        losses[p+"/"+k]=power
    closure=(abs(sum(shell)) if job["electrical"]["mode"]=="bonded" else max(map(abs,shell)))/current
    assert closure<.01, (name,"shell current",closure)
    field=result["field"]
    assert field["nx"]==121 and field["ny"]==61
    assert all(math.isfinite(v) and v>=0 for v in field["values"])
    assert len(field["values"])==121*61
    x0,y0,x1,y1=field["bounds_m"]
    assert max(math.hypot(x,y) for x in (x0,x1) for y in (y0,y1))*1000<job["solver"]["outer_radius_mm"]
    assert max(field["values"])>0
    return dict(name=name,iterations=iterations,losses=losses,total_loss_W_per_m=sum(losses.values()),
                field_peak_T=max(field["values"]),max_area_relative_error=max_area_error,
                max_phase_current_relative_error=max_phase_error,shell_closure_relative=closure)

def summarize(root):
    names=sorted(p.stem for p in CASES.glob("*.json"))
    results={name:check(root/("parameter-"+name),name) for name in names}
    a,b=[results[n] for n in ("small-bonded-5ka","small-bonded-10ka")]
    loss_error=max(abs(b["losses"][k]-4*v)/max(4*v,1.) for k,v in a["losses"].items())
    fa,fb=[read(root/("parameter-"+n)/"ipb_result.json")["field"] for n in ("small-bonded-5ka","small-bonded-10ka")]
    assert fa["bounds_m"]==fb["bounds_m"]
    field_error=max(abs(y-2*x) for x,y in zip(fa["values"],fb["values"]))/(2*max(fa["values"]))
    print("# Real FEMM parameter regression\n")
    print("| Case | FEMM solves | Loss W/m | Peak B T | Max area error % | Max phase current error % | Shell closure % |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for r in results.values():
        print("| {name} | {iterations} | {total_loss_W_per_m:.7g} | {field_peak_T:.7g} | {a:.5g} | {i:.5g} | {s:.5g} |".format(
            **r,a=100*r["max_area_relative_error"],i=100*r["max_phase_current_relative_error"],s=100*r["shell_closure_relative"]))
    print(f"\nCurrent doubled at fixed geometry/material: max regional I^2 loss error {100*loss_error:.6g}%; field scaling error {100*field_error:.6g}% of peak.")
    print("Single-mesh regression; no certification, CFD or thermal validation for arbitrary geometry.")
    assert loss_error<.01 and field_error<.01, "Current scaling failed"

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=["check","summarize"])
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--case")
    a=p.parse_args()
    if a.task=="check":
        print(json.dumps(check(a.root,a.case),indent=2))
    else:
        summarize(a.root)
