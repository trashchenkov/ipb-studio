#!/usr/bin/env python3
"""Third nested annular grid and a separate wall-graded grid experiment.

The original KG references and the first two numerical results are immutable
inputs from a completed, pinned Actions run. No calibration to measurements.
"""
import argparse
import math
import os
from pathlib import Path
import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_gap_diagnostics as diag
import openfoam_topology_study as topology
import openfoam_kg_validation as kg
import openfoam_kg_time_check as timecheck

BASE_RUN=47525853502
BASE_SHA="33bfd793cccb990720cfb21025133a614d518b90"
TIME_RUN=47528952350
TIME_SHA="fb30e8b21885f51cc399ee850a8bbb27391def1e"
REFINEMENT=2
CASES={name+"-third":(name,48,4,0.,True) for name in kg.REF}
CASES.update({name+"-graded":(name,24,2,1.5,False) for name in kg.REF if name.startswith("air-")})
CASES["air-95600-graded-third"]=("air-95600",48,4,1.5,True)
# Additional iteration/drift requirements so the grid differences are not
# confused with incomplete approach to steady state. Original KG tolerances
# for physical comparison, grid sensitivity and wall-gradient checks remain.
DRIFT_TOL=.0005
BALANCE_TOL=.001
GCI_TOL=.03
SAFETY=1.25
P_RANGE=(1.,2.2) # project credibility screen; not a theorem of convergence

def radial_fraction(nr,beta):
    s=np.linspace(0.,1.,nr+1)
    z=s if beta==0 else .5*(1+np.tanh(beta*(2*s-1))/np.tanh(beta))
    z[0]=0.;z[-1]=1.
    assert np.all(np.diff(z)>0)
    return z

def ring_grid(nr,split,beta):
    xy,tri,walls=topology.ring_mesh(kg.RI,kg.RO,nr,144,split)
    # Preserve precisely the same polygon and angular coordinate as the
    # original family; only redistribute radial layers in the graded cases.
    if beta:
        nt=144*split
        scales=(kg.RI+radial_fraction(nr,beta))/(kg.RI+np.linspace(0.,1.,nr+1))
        xy=xy*np.repeat(scales,nt)[:,None]
    return xy,tri,walls

def setup(root,name):
    refname,nr,split,beta,warm=CASES[name];ref=kg.REF[refname]
    xy,tri,walls=ring_grid(nr,split,beta);z=radial_fraction(nr,beta)
    meta={"kind":"kg1976_grid_study","case":name,"reference":ref,"reference_doi":kg.REFERENCE["doi"],
          "gap_to_inner_diameter":kg.REFERENCE["gap_to_inner_diameter"],
          "normalized_radii":[kg.RI,kg.RO],"analytic_conduction_flux":kg.CONDUCTION,
          "radial_intervals":nr,"angular_intervals":144*split,"polygon_sides":144,
          "radial_grading_beta":beta,"radial_first_cell_gap_fraction":float(z[1]),
          "radial_max_cell_gap_fraction":float(np.max(np.diff(z))),
          "scheme":"limitedLinear/limitedLinearV 1; corrected diffusion; Gauss linear",
          "initialization":"interpolated converged medium solution" if warm else "uniform temperature; zero velocity",
          "baseline_run_id":BASE_RUN,"baseline_commit_sha":BASE_SHA}
    j=of.setup(root,xy,tri,walls,ref["Ra"],meta,dt=.05,pr=ref["Pr"])
    p=root/"system/fvSchemes";s=p.read_text()
    for old,new in (("div(phi,U) bounded Gauss upwind;","div(phi,U) bounded Gauss limitedLinearV 1;"),
                    ("div(phi,T) bounded Gauss upwind;","div(phi,T) bounded Gauss limitedLinear 1;")):
        assert s.count(old)==1;s=s.replace(old,new)
    assert s.count("limited 0.3333333333")==2
    of.put(p,s.replace("limited 0.3333333333","corrected"))
    return j

def verify_run(meta,rid,sha,name,repo):
    assert meta["id"]==rid and meta["head_sha"]==sha and meta["name"]==name
    assert meta["status"]=="completed" and meta["conclusion"]=="success"
    assert meta["head_branch"]=="main" and meta["head_repository"]["full_name"]==repo

def validate_old(r,refname,level):
    j=r["job"];ref=kg.REF[refname];nr,nt=(12,144) if level=="coarse" else (24,288)
    assert r["schema"]=="ipb-kg1976-case-v1" and j["case"]==refname+"-"+level
    assert j["mesh_level"]==level and j["reference"]==ref
    assert j["openfoam_version"]=="2512" and j["cells"]==nr*nt
    assert (j["Ra"],j["Pr"])==(ref["Ra"],ref["Pr"])
    assert (j["radial_intervals"],j["angular_intervals"],j["polygon_sides"])==(nr,nt,144)
    assert j["normalized_radii"]==[kg.RI,kg.RO] and math.isclose(j["analytic_conduction_flux"],kg.CONDUCTION)
    assert j["scheme"]=="limitedLinear/limitedLinearV 1; corrected diffusion; Gauss linear"
    assert j["max_delta_t"]==.05
    assert r["checks"]["kg_steady_screen_passed"] and r["native_wall_gradient"]["passed"]
    h=r["snapshots"][-1]
    assert math.isclose(r["keq_hot"],h["hot_flux"]/kg.CONDUCTION,rel_tol=1e-12)
    assert math.isclose(r["keq_cold"],h["cold_flux"]/kg.CONDUCTION,rel_tol=1e-12)
    assert math.isclose(r["keq_mean"],(r["keq_hot"]+r["keq_cold"])/2,rel_tol=1e-12)
    assert math.isclose(r["reference_relative_error"],kg.reference_error(ref,r["keq_hot"],r["keq_cold"]),rel_tol=1e-12,abs_tol=1e-14)
    return r

def interpolate_field(values,nr,nt,dst_nr,dst_nt,beta,wall_values=None):
    """Periodic bilinear initial-guess interpolation in logical coordinates.
    Source is the uniform medium grid. T and U include prescribed wall
    values; pressure uses constant radial extension. Not a conservative
    field-transfer operator and not a calculated steady solution.
    """
    from scipy.interpolate import RegularGridInterpolator
    a=np.asarray(values,float).reshape(nr,nt,-1)
    s=(np.arange(nr)+.5)/nr;t=(np.arange(nt)+.5)/nt
    if wall_values is None:
        b0,b1=a[0],a[-1]
    else:
        b0=np.broadcast_to(wall_values[0],a[0].shape)
        b1=np.broadcast_to(wall_values[1],a[-1].shape)
    a=np.concatenate((b0[None],a,b1[None]),axis=0)
    a=np.concatenate((a[:,-1:],a,a[:,:1]),axis=1)
    src_s=np.r_[0.,s,1.];src_t=np.r_[t[-1]-1,t,t[0]+1]
    z=radial_fraction(dst_nr,beta);dst_s=(z[:-1]+z[1:])/2
    dst_t=(np.arange(dst_nt)+.5)/dst_nt
    coords=np.stack(np.meshgrid(dst_s,dst_t,indexing="ij"),axis=-1)
    out=RegularGridInterpolator((src_s,src_t),a,method="linear",bounds_error=True)(coords)
    return out.reshape(dst_nr*dst_nt,-1)

def initialize(root,j,baseline,raw,refname):
    a=validate_old(gs.read(baseline/"result.json"),refname,"fine");j0=a["job"]
    assert gs.read(raw/"job.json")==j0
    # Confirm the raw cell ordering is exactly the uniform 24x288 grid.
    xy,tri,_=ring_grid(24,2,0.)
    with np.load(raw/"mesh.npz",allow_pickle=False) as f:
        np.testing.assert_array_equal(f["xy"],xy)
        np.testing.assert_array_equal(f["tri"],tri)
    p=of.time_dirs(raw)[-1][1];assert math.isclose(float(p.name),a["snapshots"][-1]["time_freefall"],abs_tol=1e-6)
    n=j0["cells"];nr=j["radial_intervals"];nt=j["angular_intervals"];beta=j["radial_grading_beta"]
    arrays={}
    for name,k in (("T",1),("U",3),("p_rgh",1)):
        arrays[name]=of.parse_value(of.strip((p/name).read_text()),"internalField",n,k)
    with np.load(baseline/"field.npz",allow_pickle=False) as f:
        np.testing.assert_allclose(arrays["T"][:,0]-of.TC,f["theta"],rtol=0,atol=1e-10)
        np.testing.assert_allclose(arrays["U"],f["U"],rtol=0,atol=1e-10)
    walls={"T":(of.TH,of.TC),"U":([0.,0.,0.],[0.,0.,0.]),"p_rgh":None}
    for name,v in arrays.items():
        z=interpolate_field(v,24,288,nr,nt,beta,walls[name])
        assert np.all(np.isfinite(z))
        if name=="T":
            assert z.min()>=of.TC-.005 and z.max()<=of.TH+.005
        if name=="U":assert np.max(np.abs(z[:,2]))<1e-8
        diag.set_field(root,name,z[:,0] if z.shape[1]==1 else z,z.shape[1])
    j["initialization_source"]={"run_id":BASE_RUN,"case":j0["case"],"saved_time":float(p.name)}
    gs.dump(root/"job.json",j)

def quantities(snapshots):
    return {
        "hot":np.array([s["hot_flux"]/kg.CONDUCTION for s in snapshots]),
        "cold":np.array([s["cold_flux"]/kg.CONDUCTION for s in snapshots]),
        "mean":np.array([(s["hot_flux"]+s["cold_flux"])/(2*kg.CONDUCTION) for s in snapshots])
    }

def assess(root,j):
    hist,checks,T,U=kg.assess(root,j)
    values=quantities(hist)
    drift=max(float(np.max(np.abs(v/v[-1]-1))) for v in values.values())
    passed=(checks["kg_steady_screen_passed"] and drift<DRIFT_TOL
            and checks["max_wall_heat_balance_relative"]<BALANCE_TOL)
    return hist,{**checks,"max_wall_or_mean_relative_drift":drift,"grid_study_steady_passed":passed},T,U

def run(root,out,name,baseline=None,raw=None):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=setup(root,name);refname,nr,split,beta,warm=CASES[name]
    if warm:
        assert baseline is not None and raw is not None
        initialize(root,j,baseline,raw,refname)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (60,120,240,360,480):
        of.control(root,end,j["max_delta_t"])
        of.command(root,[of.SOLVER],f"solve-{end}.log")
        ts=of.time_dirs(root);assert ts and abs(ts[-1][0]-end)<1e-6
        hist,checks,T,U=assess(root,j)
        print("Screen",checks,flush=True)
        if checks["grid_study_steady_passed"]:break
    h=hist[-1];native=topology.native_check(root,j,h)
    hot=h["hot_flux"]/kg.CONDUCTION;cold=h["cold_flux"]/kg.CONDUCTION
    err=kg.reference_error(j["reference"],hot,cold)
    tol=kg.NUMERICAL_TOL if j["reference"]["kind"]=="numerical" else kg.EXPERIMENT_TOL
    local=kg.angular_flux(root,j,T)
    for patch,key in (("hot","hot_flux"),("cold","cold_flux")):
        assert math.isclose(local[patch]["wall_flux_W_over_k_dT"],h[key],rel_tol=1e-9)
    result=dict(schema="ipb-kg1976-grid-case-v1",job=j,snapshots=hist,checks=checks,
        native_wall_gradient=native,keq_hot=hot,keq_cold=cold,keq_mean=(hot+cold)/2,
        reference_relative_error=err,reference_tolerance=tol,
        reference_passed=checks["grid_study_steady_passed"] and native["passed"] and err<tol,
        angular=local,actual_steps=timecheck.read_steps(root))
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    print({k:v for k,v in result.items() if k!="angular"},flush=True)

def richardson(coarse,medium,fine,drift=(0.,0.,0.)):
    """Three nested grids, h_c/h_m = h_m/h_f = 2.
    Only a resolved, monotonic contraction supports a single-power fit.
    Report out-of-range p, but do not treat the associated GCI as credible.
    A three-point fit alone cannot establish the asymptotic range.
    """
    a,b,c=map(float,(coarse,medium,fine));u,v,w=map(float,drift)
    assert all(math.isfinite(x) and x>0 for x in (a,b,c))
    assert all(math.isfinite(x) and x>=0 for x in (u,v,w))
    d1=a-b;d2=b-c
    relative=abs(d2)/abs(c)
    result=dict(values=[a,b,c],last_relative_change=relative,observed_order=None,
        extrapolated=None,gci_fine_relative=None,credible=False,reason=None,
        snapshot_excursions=[u,v,w])
    if abs(d1)<=max(1e-12,3*(u+v)) or abs(d2)<=max(1e-12,3*(v+w)):
        result["reason"]="differences not resolved above snapshot excursions"
    elif d1*d2<=0:
        result["reason"]="nonmonotonic sequence"
    elif abs(d1)<=abs(d2):
        result["reason"]="differences do not contract"
    else:
        p=math.log(abs(d1/d2))/math.log(REFINEMENT)
        den=REFINEMENT**p-1
        result.update(observed_order=p,extrapolated=c+(c-b)/den,
                      gci_fine_relative=SAFETY*relative/den)
        if not P_RANGE[0]<=p<=P_RANGE[1]:
            result["reason"]="observed order outside project credibility interval"
        else:
            result.update(credible=True,reason="monotonic three-level estimate")
    return result

def estimate(a,b,c):
    q=[quantities(x["snapshots"]) for x in (a,b,c)]
    result={}
    for name in ("hot","cold","mean"):
        v=[float(z[name][-1]) for z in q]
        drift=[float(np.max(np.abs(z[name]-z[name][-1]))) for z in q]
        result[name]=richardson(*v,drift=drift)
    return result

def checked_new(r,name):
    j=r["job"];refname,nr,split,beta,warm=CASES[name];ref=kg.REF[refname]
    assert r["schema"]=="ipb-kg1976-grid-case-v1" and j["case"]==name
    assert j["baseline_run_id"]==BASE_RUN and j["baseline_commit_sha"]==BASE_SHA
    assert j["reference"]==ref and j["openfoam_version"]=="2512"
    assert (j["Ra"],j["Pr"])==(ref["Ra"],ref["Pr"])
    assert (j["radial_intervals"],j["angular_intervals"],j["polygon_sides"],j["radial_grading_beta"])==(nr,144*split,144,beta)
    assert j["cells"]==nr*144*split and j["normalized_radii"]==[kg.RI,kg.RO]
    assert math.isclose(j["analytic_conduction_flux"],kg.CONDUCTION,rel_tol=1e-12)
    assert j["scheme"]=="limitedLinear/limitedLinearV 1; corrected diffusion; Gauss linear"
    assert j["max_delta_t"]==.05 and r["actual_steps"]["samples"]>=10
    if warm:
        assert j["initialization_source"]["case"]==refname+"-fine" and j["initialization_source"]["run_id"]==BASE_RUN
    else:assert "initialization_source" not in j
    q=quantities(r["snapshots"])
    for k,v in q.items():assert math.isclose(r["keq_"+k],float(v[-1]),rel_tol=1e-12)
    drift=max(float(np.max(np.abs(v/v[-1]-1))) for v in q.values())
    assert math.isclose(drift,r["checks"]["max_wall_or_mean_relative_drift"],rel_tol=1e-10,abs_tol=1e-12)
    checks=r["checks"]
    assert checks["grid_study_steady_passed"]==(checks["kg_steady_screen_passed"] and drift<DRIFT_TOL and checks["max_wall_heat_balance_relative"]<BALANCE_TOL)
    err=kg.reference_error(ref,r["keq_hot"],r["keq_cold"])
    tol=kg.NUMERICAL_TOL if ref["kind"]=="numerical" else kg.EXPERIMENT_TOL
    assert r["reference_tolerance"]==tol and math.isclose(err,r["reference_relative_error"],rel_tol=1e-12,abs_tol=1e-14)
    assert r["reference_passed"]==(checks["grid_study_steady_passed"] and r["native_wall_gradient"]["passed"] and err<tol)
    return r

def validate_time(t):
    assert t["schema"]=="ipb-kg1976-time-check-v1" and t["baseline_run_id"]==BASE_RUN and t["baseline_case"]=="air-47000-fine"
    ratio=t["refined_steps"]["median_dt"]/t["baseline_steps"]["median_dt"]
    assert math.isclose(ratio,t["median_step_ratio"],rel_tol=1e-12)
    assert isinstance(t["passed"],bool)
    return t["passed"] and ratio<=.8 and t["relative_heat_transfer_change"]<kg.TIME_TOL and t["reference_passed"]

def summary(root,out,baseline,time):
    base=gs.read(baseline)
    assert base["schema"]=="ipb-kg1976-study-v1" and base["reference"]==kg.REFERENCE
    old={r["job"]["case"]:r for r in base["cases"]}
    assert set(old)==set(kg.CASES)
    time_passed=validate_time(gs.read(time))
    rows={name:checked_new(gs.read(root/("kg-grid-"+name)/"result.json"),name) for name in CASES}
    estimates=[];graded=[]
    lines=["# Three-grid Richardson study of KG 1976 annulus","",
           f"Baseline run {BASE_RUN} ({BASE_SHA}), actual-time check run {TIME_RUN}.",
           "Same 144-sided polygon, uniform grids 12x144, 24x288, 48x576; refinement ratio 2 per coordinate.",
           "Graded grids are a separate sensitivity experiment; never use them as levels of the uniform Richardson fit.",
           "GCI uses safety factor 1.25 only as a conditional three-grid estimate; order credibility interval [1,2.2].",
           "", "| Reference | Coarse | Medium | Third | Medium-third change % | p (mean) | GCI % (mean) | Extrapolated mean | Fine reference error % | Pass |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    def num(v):return "n/a" if v is None else f"{v:.7g}"
    for name,ref in kg.REF.items():
        a,b=[validate_old(old[name+"-"+level],name,level) for level in ("coarse","fine")]
        c=rows[name+"-third"]
        e=estimate(a,b,c)
        stable=all(v["credible"] and v["last_relative_change"]<kg.MESH_TOL
                   and v["gci_fine_relative"]<GCI_TOL for v in e.values())
        extrap_error=None
        if e["hot"]["extrapolated"] is not None and e["cold"]["extrapolated"] is not None:
            extrap_error=kg.reference_error(ref,e["hot"]["extrapolated"],e["cold"]["extrapolated"])
        extrap_passed=extrap_error is not None and extrap_error<c["reference_tolerance"]
        passed=bool(stable and c["reference_passed"] and extrap_passed)
        estimates.append(dict(case=name,estimates=e,third_reference_passed=c["reference_passed"],
                             extrapolated_reference_relative_error=extrap_error,passed=passed))
        m=e["mean"]
        lines.append(f"| {name} | {a['keq_mean']:.7g} | {b['keq_mean']:.7g} | {c['keq_mean']:.7g} | {100*m['last_relative_change']:.5g} | {num(m['observed_order'])} | {num(None if m['gci_fine_relative'] is None else 100*m['gci_fine_relative'])} | {num(m['extrapolated'])} | {100*c['reference_relative_error']:.5g} | {passed} |")
    lines+=["","| Graded case | Cells | First radial cell / L | keq/k | Difference from uniform grid at equal count % | Reference error % | Pass reference |","|---|---:|---:|---:|---:|---:|---|"]
    for name,r in rows.items():
        refname,nr,split,beta,warm=CASES[name]
        if beta==0:continue
        u=old[refname+"-fine"] if nr==24 else rows[refname+"-third"]
        diff=abs(r["keq_mean"]/u["keq_mean"]-1)
        graded.append(dict(case=name,uniform_at_same_cell_count=u["job"]["case"],relative_difference=diff,
                           reference_passed=r["reference_passed"],reference_relative_error=r["reference_relative_error"]))
        lines.append(f"| {name} | {r['job']['cells']} | {r['job']['radial_first_cell_gap_fraction']:.7g} | {r['keq_mean']:.7g} | {100*diff:.5g} | {100*r['reference_relative_error']:.5g} | {r['reference_passed']} |")
    a,b=rows["air-95600-graded"],rows["air-95600-graded-third"]
    graded_change=abs(a["keq_mean"]/b["keq_mean"]-1)
    graded_pair_passed=graded_change<kg.MESH_TOL and all(r["checks"]["grid_study_steady_passed"] and r["native_wall_gradient"]["passed"] for r in (a,b))
    gate=bool(time_passed and all(e["passed"] for e in estimates))
    lines+=["",f"Worst-Rayleigh graded pair change: {100*graded_change:.6g}%; pair screen: {graded_pair_passed}.",
            f"Prior actual temporal control at Ra=47000: {time_passed}.",
            f"Uniform-grid numerical/experimental gate: {gate}.",
            "A gate requires resolved monotonic hot, cold and mean sequences, observed p in [1,2.2], last change and conditional GCI below 3%, and both finest and extrapolated reference error within the original limits.",
            "Order outside this interval, unresolved differences and nonmonotonic sequences are reported, not forced to p=2.",
            "The mean, hot and cold estimates are not independent experimental validation. Three grids cannot prove the asymptotic regime. The time check concerns the previous medium mesh at Ra=47000 only.",
            "No high-Ra IPB coefficient is inferred, even if the present reference gate passes."]
    out.mkdir(parents=True,exist_ok=False)
    gs.dump(out/"study.json",dict(schema="ipb-kg1976-grid-study-v1",baseline_run_id=BASE_RUN,
        baseline_commit_sha=BASE_SHA,time_run_id=TIME_RUN,reference=kg.REFERENCE,
        cases=list(rows.values()),estimates=estimates,graded_comparisons=graded,
        graded_high_ra_pair=dict(relative_change=graded_change,passed=graded_pair_passed),
        prior_time_control_passed=time_passed,validation_gate=gate))
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("run","summarize"))
    p.add_argument("--case",choices=CASES);p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--baseline",type=Path);p.add_argument("--raw",type=Path);p.add_argument("--time",type=Path);a=p.parse_args()
    if a.task=="run":run(a.root,a.out,a.case,a.baseline,a.raw)
    else:summary(a.root,a.out,a.baseline,a.time)
