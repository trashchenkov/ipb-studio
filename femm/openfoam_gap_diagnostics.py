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
       "tri_simple","quad_from_tri","quad_baseline",
       "tri_symmetry","tri_vortex_symmetry","quad_from_tri_symmetry","tri_native_empty")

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

def symmetry(root):
    # Each patch is one planar face of the slab, with zero normal U
    # and zero normal scalar gradient. Unlike empty, face contributions
    # enter the 3D reconstruction tensor.
    for p in (root/"constant/polyMesh/boundary",*(root/"0").iterdir()):
        s=p.read_text()
        for k in ("front","back"):
            pattern=r"(\b"+k+r"\s*\{\s*type\s+)empty(\s*;)"
            s,n=re.subn(pattern,r"\g<1>symmetryPlane\2",s)
            assert n==1,(p,k)
        of.put(p,s)

def native_mesh(root,xy,tri,walls):
    """Independent converter diagnostic; compare actual cell ownership.

    Gmsh v2 ASCII elements: prism volume, triangular front/back and
    quadrilateral side surfaces. The physical names define the patches.
    After import, verify a one-to-one cell identity by reconstructing the
    unordered vertices of every imported cell. Use the imported geometry
    for all wall flux postprocessing, not the assumed original face order.
    """
    xy=np.asarray(xy,float);tri=np.asarray(tri,int).copy()
    p=xy[tri];twice=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])
    tri[twice<0]=tri[twice<0][:,[0,2,1]]
    n=len(xy);N=len(tri);points=np.vstack([np.column_stack([xy,np.zeros(n)]),np.column_stack([xy,np.full(n,of.DEPTH)])])
    patches=list(walls)+["frontAndBack"]
    tags={k:i+1 for i,k in enumerate(patches)}
    rows=[]
    def elem(kind,tag,v):
        rows.append(f"{len(rows)+1} {kind} 2 {tag} {tag} "+" ".join(str(int(x)+1) for x in v))
    for k,edges in walls.items():
        for a,b in edges:elem(3,tags[k],[a,b,b+n,a+n])
    for a,b,c in tri:
        elem(2,tags["frontAndBack"],[c,b,a]);elem(2,tags["frontAndBack"],[a+n,b+n,c+n])
    volume=len(tags)+1
    for cell in tri:elem(6,volume,np.r_[cell,cell+n])
    names=[f'2 {v} "{k}"' for k,v in tags.items()]+[f'3 {volume} "fluid"']
    text="$MeshFormat\n2.2 0 8\n$EndMeshFormat\n$PhysicalNames\n"+str(len(names))+"\n"+"\n".join(names)+"\n$EndPhysicalNames\n$Nodes\n"+str(len(points))+"\n"+"\n".join(f"{i+1} "+" ".join(of.number(x) for x in a) for i,a in enumerate(points))+"\n$EndNodes\n$Elements\n"+str(len(rows))+"\n"+"\n".join(rows)+"\n$EndElements\n"
    of.put(root/"mesh.msh",text)
    rc,log=run_command(root,["gmshToFoam",str((root/"mesh.msh").resolve())],"gmshToFoam.log",30)
    assert rc==0 and "FOAM FATAL" not in log
    b=root/"constant/polyMesh/boundary"
    s=b.read_text()
    for k in patches:
        pat=r"(\b"+k+r"\s*\{[^{}]*?\btype\s+)\w+(\s*;)"
        s,num=re.subn(pat,r"\g<1>"+("empty" if k=="frontAndBack" else "wall")+r"\2",s)
        assert num==1,k
    # Gmsh converter may add a zero-sized defaultFaces patch. Remove it
    # only if it is actually empty; otherwise fail (unclassified faces).
    pattern=r"(?m)^\s*defaultFaces\s*\{([^{}]*)\}"
    m=re.search(pattern,s)
    if m:
        assert re.search(r"\bnFaces\s+0\s*;",m.group(1))
        # Keep the zero-face patch and define corresponding fields.
        for f in (root/"0").iterdir():
            v=f.read_text();idx=v.rfind("}")
            of.put(f,v[:idx]+"    defaultFaces { type empty; }\n"+v[idx:])
        s=s[:m.start()]+re.sub(r"(\btype\s+)\w+;",r"\g<1>empty;",m.group(0))+s[m.end():]
    of.put(b,s)
    # The independent import is used only to check stability and scalar
    # bounds unless we can recover its exact addressing. Native post-
    # processing below uses imported points and owner labels.
    def body(name):
        text=of.strip((root/"constant/polyMesh"/name).read_text())
        a=text.index("}");m=re.search(r"(\d+)\s*\((.*)\)\s*$",text[a+1:],flags=re.S)
        assert m,name
        return int(m.group(1)),m.group(2)
    np_,raw=body("points");P=np.array([float(v) for v in re.findall(of.FLOAT,raw)]).reshape(-1,3);assert len(P)==np_
    nf,raw=body("faces");faces=[list(map(int,v.split())) for _,v in re.findall(r"(\d+)\s*\(([^()]*)\)",raw)];assert len(faces)==nf
    no,raw=body("owner");owners=np.array(list(map(int,re.findall(r"\d+",raw))));assert no==nf==len(owners)
    nn,raw=body("neighbour");neighbours=np.array(list(map(int,re.findall(r"\d+",raw))));assert nn==len(neighbours)
    # Invert point mapping geometrically, allowing importer renumbering.
    from scipy.spatial import cKDTree
    distance,index=cKDTree(points).query(P)
    assert len(P)==len(points) and np.max(distance)<1e-10 and len(set(index))==len(points)
    cells=[set() for _ in range(N)]
    for i,f in enumerate(faces):
        cells[owners[i]].update(index[f])
        if i<nn:cells[neighbours[i]].update(index[f])
    expected={tuple(sorted(np.r_[cell,cell+n])):i for i,cell in enumerate(tri)}
    order=[expected[tuple(sorted(v))] for v in cells]
    assert len(set(order))==N
    tri=tri[order];p=xy[tri];centers=np.column_stack([p.mean(axis=1),np.full(N,of.DEPTH/2)])
    areas=abs(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]))/2
    normals=[];facearea=[];dist=[]
    for i,f in enumerate(faces):
        p=P[f];fc=p.mean(axis=0);normal=np.cross(p,np.roll(p,-1,axis=0)).sum(axis=0)/2
        A=float(np.linalg.norm(normal));normal/=A
        normals.append(normal);facearea.append(A);dist.append(float(np.dot(normal,fc-centers[owners[i]])))
    assert min(dist)>0
    ps={}
    for k in patches:
        m=re.search(r"\b"+k+r"\s*\{([^{}]*)\}",s,flags=re.S);assert m,k
        a=int(re.search(r"\bstartFace\s+(\d+);",m.group(1)).group(1))
        count=int(re.search(r"\bnFaces\s+(\d+);",m.group(1)).group(1))
        ps[k]={"start":a,"count":count}
    j=gs.read(root/"job.json");j["patches"]=ps;j["internal_faces"]=nn;j["native_gmsh_import"]=True;gs.dump(root/"job.json",j)
    np.savez_compressed(root/"mesh.npz",xy=xy,tri=tri,cell_area=areas,face_normals=np.array(normals),face_areas=np.array(facearea),owners=owners,neighbours=neighbours,face_owner_normal_distance=np.array(dist),cell_centers=centers)
    return j

def diagnostic(root,name):
    xy,tri,walls=cavity()
    if name=="quad_baseline":xy,tri,walls=of.quad_cavity(12)
    if name.startswith("quad_from_tri"):xy,tri,walls=quadrangulate(xy,tri,walls)
    j=of.setup(root,xy,tri,walls,1000.,{"kind":"diagnostic","profile":name},.02,split_axial=name=="tri_split" or name.endswith("_symmetry"))
    if name.endswith("_symmetry"):symmetry(root)
    if name=="tri_native_empty":j=native_mesh(root,xy,tri,walls)
    with np.load(root/"mesh.npz") as d:c=d["cell_centers"]
    x,y=c[:,0],c[:,1]
    if name in ("tri_diffusion","tri_vortex","tri_vortex_symmetry"):
        no_gravity(root)
        set_field(root,"T",of.TC+1-x,1)
    initial_vortex=None
    if name in ("tri_vortex","tri_vortex_symmetry"):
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
        elif name in ("tri_vortex","tri_vortex_symmetry"):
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
