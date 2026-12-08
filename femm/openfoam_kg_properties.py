#!/usr/bin/env python3
"""KG 1976: separate input sensitivity and dimensional ideal-gas air calculations.

No fit to measured flux. The two dimensional compressible cases (constant
transport / Sutherland) use identical mean properties, geometry, initial
mass, wall temperatures and numerical settings.
"""
import argparse
import math
import os
from pathlib import Path
import numpy as np
from scipy.integrate import quad, cumulative_trapezoid
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_gap_diagnostics as diag
import openfoam_topology_study as topo
import openfoam_kg_validation as kg
import openfoam_kg_grid_study as grid

BASE_RUN=47644050268
BASE_SHA="70a210d393d492a56496430c34d0cb32b01b67b9"
P0=101325.
G=9.81
MW=28.965
R=8314.46261815324/MW
CP=1005.
AS=1.458e-6
TS=110.4
RI=kg.REFERENCE["inner_diameter_m"]/2
RO=kg.REFERENCE["outer_diameter_m"]/2
L=RO-RI
SENSITIVITY={"ra-minus7":.93,"ra-plus7":1.07,"matched-physical-mean":None}
PHYSICAL={
    "air-21100-variable":("air-21100","sutherland",24,2),
    "air-47000-variable":("air-47000","sutherland",24,2),
    "air-95600-constant":("air-95600","const",24,2),
    "air-95600-variable":("air-95600","sutherland",24,2),
    "conduction-check":("air-95600","sutherland",12,1),
}
SOLVER="buoyantPimpleFoam"

def properties(T,p=P0):
    T=np.asarray(T,dtype=float);assert np.all(T>0) and p>0
    mu=AS*np.sqrt(T)/(1+TS/T)
    k=mu*(1.32*(CP-R)+1.77*R)
    rho=p/(R*T)
    return rho,mu,k

def conditions(name):
    ref=kg.REF[name]
    tm=ref["mean_T_C"]+273.15;dt=ref["delta_T_K"]
    rho,mu,k=map(float,properties(tm))
    nu=mu/rho;alpha=k/(rho*CP)
    return dict(reference=ref,Tmean_K=tm,Thot_K=tm+dt/2,Tcold_K=tm-dt/2,delta_T_K=dt,
        nominal_pressure_Pa=P0,rho_mean_kg_m3=rho,mu_mean_Pa_s=mu,k_mean_W_mK=k,
        nu_mean_m2_s=nu,alpha_mean_m2_s=alpha,Pr_mean=nu/alpha,
        Ra_mean=G*dt*L**3/(tm*nu*alpha),beta_deltaT=dt/tm,
        freefall_m_s=math.sqrt(G*dt*L/tm),gap_m=L,radii_m=[RI,RO])

def annulus(ri,ro,nr,split,beta=1.5):
    xy,tri,walls=topo.ring_mesh(ri,ro,nr,144,split)
    nt=144*split
    scales=(ri+(ro-ri)*grid.radial_fraction(nr,beta))/(ri+(ro-ri)*np.linspace(0.,1.,nr+1))
    return xy*np.repeat(scales,nt)[:,None],tri,walls

def bounded_schemes(root):
    p=root/"system/fvSchemes";s=p.read_text()
    for a,b in (("div(phi,U) bounded Gauss upwind;","div(phi,U) bounded Gauss limitedLinearV 1;"),
                ("div(phi,T) bounded Gauss upwind;","div(phi,T) bounded Gauss limitedLinear 1;")):
        assert s.count(a)==1;s=s.replace(a,b)
    assert s.count("limited 0.3333333333")==2
    of.put(p,s.replace("limited 0.3333333333","corrected"))

def sensitivity_setup(root,name):
    ref=kg.REF["air-95600"];factor=SENSITIVITY[name]
    if factor is None:
        c=conditions("air-95600");ra,pr=c["Ra_mean"],c["Pr_mean"]
        ri,ro=RI/L,RO/L
    else:
        ra,pr=ref["Ra"]*factor,ref["Pr"]
        ri,ro=kg.RI,kg.RO
    xy,tri,walls=annulus(ri,ro,24,2)
    j=of.setup(root,xy,tri,walls,ra,dict(kind="kg-input-sensitivity",case=name,
        baseline_run_id=BASE_RUN,reference=ref,Ra_factor=factor,normalized_radii=[ri,ro],
        analytic_conduction_flux=2*math.pi/math.log(ro/ri),radial_grading_beta=1.5),pr=pr)
    bounded_schemes(root)
    return j

def run_sensitivity(root,out,name):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=sensitivity_setup(root,name)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (120,240,360,480):
        of.control(root,end,.05)
        of.command(root,[of.SOLVER],f"solve-{end}.log")
        hist,checks,T,U=grid.assess(root,j)
        assert math.isclose(hist[-1]["time_freefall"],end,abs_tol=1e-6)
        if checks["grid_study_steady_passed"]:break
    h=hist[-1];native=topo.native_check(root,j,h)
    hot,cold=[h[k]/j["analytic_conduction_flux"] for k in ("hot_flux","cold_flux")]
    result=dict(schema="ipb-kg-input-sensitivity-v1",job=j,snapshots=hist,checks=checks,
                native_wall_gradient=native,keq_mean=(hot+cold)/2,keq_hot=hot,keq_cold=cold,
                accepted=checks["grid_study_steady_passed"] and native["passed"])
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result)
    np.savez_compressed(out/"field.npz",theta=T,U=U);print(result,flush=True)

def conductivity(T,j):
    if j["transport"]=="const":return j["conditions"]["k_mean_W_mK"]
    return properties(T)[2]

def physical_control(root,j,end_star):
    c=j["conditions"];unit=L/c["freefall_m_s"]
    end=end_star*unit;interval=10*unit
    of.put(root/"system/controlDict",of.header("dictionary","controlDict","system")+f"""application {SOLVER};
startFrom latestTime;
startTime 0;
stopAt endTime;
endTime {of.number(end)};
deltaT {of.number(.001*unit)};
adjustTimeStep yes;
maxCo 0.25;
maxDeltaT {of.number(.05*unit)};
writeControl adjustableRunTime;
writeInterval {of.number(interval)};
purgeWrite 5;
writeFormat ascii;
writePrecision 12;
writeCompression off;
timeFormat general;
timePrecision 12;
runTimeModifiable false;
""")

def physical_setup(root,name,*,initial_pressure_Pa=P0):
    if not math.isfinite(initial_pressure_Pa) or not .5*P0<=initial_pressure_Pa<=1.5*P0:
        raise ValueError("Initial absolute pressure outside diagnostic range")
    ref,transport,nr,split=PHYSICAL[name];c=conditions(ref)
    root.mkdir(parents=True,exist_ok=False)
    xy,tri,walls=annulus(RI,RO,nr,split);m=of.mesh(root,xy,tri,walls)
    j=dict(schema="ipb-kg-dimensional-job-v1",case=name,solver=SOLVER,openfoam_version=os.environ.get("IPB_OPENFOAM_VERSION","unknown"),
        conditions=c,transport=transport,gas_model="perfectGas",cp_J_kgK=CP,molar_mass_kg_kmol=MW,
        gas_constant_J_kgK=R,sutherland_As=AS,sutherland_Ts_K=TS,
        radial_intervals=nr,angular_intervals=144*split,radial_grading_beta=1.5,
        g_m_s2=0. if name=="conduction-check" else G,**m)
    # Both constitutive models have the same mu and k at the mean wall T.
    p=m["patches"];hot=c["Thot_K"];cold=c["Tcold_K"];tm=c["Tmean_K"]
    of.field(root,"U","volVectorField","[0 1 -1 0 0 0 0]","(0 0 0)",p,lambda k:"type fixedValue; value uniform (0 0 0);")
    of.field(root,"T","volScalarField","[0 0 0 1 0 0 0]",of.number(tm),p,
        lambda k:f"type fixedValue; value uniform {of.number(hot if k=='hot' else cold)};")
    of.field(root,"p","volScalarField","[1 -1 -2 0 0 0 0]",of.number(initial_pressure_Pa),p,lambda k:f"type calculated; value uniform {of.number(initial_pressure_Pa)};")
    of.field(root,"p_rgh","volScalarField","[1 -1 -2 0 0 0 0]",of.number(initial_pressure_Pa),p,lambda k:f"type fixedFluxPressure; value uniform {of.number(initial_pressure_Pa)};")
    of.field(root,"alphat","volScalarField","[1 -1 -1 0 0 0 0]","0",p,lambda k:"type calculated; value uniform 0;")
    of.field(root,"nut","volScalarField","[0 2 -1 0 0 0 0]","0",p,lambda k:"type calculated; value uniform 0;")
    q=f"As {AS}; Ts {TS};" if transport=="sutherland" else f"mu {of.number(c['mu_mean_Pa_s'])}; Pr {of.number(c['Pr_mean'])};"
    const=root/"constant"
    of.put(const/"thermophysicalProperties",of.header("dictionary","thermophysicalProperties","constant")+f"""thermoType
{{
    type heRhoThermo;
    mixture pureMixture;
    transport {transport};
    thermo hConst;
    equationOfState perfectGas;
    specie specie;
    energy sensibleEnthalpy;
}}
mixture
{{
    specie {{ molWeight {MW}; }}
    thermodynamics {{ Cp {CP}; Hf 0; }}
    transport {{ {q} }}
}}
""")
    of.put(const/"g",of.header("uniformDimensionedVectorField","g","constant")+f"dimensions [0 1 -2 0 0 0 0];\nvalue (0 {-j['g_m_s2']} 0);\n")
    of.put(const/"turbulenceProperties",of.header("dictionary","turbulenceProperties","constant")+"simulationType laminar;\n")
    of.put(const/"radiationProperties",of.header("dictionary","radiationProperties","constant")+"radiationModel none;\nradiation off;\n")
    of.put(root/"system/fvSchemes",of.header("dictionary","fvSchemes","system")+"""ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes
{
    default Gauss linear;
    div(phi,U) Gauss limitedLinearV 1;
    div(phi,h) Gauss limitedLinear 1;
    div(phi,K) Gauss linear;
    div(phiv,p) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
fluxRequired { default no; p_rgh; }
""")
    of.put(root/"system/fvSolution",of.header("dictionary","fvSolution","system")+"""solvers
{
    "(rho|rhoFinal)" { solver diagonal; }
    p_rgh { solver PCG; preconditioner DIC; tolerance 1e-8; relTol 0.01; }
    p_rghFinal { $p_rgh; relTol 0; }
    U { solver PBiCGStab; preconditioner DILU; tolerance 1e-9; relTol 0.01; }
    UFinal { $U; relTol 0; }
    h { solver PBiCGStab; preconditioner DILU; tolerance 1e-9; relTol 0.01; }
    hFinal { $h; relTol 0; }
}
PIMPLE
{
    momentumPredictor yes;
    nOuterCorrectors 2;
    nCorrectors 2;
    nNonOrthogonalCorrectors 2;
    pRefCell 0;
    pRefValue 101325;
}
relaxationFactors { equations { ".*" 1; } }
""")
    if initial_pressure_Pa!=P0:
        pfile=root/"system/fvSolution"
        original=pfile.read_text()
        assert original.count("pRefValue 101325;")==1
        of.put(pfile,original.replace("pRefValue 101325;",f"pRefValue {of.number(initial_pressure_Pa)};"))
        j["initial_pressure_Pa"]=initial_pressure_Pa
    with np.load(root/"mesh.npz",allow_pickle=False) as f:
        area=f["cell_area"];centers=f["cell_centers"][:,:2]
    initial=np.full(j["cells"],tm)
    if name=="conduction-check":
        # Exact variable-k radial conduction profile is an initial guess.
        # Its planar polygonal FE/FV approximation must still be solved.
        temp=np.linspace(cold,hot,4097)
        integ=np.r_[0.,cumulative_trapezoid(conductivity(temp,j),temp)]
        fraction=np.log(RO/np.linalg.norm(centers,axis=1))/math.log(RO/RI)
        initial=np.interp(fraction,integ/integ[-1],temp)
        diag.set_field(root,"T",initial,1)
    j["initial_mass_kg_per_m"]=float(np.dot(area,initial_pressure_Pa/(R*initial)))
    j["reference_conduction_W_per_m"]=2*math.pi*c["k_mean_W_mK"]*(hot-cold)/math.log(RO/RI)
    j["analytic_variable_conduction_W_per_m"]=2*math.pi*quad(lambda t:float(conductivity(t,j)),cold,hot,epsabs=1e-11)[0]/math.log(RO/RI)
    physical_control(root,j,120);gs.dump(root/"job.json",j)
    return j

def physical_snapshot(root,j,t,path):
    c=j["conditions"];n=j["cells"]
    text=of.strip((path/"T").read_text())
    T=of.parse_value(text,"internalField",n,1)[:,0]
    U=of.parse_value(of.strip((path/"U").read_text()),"internalField",n,3)
    P=of.parse_value(of.strip((path/"p").read_text()),"internalField",n,1)[:,0]
    assert np.all(np.isfinite(T)) and np.all(T>0) and np.all(P>0) and np.all(np.isfinite(U))
    assert np.max(np.abs(U[:,2]))<1e-6
    with np.load(root/"mesh.npz",allow_pickle=False) as d:
        area=d["cell_area"];owners=d["owners"];areas=d["face_areas"];dist=d["face_owner_normal_distance"]
    flux={}
    for patch,wall,sign in (("hot",c["Thot_K"],1),("cold",c["Tcold_K"],-1)):
        p=j["patches"][patch];a,b=p["start"],p["start"]+p["count"]
        boundary=of.boundary_values(text,patch,p["count"],1)[:,0]
        assert np.allclose(boundary,wall,rtol=0,atol=1e-7)
        flux[patch]=float(sign*conductivity(wall,j)*np.dot((boundary-T[owners[a:b]])/dist[a:b],areas[a:b])/of.DEPTH)
    assert flux["hot"]>0 and flux["cold"]>0
    rho=P/(R*T);mass=float(np.dot(area,rho));pmean=float(np.dot(area,P)/area.sum())
    mean=(flux["hot"]+flux["cold"])/2
    h=dict(time_s=t,time_freefall=t*c["freefall_m_s"]/L,hot_W_per_m=flux["hot"],cold_W_per_m=flux["cold"],
        keq_hot=flux["hot"]/j["reference_conduction_W_per_m"],keq_cold=flux["cold"]/j["reference_conduction_W_per_m"],
        keq_mean=mean/j["reference_conduction_W_per_m"],wall_balance_relative=abs(flux["hot"]-flux["cold"])/max(flux.values()),
        temperature_min_K=float(T.min()),temperature_max_K=float(T.max()),
        mass_kg_per_m=mass,mass_relative_error=abs(mass/j["initial_mass_kg_per_m"]-1),mean_pressure_Pa=pmean,
        max_Mach=float(np.max(np.linalg.norm(U,axis=1)/np.sqrt(CP/(CP-R)*R*T))),
        max_velocity_m_s=float(np.linalg.norm(U,axis=1).max()),
        Ra_based_on_mean_pressure=c["Ra_mean"]*(pmean/P0)**2)
    return h,T,U,P

def assess_physical(root,j):
    snaps=[physical_snapshot(root,j,t,p) for t,p in of.time_dirs(root)[-3:]]
    assert len(snaps)==3
    h,T,U,P=snaps[-1];c=j["conditions"]
    with np.load(root/"mesh.npz",allow_pickle=False) as d:area=d["cell_area"]
    def norm(u):return math.sqrt(float(np.dot(area,np.sum(u*u,axis=1)))/area.sum())
    drift=max(abs(x[k]/h[k]-1) for x,_,_,_ in snaps for k in ("hot_W_per_m","cold_W_per_m","keq_mean"))
    dT=max(float(np.max(abs(T-v)))/c["delta_T_K"] for _,v,_,_ in snaps)
    du=max(norm(U-v)/max(norm(U),1e-4*c["freefall_m_s"]) for _,_,v,_ in snaps)
    balance=max(x["wall_balance_relative"] for x,_,_,_ in snaps)
    mass=max(x["mass_relative_error"] for x,_,_,_ in snaps)
    bounded=all(c["Tcold_K"]-.005*c["delta_T_K"]<=x["temperature_min_K"]<=x["temperature_max_K"]<=c["Thot_K"]+.005*c["delta_T_K"] for x,_,_,_ in snaps)
    low_mach=all(x["max_Mach"]<.01 for x,_,_,_ in snaps)
    if j["g_m_s2"]==0:velocity_ok=max(x["max_velocity_m_s"] for x,_,_,_ in snaps)<.005*c["freefall_m_s"]
    else:velocity_ok=du<.02
    checks=dict(wall_or_mean_drift=drift,temperature_change_relative=dT,velocity_change_relative=du,
        max_wall_balance_relative=balance,max_mass_relative_error=mass,bounded_temperature=bounded,
        low_Mach=low_mach,velocity_screen=velocity_ok)
    checks["accepted"]=bool(drift<.0005 and dT<.005 and velocity_ok and balance<.001 and mass<.001 and bounded and low_mach)
    return [x[0] for x in snaps],checks,T,U,P

def native_physical(root,j,h):
    try:
        of.command(root,[SOLVER,"-postProcess","-func","grad(T)","-latestTime"],"native-gradient.log")
        p=of.time_dirs(root)[-1][1]/"grad(T)"
        text=of.strip(p.read_text())
        with np.load(root/"mesh.npz",allow_pickle=False) as d:
            normals=d["face_normals"];areas=d["face_areas"]
        c=j["conditions"];flux={}
        for patch,wall,sign in (("hot",c["Thot_K"],1),("cold",c["Tcold_K"],-1)):
            v=j["patches"][patch];a,b=v["start"],v["start"]+v["count"]
            gradient=of.boundary_values(text,patch,v["count"],3)
            flux[patch]=float(sign*conductivity(wall,j)*np.dot(np.sum(gradient*normals[a:b],axis=1),areas[a:b])/of.DEPTH)
        err=max(abs(flux[k]/h[k+"_W_per_m"]-1) for k in ("hot","cold"))
        return dict(status="compared",flux_W_per_m=flux,max_relative_difference=err,passed=err<1e-5)
    except (AssertionError,ValueError,OSError) as exc:
        return dict(status="unavailable",error=str(exc),passed=False)

def run_physical(root,out,name):
    assert os.environ.get("IPB_OPENFOAM_VERSION")=="2512"
    j=physical_setup(root,name)
    s=of.command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    for end in (60,120,240,360,480):
        physical_control(root,j,end)
        of.command(root,[SOLVER],f"solve-{end}.log")
        hist,checks,T,U,P=assess_physical(root,j)
        assert math.isclose(hist[-1]["time_freefall"],end,rel_tol=1e-7,abs_tol=1e-6)
        print("Screen",checks,flush=True)
        if checks["accepted"]:break
    h=hist[-1];native=native_physical(root,j,h)
    target=j["conditions"]["reference"]["keq"]
    err=abs(h["keq_mean"]/target-1)
    if name=="conduction-check":
        err=max(abs(h[k]/j["analytic_variable_conduction_W_per_m"]-1) for k in ("hot_W_per_m","cold_W_per_m"))
        tol=.03
    else:tol=kg.EXPERIMENT_TOL
    result=dict(schema="ipb-kg-dimensional-case-v1",job=j,snapshots=hist,checks=checks,native_wall_gradient=native,
        comparison_error=err,comparison_tolerance=tol,comparison_passed=checks["accepted"] and native["passed"] and err<tol)
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"result.json",result);np.savez_compressed(out/"field.npz",T_K=T,U_m_s=U,p_Pa=P)
    print(result,flush=True)
    if name=="conduction-check":assert result["comparison_passed"],"Dimensional solver/variable-k conduction control failed"

def sensitivity_summary(root,baseline,out):
    src=gs.read(baseline)
    assert src["schema"]=="ipb-kg1976-grid-study-v1" and src["baseline_run_id"]==grid.BASE_RUN
    old=next(r for r in src["cases"] if r["job"]["case"]=="air-95600-graded")
    assert old["checks"]["grid_study_steady_passed"] and old["native_wall_gradient"]["passed"]
    rows={}
    lines=["# KG Ra=95600: input sensitivity (not uncertainty intervals)","",
           f"Baseline graded-grid q={old['keq_mean']:.8g}; reference 3.62. Prior graded 4x refinement changed q by 0.06718%.",
           "", "| Case | Ra | Pr | keq/k | Difference from nominal % | Error vs 3.62 % | Numerical screen |","|---|---:|---:|---:|---:|---:|---|"]
    for name,factor in SENSITIVITY.items():
        r=gs.read(root/("sensitivity-"+name)/"result.json");j=r["job"]
        assert r["schema"]=="ipb-kg-input-sensitivity-v1" and j["case"]==name and j["baseline_run_id"]==BASE_RUN and j["cells"]==6912
        assert j["Ra_factor"]==factor and j["reference"]==kg.REF["air-95600"]
        ra,pr=(conditions("air-95600")["Ra_mean"],conditions("air-95600")["Pr_mean"]) if factor is None else (95600*factor,.702)
        assert math.isclose(j["Ra"],ra) and math.isclose(j["Pr"],pr)
        h=r["snapshots"][-1];q=(h["hot_flux"]+h["cold_flux"])/(2*j["analytic_conduction_flux"])
        assert math.isclose(q,r["keq_mean"],rel_tol=1e-12)
        diff=q/old["keq_mean"]-1
        err=abs(q/3.62-1)
        lines.append(f"| {name} | {j['Ra']:.8g} | {j['Pr']:.7g} | {q:.8g} | {100*diff:.6g} | {100*err:.6g} | {r['accepted']} |")
        rows[name]=r
    lines+=["","The +/-7% perturbation is motivated by the reported agreement between two measurement methods, not a confidence interval.",
            "The 3% heat-transfer method discrepancy is not used to enlarge the project acceptance tolerance.",
            "The matched case uses actual diameter ratio and the nominal 1 atm Sutherland mean properties; no parameter is fitted to heat flow."]
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"study.json",dict(schema="ipb-kg-input-sensitivity-study-v1",baseline=old,cases=rows))
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

def physical_summary(root,out):
    rows={}
    lines=["# KG dimensional perfect-gas air calculations","",
           "Actual reported temperatures and diameter; initial closed mass at nominal 101325 Pa. Constant Cp. Constant transport at mean T or Sutherland viscosity/conductivity.",
           "The experimental barometer reading is not available in the table; report the calculated final mean pressure/Ra rather than forcing Ra to the tabulated value.",
           "", "| Case | Ra at nominal p | Final Ra estimate | Final p Pa | keq/k | Comparison error % | Numerical checks | Reference pass |","|---|---:|---:|---:|---:|---:|---|---|"]
    for name,(ref,transport,nr,split) in PHYSICAL.items():
        if name=="conduction-check":continue
        r=gs.read(root/("physical-"+name)/"result.json");j=r["job"];h=r["snapshots"][-1];c=conditions(ref)
        assert r["schema"]=="ipb-kg-dimensional-case-v1" and j["case"]==name and j["conditions"]==c and j["transport"]==transport and j["cells"]==nr*144*split
        assert math.isclose(h["keq_mean"],(h["hot_W_per_m"]+h["cold_W_per_m"])/(2*j["reference_conduction_W_per_m"]),rel_tol=1e-12)
        error=abs(h["keq_mean"]/c["reference"]["keq"]-1)
        assert math.isclose(error,r["comparison_error"],rel_tol=1e-12,abs_tol=1e-14)
        assert r["comparison_passed"]==(r["checks"]["accepted"] and r["native_wall_gradient"]["passed"] and error<kg.EXPERIMENT_TOL)
        lines.append(f"| {name} | {c['Ra_mean']:.8g} | {h['Ra_based_on_mean_pressure']:.8g} | {h['mean_pressure_Pa']:.8g} | {h['keq_mean']:.8g} | {100*error:.6g} | {r['checks']['accepted'] and r['native_wall_gradient']['passed']} | {r['comparison_passed']} |")
        rows[name]=r
    a,b=(rows[n] for n in ("air-95600-constant","air-95600-variable"))
    change=b["snapshots"][-1]["keq_mean"]/a["snapshots"][-1]["keq_mean"]-1
    lines+=["",f"High-Ra change from constant to variable transport: {100*change:.6g}%.",
            "The constant/variable pair has the same initial mass, dimensional geometry, wall temperatures, Cp and mean transport coefficients. The pair isolates transport law within the perfect-gas model, not Boussinesq density linearization.",
            "This is a physical-model sensitivity on one grid, not a new validation gate. Recheck spatial and temporal errors for dimensional compressible calculations before making claims about the origin of the discrepancy."]
    out.mkdir(parents=True,exist_ok=False);gs.dump(out/"study.json",dict(schema="ipb-kg-dimensional-study-v1",cases=rows,relative_change_variable_transport=change))
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("sensitivity","physical","sensitivity-summary","physical-summary"))
    p.add_argument("--case");p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--baseline",type=Path);a=p.parse_args()
    if a.task=="sensitivity":run_sensitivity(a.root,a.out,a.case)
    elif a.task=="physical":run_physical(a.root,a.out,a.case)
    elif a.task=="sensitivity-summary":sensitivity_summary(a.root,a.baseline,a.out)
    else:physical_summary(a.root,a.out)
