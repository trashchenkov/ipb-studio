#!/usr/bin/env python3
"""Element-wise Lorentz force for homogeneous nonmagnetic solid conductors.
J and B peak complex phasors; Jz in A/m², B in T; f in N/m³.
Raw FEMM data and independent block integrals are retained.
"""
from __future__ import annotations
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
import sys
from geometry import phase_centers
import geometry_study as gs

CASES=(("circular","row","bonded",4),("four_angles","row","bonded",4),
       ("four_angles","row","bonded",2),("four_angles","triangle","isolated",4))
COMPONENTS=("Fx_dc_N_per_m","Fy_dc_N_per_m","Fx_2f_re_N_per_m",
            "Fx_2f_im_N_per_m","Fy_2f_re_N_per_m","Fy_2f_im_N_per_m")
PROFILES=("NE","NW","SW","SE")
N_BINS=72
# Absolute floor handles near-zero net forces; relative scale uses sum of absolute
# elemental contributions, not a cancellation-prone resultant.
FORCE_ABS_TOL_N_M=.005
FORCE_L1_REL_TOL=.001

def density(j,bx,by):
    """Return (mean Fx, mean Fy, 2f complex Fx, 2f complex Fy)."""
    return (-.5*(j*by.conjugate()).real,.5*(j*bx.conjugate()).real,
            -.5*j*by,.5*j*bx)

def unpack_force(d):
    return (d[0],d[1],d[2].real,d[2].imag,d[3].real,d[3].imag)

def at_angle(d,theta):
    return (d[0]+(d[2]*complex(math.cos(2*theta),math.sin(2*theta))).real,
            d[1]+(d[3]*complex(math.cos(2*theta),math.sin(2*theta))).real)

def job_for(shape,layout,mode,h):
    job=gs.make_job(shape,layout,mode,h)
    # This is a separate force experiment, not another exterior-field study.
    del job["solver"]["external_probe_points_mm"]
    job["solver"]["force_density_export"]=True
    return job

def prepare(root,shape,layout,mode,h):
    assert (shape,layout,mode,h) in CASES
    root.mkdir(parents=True,exist_ok=True)
    gs.dump(root/"job.json",job_for(shape,layout,mode,h))

def accumulator():
    return {"count":0,"area_m2":0.0,"current":0j,"force":[0.0]*6,"l1":[0.0]*6}

def accumulate(a,area,j,d):
    a["count"]+=1;a["area_m2"]+=area;a["current"]+=area*j
    for i,f in enumerate(unpack_force(d)):
        a["force"][i]+=area*f;a["l1"][i]+=abs(area*f)

def validate_integral(a,ref,context,profile=False):
    expected_area=ref["area_m2"] if profile else ref["area_mm2"]*1e-6
    assert a["count"]>0 and abs(a["area_m2"]/expected_area-1)<.0001, f"Element area mismatch {context}"
    expected_current=complex(ref["I_re_peak_A"],ref["I_im_peak_A"])
    assert abs(a["current"]-expected_current)<=max(.02,abs(expected_current)*.0001), f"Current integral/units mismatch {context}: {a['current']} != {expected_current}"
    errors={}
    for i,k in enumerate(COMPONENTS):
        expected=ref[k]
        error=abs(a["force"][i]-expected)
        allowed=max(FORCE_ABS_TOL_N_M,FORCE_L1_REL_TOL*a["l1"][i])
        assert error<=allowed, f"Force integral mismatch {context} {k}: calculated {a['force'][i]} versus FEMM {expected}; error {error}; allowed {allowed}"
        errors[k]={"absolute_error_N_per_m":error,"tolerance_N_per_m":allowed}
    return errors

def pack(a):
    return {"elements":a["count"],"area_mm2":a["area_m2"]*1e6,
            "I_re_peak_A":a["current"].real,"I_im_peak_A":a["current"].imag,
            **dict(zip(COMPONENTS,a["force"]))}

def read_rows(path):
    with path.open(newline="",encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)

def plot_maps(rows,job,out):
    # Draw the actual element triangles, not interpolated samples.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import Normalize, TwoSlopeNorm
    import numpy as np
    g=job["geometry"];centers=phase_centers(g,g["shell_outer_diameter_mm"]/2)
    for field,title,diverging in (("mean","|Mean Lorentz force density|",False),
                                  ("instant_y","Instantaneous f_y at electrical angle 0 deg",True)):
        fig,axes=plt.subplots(1,3,figsize=(13.2,4.8),layout="constrained")
        values=np.array([math.hypot(q[2][0],q[2][1])/1e6 if field=="mean" else at_angle(q[2],0)[1]/1e6 for q in rows])
        top=max(float(np.max(np.abs(values))),1e-12)
        norm=TwoSlopeNorm(vmin=-top,vcenter=0,vmax=top) if diverging else Normalize(0,top)
        for k,ax in enumerate(axes,1):
            idx=[i for i,q in enumerate(rows) if q[0] in (k,k+10)]
            collection=PolyCollection([rows[i][1] for i in idx],array=values[idx],
                                      cmap="RdBu_r" if diverging else "viridis",norm=norm,edgecolors="none")
            ax.add_collection(collection);cx,cy=centers[k-1];r=g["shell_outer_diameter_mm"]/2+35
            ax.set(xlim=(cx-r,cx+r),ylim=(cy-r,cy+r),aspect="equal",title="Phase "+"ABC"[k-1],xlabel="x, mm",ylabel="y, mm")
        fig.colorbar(collection,ax=axes,label="MN/m³",shrink=.75)
        fig.suptitle(title+" — FEMM element centroids; no interpolation",fontsize=14)
        fig.savefig(out/(field+".png"),dpi=175);plt.close(fig)

def process(folder,out):
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    result=gs.read(folder/"ipb_result.json")
    job=result["job"];g=job["geometry"];mode=job["electrical"]["mode"];shape=g.get("conductor_shape","circular")
    assert job["solver"]["force_density_export"] is True and "thermal" not in job
    centers=phase_centers(g,g["shell_outer_diameter_mm"]/2)
    ref_regions={(r["region"],r["phase"]):r for r in result["result"]["regions"]}
    ref_forces={(r["region"],r["phase"]):r for r in result["result"]["forces"]}
    groups={i:accumulator() for i in (1,2,3,11,12,13)}
    profile_acc={(k,i):accumulator() for k in range(1,4) for i in range(1,5)} if shape=="four_angles" else {}
    bins={k:[{"area_m2":0.0,"radial":[0.0]*3,"tangential":[0.0]*3} for _ in range(N_BINS)] for k in groups}
    rows=[];seen=set()
    for r in read_rows(folder/f"force_elements_{mode}.csv"):
        el,group=int(r["element"]),int(r["group"])
        assert el>0 and el not in seen and group in groups
        seen.add(el)
        x,y,area=(float(r[k]) for k in ("x_mm","y_mm","area_mm2"))
        coords=tuple((float(r[f"x{i}_mm"]),float(r[f"y{i}_mm"])) for i in (1,2,3))
        assert all(math.isfinite(v) for p in coords for v in p)
        (ax,ay),(bx,by),(cx,cy)=coords
        a_check=abs((bx-ax)*(cy-ay)-(by-ay)*(cx-ax))/2
        assert area>0 and abs(a_check-area)<=max(1e-7,area*1e-5)
        assert abs(x-(ax+bx+cx)/3)<1e-6 and abs(y-(ay+by+cy)/3)<1e-6
        j=1e6*complex(float(r["J_re_MA_m2"]),float(r["J_im_MA_m2"]))
        bx=complex(float(r["Bx_re_T"]),float(r["Bx_im_T"]));by=complex(float(r["By_re_T"]),float(r["By_im_T"]))
        assert all(math.isfinite(v) for z in (j,bx,by) for v in (z.real,z.imag))
        a=area*1e-6;d=density(j,bx,by)
        accumulate(groups[group],a,j,d)
        k=group if group<10 else group-10
        c0,c1=centers[k-1];dx,dy=x-c0,y-c1
        if group<10 and shape=="four_angles":
            assert dx!=0 and dy!=0
            profile=(1 if dx>0 and dy>0 else 2 if dx<0 and dy>0 else 3 if dx<0 else 4)
            accumulate(profile_acc[k,profile],a,j,d)
        angle=math.atan2(dy,dx)%(2*math.pi);i=min(N_BINS-1,int(angle/(2*math.pi)*N_BINS))
        co,si=math.cos(angle),math.sin(angle);entry=bins[group][i];entry["area_m2"]+=a
        for name,(rx,ry) in (("radial",(co,si)),("tangential",(-si,co))):
            mean=rx*d[0]+ry*d[1];harmonic=rx*d[2]+ry*d[3]
            for n,v in enumerate((mean,harmonic.real,harmonic.imag)):entry[name][n]+=a*v
        rows.append((group,coords,d))
    out.mkdir(parents=True,exist_ok=True)
    region_results=[]
    for group,a in groups.items():
        phase="ABC"[(group-1)%10];kind="main" if group<10 else "shell";key=kind,phase
        ref={**ref_regions[key],**ref_forces[key]}
        err=validate_integral(a,ref,key)
        region_results.append({"region":kind,"phase":phase,**pack(a),"validation":err,
                               "sectors":[{"start_deg":i*360/N_BINS,"end_deg":(i+1)*360/N_BINS,**v}
                                          for i,v in enumerate(bins[group])]})
    profiles=[]
    if profile_acc:
        raw=list(read_rows(folder/f"profile_forces_{mode}.csv"))
        assert len(raw)==12
        refs={(int(r["phase"]),int(r["profile"])):{k:float(v) for k,v in r.items()} for r in raw}
        assert set(refs)==set(profile_acc)
        for (k,i),a in profile_acc.items():
            err=validate_integral(a,refs[k,i],("ABC"[k-1],PROFILES[i-1]),profile=True)
            profiles.append({"phase":"ABC"[k-1],"profile":PROFILES[i-1],**pack(a),"validation":err})
    # The sector data are volume integrals of local radial/tangential density,
    # NOT surface tractions, pressure, or stress.
    record={"schema":"ipb-force-density-v1","job":job,"regions":region_results,"profiles":profiles,
            "force_abs_tolerance_N_per_m":FORCE_ABS_TOL_N_M,"force_l1_relative_tolerance":FORCE_L1_REL_TOL,
            "sector_count":N_BINS,"units":{"density":"N/m^3","integrated_force":"N/m"},
            "method":"unsmoothed FEMM element-centroid J and B, peak phasors, per-element Lorentz product and area integral",
            "limitations":["harmonic, fixed temperature","not mechanical stress or pressure","centroid-based sector assignment","local peak at sharp corners not mesh validated"]}
    gs.dump(out/"force-study.json",record)
    plot_maps(rows,job,out)
    lines=["# Element-wise Lorentz forces","",
           "All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.",
           "Values are forces per longitudinal metre, not stress or pressure.","",
           "| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |",
           "|---|---|---:|---:|---:|---:|"]
    def line(r,name):
        return f"| {name} | {r['phase']} | {r[COMPONENTS[0]]:.6g} | {r[COMPONENTS[1]]:.6g} | {r[COMPONENTS[2]]:.6g} + j({r[COMPONENTS[3]]:.6g}) | {r[COMPONENTS[4]]:.6g} + j({r[COMPONENTS[5]]:.6g}) |"
    for r in region_results:lines.append(line(r,r["region"]))
    for r in profiles:lines.append(line(r,r["profile"]))
    lines+=["","![Mean force density](mean.png)","","![Instantaneous y force density](instant_y.png)","",
            "72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.",
            "Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence."]
    report="\n".join(lines)+"\n"
    (out/"REPORT.md").write_text(report,encoding="utf-8")
    print(report,flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("prepare","process"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--shape",choices=gs.SHAPES);p.add_argument("--layout",choices=gs.LAYOUTS)
    p.add_argument("--mode",choices=gs.MODES);p.add_argument("--mesh",type=int,choices=gs.MESHES)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.task=="prepare":prepare(a.root,a.shape,a.layout,a.mode,a.mesh)
    else:process(a.root,a.out)
if __name__=="__main__":main()
