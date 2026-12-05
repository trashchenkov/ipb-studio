#!/usr/bin/env python3
"""Controlled diagnostic matrix for v1912's triangular-cell failure.

No diagnostics are treated as operating-temperature calculations. This
separates mesh conversion, buoyancy and numerical-method effects. A
candidate must pass conservation, boundedness and magnitude checks.
"""
from __future__ import annotations
import argparse
import math
import re
import subprocess
from pathlib import Path
import numpy as np
import geometry_study as gs
import gap_flow as gf
import openfoam_gap_study as of

CASES=("tri_diffusion","tri_vortex","tri_baseline","tri_split","tri_limited",
       "tri_simple","quad_from_tri","quad_baseline")

def cavity(n=10):
    xy,tri=gf.cavity_mesh(n);e=gf.boundary_edges(tri)
    h=np.all(xy[e,0]==0,axis=1);c=np.all(xy[e,0]==1,axis=1)
    return xy,tri,{"hot":e[h],"cold":e[c],"insulated":e[~(h|c)]}

def quadrangulate(xy,tri,walls):
    """Split each triangle into three convex quads by its centroid and
    shared edge midpoints. Preserve polygon boundaries exactly.
    This is NOT orthogonal in general.
    """
    points=xy.tolist();mid={};cells=[]
    def m(a,b):
        key=tuple(sorted((int(a),int(b))))
        if key not in mid:
            mid[key]=len(points);points.append(((xy[key[0]]+xy[key[1]])/2).tolist())
        return mid[key]
    for a,b,c in tri:
        ab,bc,ca=m(a,b),m(b,c),m(c,a)
        o=len(points);points.append(((xy[a]+xy[b]+xy[c])/3).tolist())
        cells.extend(((a,ab,o,ca),(b,bc,o,ab),(c,ca,o,bc)))
    es={k:np.array([(a,m(a,b)) for a,b in e]+[(m(a,b),b) for a,b in e],dtype=int) for k,e in walls.items()}
    return np.array(points),np.array(cells,dtype=int),es

def set_field(root,name,values,components):
    path=root/"0"/name;s=path.read_text()
    data=np.asarray(values)
    if components==1:
        typ="scalar";items=[of.number(v) for v in data]
    else:
        typ="vector";items=[of.vector(v) for v in data]
    content="internalField nonuniform List<"+typ+">\n"+of.foam_list(items)+";"
    s,n=re.subn(r"internalField\s+uniform\s+[^;]+;",lambda _:content,s)
    assert n==1;of.put(path,s)

def no_gravity(root):
    p=root/"constant/g";s=p.read_text();s,n=re.subn(r"value\s*\([^)]*\);","value (0 0 0);",s)
    assert n==1;of.put(p,s)

def limited(root):
    p=root/"system/fvSchemes";s=p.read_text()
    # Limit reconstructed gradients on skewed cells; retain the previous
    # bounded upwind flux and limited nonorthogonal diffusion.
    s=s.replace("gradSchemes { default Gauss linear; }","gradSchemes { default cellLimited leastSquares 1; }")
    of.put(p,s)
    p=root/"system/fvSolution";s=p.read_text()
    s=s.replace("momentumPredictor no;","momentumPredictor yes;").replace("nOuterCorrectors 1;","nOuterCorrectors 3;").replace("nCorrectors 3;","nCorrectors 1;")
    s=s.replace('relaxationFactors { equations { ".*" 1; } }','relaxationFactors { equations { U 0.7; T 0.9; } }')
    of.put(p,s)
    p=root/"system/controlDict";s=p.read_text().replace("maxCo 0.25;","maxCo 0.1;");of.put(p,s)

def steady(root):
    p=root/"system/fvSchemes";s=p.read_text().replace("default Euler;","default steadyState;")
    s=s.replace("gradSchemes { default Gauss linear; }","gradSchemes { default cellLimited leastSquares 1; }")
    of.put(p,s)
    of.put(root/"system/fvSolution",of.header("dictionary","fvSolution","system")+"""solvers
{
    p_rgh { solver PCG; preconditioner DIC; tolerance 1e-10; relTol 0.01; }
    "(U|T)" { solver PBiCGStab; preconditioner DILU; tolerance 1e-10; relTol 0.01; }
}
SIMPLE
{
    nNonOrthogonalCorrectors 2;
    pRefCell 0;
    pRefValue 0;
    consistent no;
}
relaxationFactors { fields { p_rgh 0.3; } equations { U 0.5; T 0.7; } }
""")
    of.put(root/"system/controlDict",of.header("dictionary","controlDict","system")+"""application buoyantBoussinesqSimpleFoam;
startFrom startTime;
startTime 0;
stopAt endTime;
endTime 1000;
deltaT 1;
writeControl timeStep;
writeInterval 100;
purgeWrite 4;
writeFormat ascii;
writePrecision 12;
writeCompression off;
runTimeModifiable false;
""")

def run_command(root,args,log,timeout=120):
    p=root/log
    with p.open("w") as f:
        try:
            result=subprocess.run([*args,"-case",str(root.resolve())],stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
            rc=result.returncode
        except subprocess.TimeoutExpired:rc=124
    s=p.read_text(errors="replace")
    print(f"{root.name}: {args[0]} exit={rc}",flush=True)
    print(s[-1800:],flush=True)
    return rc,s

def diagnostic(root,name):
    xy,tri,walls=cavity()
    if name=="quad_baseline":xy,tri,walls=of.quad_cavity(12)
    if name=="quad_from_tri":xy,tri,walls=quadrangulate(xy,tri,walls)
    j=of.setup(root,xy,tri,walls,1000.,{"kind":"diagnostic","profile":name},.02,split_axial=name=="tri_split")
    with np.load(root/"mesh.npz") as d:c=d["cell_centers"]
    x,y=c[:,0],c[:,1]
    if name in ("tri_diffusion","tri_vortex"):
        no_gravity(root)
        set_field(root,"T",of.TC+1-x,1)
    initial_vortex=None
    if name=="tri_vortex":
        # Analytic streamfunction psi=0.01 sin²(pi x) sin²(pi y).
        # Its curl vanishes at every wall. With zero gravity no external
        # mechanical work enters; kinetic energy should decay.
        p=math.pi
        u=.02*p*np.sin(p*x)**2*np.sin(p*y)*np.cos(p*y)
        v=-.02*p*np.sin(p*x)*np.cos(p*x)*np.sin(p*y)**2
        initial_vortex=np.column_stack([u,v,np.zeros(len(x))])
        set_field(root,"U",initial_vortex,3)
    # Write fields at 2,4,...,10. Diagnostics are short, not full Nu tests.
    of.control(root,10,.02)
    p=root/"system/controlDict";of.put(p,p.read_text().replace("writeInterval 10;","writeInterval 2;"))
    if name=="tri_limited":limited(root)
    if name=="tri_simple":steady(root)
    rc,log=run_command(root,["checkMesh"],"checkMesh.log",30)
    result={"case":name,"mesh_ok":rc==0 and "Mesh OK." in log,
            "solver":"buoyantBoussinesqSimpleFoam" if name=="tri_simple" else of.SOLVER,"cells":j["cells"]}
    if not result["mesh_ok"]:
        result.update(accepted=False,reason="checkMesh rejected")
        return result
    rc,log=run_command(root,[result["solver"]],"solve.log")
    result["exit_code"]=rc
    if rc!=0 or "FOAM FATAL" in log:
        result.update(accepted=False,reason="solver failed")
        return result
    times=of.time_dirs(root)
    end=1000 if name=="tri_simple" else 10
    if not times or abs(times[-1][0]-end)>1e-7:
        result.update(accepted=False,reason="missing final time")
        return result
    try:
        a,T,U=of.snapshot(root,j,*times[-1])
        result["final"]=a
        bounded=-.005<=a["temperature_min"]<=a["temperature_max"]<=1.005
        if name=="tri_diffusion":
            error=float(np.max(abs(T-(1-x))))
            result["linear_temperature_max_error"]=error
            accepted=bounded and error<.01 and a["velocity_max_freefall"]<1e-9 and abs(a["hot_flux"]-1)<.02 and abs(a["cold_flux"]-1)<.02
        elif name=="tri_vortex":
            with np.load(root/"mesh.npz") as d:A=d["cell_area"]
            ratio=float(np.dot(A,np.sum(U*U,axis=1))/np.dot(A,np.sum(initial_vortex**2,axis=1)))
            result["kinetic_energy_ratio"]=ratio
            accepted=bounded and ratio<.05
        else:
            accepted=bounded and a["balance_relative"]<.03 and 1.02<a["hot_flux"]<1.4 and a["velocity_max_freefall"]<.5
        result.update(accepted=bool(accepted),reason="passed diagnostic" if accepted else "diagnostic bounds or balance not met")
    except Exception as exc:result.update(accepted=False,reason=f"postprocessing: {type(exc).__name__}: {exc}")
    return result

def run(root,out,names=CASES):
    root.mkdir(parents=True,exist_ok=False);out.mkdir(parents=True,exist_ok=False)
    results=[]
    for name in names:
        try:r=diagnostic(root/name,name)
        except Exception as exc:r={"case":name,"accepted":False,"reason":f"{type(exc).__name__}: {exc}"}
        results.append(r);print(r,flush=True)
        gs.dump(out/"diagnostics.json",{"schema":"ipb-openfoam-diagnostics-v1","cases":results})
    lines=["# OpenFOAM v1912 diagnostic matrix","",
           "Short square cavity diagnostics only; not heat-transfer predictions.","",
           "| Case | Mesh OK | Solver exit | Accepted | Reason |",
           "|---|---|---:|---|---|"]
    for r in results:lines.append(f"| {r['case']} | {r.get('mesh_ok','n/a')} | {r.get('exit_code','n/a')} | {r['accepted']} | {r['reason']} |")
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--case",choices=CASES,action="append");a=p.parse_args()
    run(a.root,a.out,a.case or CASES)
