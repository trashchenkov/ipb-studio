#!/usr/bin/env python3
"""Independent finite-volume Boussinesq calculation using OpenFOAM v1912.

Use the same nominal IPB boundaries as the earlier P2 Galerkin pilot.
The virtual dimensional scales reproduce Ra and Pr, not actual air
properties or temperatures in an operating bus. No FEMM coupling yet.
"""
from __future__ import annotations
import argparse
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np
import geometry_study as gs
import gap_flow as gf
import natural_convection_study as prior

SOLVER="buoyantBoussinesqPimpleFoam"
RA=10000.
PR=.71
DEPTH=.05
TC=300.
TH=301.
BETA=.001
GRAVITY=1000.  # beta * (TH-TC) * g = 1; L=1, free-fall U=1.
CASES=("cavity-1000","cavity-10000","circular-coarse","circular-fine","four_angles-coarse","four_angles-fine")
P2_RUN=47428978954
P2_FINE_CIRCULAR=22.744432165455883
P2_COARSE_CIRCULAR=23.098454495589774

def header(cls,obj,location=None):
    return ("FoamFile\n{\n    version 2.0;\n    format ascii;\n    class "+cls+";\n"
            +(f'    location "{location}";\n' if location else "")+"    object "+obj+";\n}\n")

def put(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(content,encoding="ascii")

def number(v):return format(float(v),".16g")
def vector(v):return "("+" ".join(number(x) for x in v)+")"
def foam_list(items):return str(len(items))+"\n(\n"+"\n".join(items)+"\n)\n"
def face(v):return str(len(v))+"("+" ".join(str(int(x)) for x in v)+")"

def refine(xy,tri,boundary):
    """Uniform four-way refinement retaining the identical polygon walls."""
    xy=np.asarray(xy,float);points=xy.tolist();mid={}
    def m(a,b):
        key=tuple(sorted((int(a),int(b))))
        if key not in mid:
            mid[key]=len(points);points.append(((xy[key[0]]+xy[key[1]])/2).tolist())
        return mid[key]
    cells=[]
    for a,b,c in tri:
        x,y,z=m(a,b),m(b,c),m(c,a)
        cells.extend(((a,x,z),(x,b,y),(z,y,c),(x,y,z)))
    walls={k:np.array([(u,m(u,v)) for u,v in es]+[(m(u,v),v) for u,v in es],dtype=int).reshape(-1,2)
           for k,es in boundary.items()}
    return np.array(points),np.array(cells,dtype=int),walls

def planar_case(name):
    assert name in CASES
    if name.startswith("cavity"):
        ra=float(name.split("-")[-1]);xy,tri=gf.cavity_mesh(40)
        e=gf.boundary_edges(tri)
        hot=np.all(xy[e,0]==0,axis=1);cold=np.all(xy[e,0]==1,axis=1)
        walls={"hot":e[hot],"cold":e[cold],"insulated":e[~(hot|cold)]}
        meta={"kind":"benchmark","reference_Nu":prior.BENCH[int(ra)][1]}
    else:
        shape,level=name.rsplit("-",1);g,ri,ro,scale=prior.source(shape)
        xy,tri,hot,cold=prior.make_gap(shape,level,g,ri,ro)
        # Cell-centred FV has fewer local degrees of freedom than P2.
        # Refine each of the earlier P1 triangulations once without
        # moving any original polygonal boundary.
        xy,tri,walls=refine(xy,tri,{"hot":hot,"cold":cold})
        ra=RA;meta={"kind":"dimensionless_gap_pilot","shape":shape,"mesh_size":level,
                    "geometry":g,"physical_scale_estimate":scale,
                    "source_run_id":prior.SOURCE_RUN,"source_commit_sha":prior.SOURCE_SHA,
                    "reference_p2_run_id":P2_RUN}
        if shape=="circular":meta["analytic_conduction_flux"]=2*math.pi/math.log(ro/ri)
    return xy,tri,walls,ra,meta

def mesh(root,xy,tri,walls,split_axial=False):
    """Write OpenFOAM polyMesh directly, one prism per planar triangle.

    Face ordering: all internal faces first, then contiguous patches.
    The lower cell index owns an internal face, normal points out of owner.
    Both axial faces form a single empty patch. No axial transport.
    """
    xy=np.asarray(xy,float);tri=np.asarray(tri,int).copy()
    p=xy[tri]
    # Both triangles and the orthogonal quadrilaterals of the
    # diagnostic cavity are convex, with exact centroid from vertices.
    assert tri.shape[1] in (3,4)
    twice=np.sum(p[:,:,0]*np.roll(p[:,:,1],-1,axis=1)-p[:,:,1]*np.roll(p[:,:,0],-1,axis=1),axis=1)
    assert np.all(abs(twice)>1e-13)
    rev=twice<0;tri[rev]=tri[rev][:,::-1]
    area=np.abs(twice)/2
    marks={}
    for k,edges in walls.items():
        for e in edges:
            key=tuple(sorted(map(int,e)));assert key not in marks;marks[key]=k
    n=len(xy);N=len(tri)
    pt=np.vstack([np.column_stack([xy,np.zeros(n)]),np.column_stack([xy,np.full(n,DEPTH)])])
    axial=("front","back") if split_axial else ("frontAndBack",)
    sides={};internal=[];boundary={k:[] for k in (*walls,*axial)}
    for i,cell in enumerate(tri):
        boundary[axial[0]].append((cell[::-1].tolist(),i))
        boundary[axial[-1]].append(((cell+n).tolist(),i))
        for u,v in zip(cell,np.roll(cell,-1)):
            key=tuple(sorted((int(u),int(v))));f=[u,v,v+n,u+n]
            if key in sides:
                of,j=sides.pop(key)
                assert key not in marks and j<i
                assert of==[v,u,u+n,v+n],"Inconsistent shared edge orientation"
                internal.append((of,j,i))
            else:sides[key]=(f,i)
    assert set(sides)==set(marks),"Lost boundary, non-manifold or spurious edge"
    for key,(f,i) in sides.items():boundary[marks[key]].append((f,i))
    # OpenFOAM LDU addressing requires upper-triangular face ordering.
    internal.sort(key=lambda entry:(entry[1],entry[2]))
    faces=[f for f,_,_ in internal];owners=[i for _,i,_ in internal];neighbours=[j for _,_,j in internal]
    patches={};entries=[]
    for k,items in boundary.items():
        start=len(faces);faces.extend(f for f,_ in items);owners.extend(i for _,i in items)
        typ="empty" if k in axial else "wall"
        entries.append(f"{k}\n{{\n    type {typ};\n    nFaces {len(items)};\n    startFace {start};\n}}")
        patches[k]={"start":start,"count":len(items)}
    assert len(faces)==len(owners) and len(owners)-len(neighbours)==sum(p["count"] for p in patches.values())
    # Verify closed cells, correct face orientation and positive signed volume.
    p=xy[tri];nxt=np.roll(p,-1,axis=1)
    cross=p[:,:,0]*nxt[:,:,1]-p[:,:,1]*nxt[:,:,0]
    centroid=np.sum((p+nxt)*cross[:,:,None],axis=1)/(3*cross.sum(axis=1)[:,None])
    centers=np.column_stack([centroid,np.full(N,DEPTH/2)])
    closure=np.zeros((N,3));volume=np.zeros(N);normals=[];lengths=[];distances=[]
    for k,f in enumerate(faces):
        p=pt[f];normal=np.cross(p,np.roll(p,-1,axis=0)).sum(axis=0)/2
        fc=p.mean(axis=0);i=owners[k]
        assert np.dot(normal,fc-centers[i])>0
        closure[i]+=normal;volume[i]+=np.dot(normal,fc)/3
        if k<len(neighbours):
            j=neighbours[k];assert np.dot(normal,centers[j]-fc)>0
            closure[j]-=normal;volume[j]-=np.dot(normal,fc)/3
        size=np.linalg.norm(normal);normals.append(normal/size);lengths.append(size)
        distances.append(float(np.dot(normal/size,fc-centers[i])))
    assert np.max(np.linalg.norm(closure,axis=1))<1e-10
    assert np.allclose(volume,area*DEPTH,rtol=1e-8,atol=1e-12)
    m=root/"constant/polyMesh"
    for name,cls,items in (
        ("points","vectorField",[vector(v) for v in pt]),
        ("faces","faceList",[face(v) for v in faces]),
        ("owner","labelList",[str(i) for i in owners]),
        ("neighbour","labelList",[str(i) for i in neighbours]),
        ("boundary","polyBoundaryMesh",entries)):
        put(m/name,header(cls,name,"constant/polyMesh")+foam_list(items))
    # Store exactly the written face order and geometry for postprocessing.
    np.savez_compressed(root/"mesh.npz",xy=xy,tri=tri,cell_area=area,
                       face_normals=np.array(normals),face_areas=np.array(lengths),owners=np.array(owners),neighbours=np.array(neighbours),
                       face_owner_normal_distance=np.array(distances),cell_centers=centers)
    return {"cells":N,"points_2d":n,"internal_faces":len(internal),"patches":patches,
            "area_normalized":float(area.sum()),"depth_virtual_m":DEPTH}

def field(root,name,cls,dim,initial,patches,conditions):
    b=[]
    for k in patches:
        v="type empty;" if k in ("frontAndBack","front","back") else conditions(k)
        b.append(k+"\n{\n"+v+"\n}\n")
    put(root/"0"/name,header(cls,name,"0")+f"dimensions {dim};\ninternalField uniform {initial};\nboundaryField\n{{\n"+"".join(b)+"}\n")

def control(root,end,dt):
    put(root/"system/controlDict",header("dictionary","controlDict","system")+f"""application {SOLVER};
startFrom latestTime;
startTime 0;
stopAt endTime;
endTime {end};
deltaT {min(.001,dt)};
adjustTimeStep yes;
maxCo 0.25;
maxDeltaT {dt};
writeControl adjustableRunTime;
writeInterval 10;
purgeWrite 5;
writeFormat ascii;
writePrecision 12;
writeCompression off;
timeFormat general;
timePrecision 10;
runTimeModifiable false;
// No function objects: distro v1912 can fail dictionary SHA1 hashing.
// Wall-normal gradients are reconstructed from the actual written T field.
""")

def setup(root,xy,tri,walls,ra,meta,dt=.05,split_axial=False,*,pr=PR):
    assert math.isfinite(pr) and pr>0 and math.isfinite(ra) and ra>0
    root.mkdir(parents=True,exist_ok=False)
    m=mesh(root,xy,tri,walls,split_axial=split_axial);nu=math.sqrt(pr/ra);alpha=nu/pr
    j={"schema":"ipb-openfoam-gap-job-v1","solver":SOLVER,"openfoam_version":os.environ.get("IPB_OPENFOAM_VERSION","1912"),"Ra":ra,"Pr":pr,
       "nu_virtual_m2_s":nu,"alpha_virtual_m2_s":alpha,"g_virtual_m_s2":GRAVITY,"beta_virtual_per_K":BETA,
       "cold_virtual_K":TC,"hot_virtual_K":TH,"reference_length_virtual_m":1.,
       "max_delta_t":dt,**m,**meta}
    assert math.isclose(GRAVITY*BETA*(TH-TC)/(nu*alpha),ra)
    gs.dump(root/"job.json",j)
    p=m["patches"]
    field(root,"U","volVectorField","[0 1 -1 0 0 0 0]","(0 0 0)",p,lambda k:"type fixedValue; value uniform (0 0 0);")
    field(root,"T","volScalarField","[0 0 0 1 0 0 0]","300.5",p,
          lambda k:f"type fixedValue; value uniform {TH if k=='hot' else TC};" if k in ("hot","cold") else "type zeroGradient;")
    field(root,"p_rgh","volScalarField","[0 2 -2 0 0 0 0]","0",p,lambda k:"type fixedFluxPressure; value uniform 0;")
    for name in ("alphat","nut"):
        field(root,name,"volScalarField","[0 2 -1 0 0 0 0]","0",p,lambda k:"type calculated; value uniform 0;")
    const=root/"constant"
    put(const/"g",header("uniformDimensionedVectorField","g","constant")+f"dimensions [0 1 -2 0 0 0 0];\nvalue (0 {-GRAVITY} 0);\n")
    put(const/"transportProperties",header("dictionary","transportProperties","constant")+f"""transportModel Newtonian;
nu [0 2 -1 0 0 0 0] {number(nu)};
beta [0 0 0 -1 0 0 0] {BETA};
TRef [0 0 0 1 0 0 0] 300.5;
Pr [0 0 0 0 0 0 0] {pr};
Prt [0 0 0 0 0 0 0] 0.85;
""")
    put(const/"turbulenceProperties",header("dictionary","turbulenceProperties","constant")+"simulationType laminar;\n")
    put(const/"radiationProperties",header("dictionary","radiationProperties","constant")+"radiationModel none;\nradiation off;\n")
    put(root/"system/fvSchemes",header("dictionary","fvSchemes","system")+"""ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes
{
    default none;
    div(phi,U) bounded Gauss upwind;
    div(phi,T) bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited 0.3333333333; }
interpolationSchemes { default linear; }
snGradSchemes { default limited 0.3333333333; }
fluxRequired { default no; p_rgh; }
""")
    put(root/"system/fvSolution",header("dictionary","fvSolution","system")+"""solvers
{
    p_rgh { solver PCG; preconditioner DIC; tolerance 1e-10; relTol 0.01; }
    p_rghFinal { $p_rgh; relTol 0; }
    "(U|T)" { solver PBiCGStab; preconditioner DILU; tolerance 1e-10; relTol 0.01; }
    "(U|T)Final" { $U; relTol 0; }
}
PIMPLE
{
    momentumPredictor no;
    nOuterCorrectors 1;
    nCorrectors 3;
    nNonOrthogonalCorrectors 2;
    pRefCell 0;
    pRefValue 0;
}
relaxationFactors { equations { ".*" 1; } }
""")
    control(root,120,dt)
    return j

def command(root,args,log):
    print("Run",args,flush=True)
    with (root/log).open("w",encoding="utf-8") as f:
        p=subprocess.run([*args,"-case",str(root.resolve())],stdout=f,stderr=subprocess.STDOUT)
    s=(root/log).read_text(errors="replace")
    if p.returncode!=0:print("First solver steps:",s[:6500],flush=True)
    print(s[-3500:],flush=True)
    assert p.returncode==0 and "FOAM FATAL" not in s,(args,p.returncode)
    return s

def strip(s):
    return re.sub(r"//[^\n]*|/\*.*?\*/","",s,flags=re.S)

FLOAT=r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
def parse_value(s,key,n,components):
    """Strict parser for the ASCII uniform/nonuniform fields emitted here."""
    m=re.search(r"\b"+re.escape(key)+r"\s+(uniform|nonuniform)\s+(.+?);",s,flags=re.S)
    if not m:raise ValueError("Missing field "+key)
    typ,raw=m.groups()
    if typ=="uniform":
        a=np.array([float(v) for v in re.findall(FLOAT,raw)])
        assert a.size==components
        return np.tile(a,(n,1))
    a=re.fullmatch(r"List<(scalar|vector)>\s+(\d+)\s*\((.*)\)\s*",raw,flags=re.S)
    assert a and int(a.group(2))==n,("Bad list",key,n,raw[:80])
    values=np.array([float(v) for v in re.findall(FLOAT,a.group(3))])
    assert values.size==n*components and np.all(np.isfinite(values))
    return values.reshape(n,components)

def boundary_values(s,patch,n,components=3):
    m=re.search(r"(?m)^\s*"+re.escape(patch)+r"\s*\{([^{}]*)\}",s,flags=re.S)
    assert m,("Missing gradient patch",patch)
    return parse_value(m.group(1),"value",n,components)

def time_dirs(root):
    times=[]
    for p in root.iterdir():
        if p.is_dir():
            try:t=float(p.name)
            except ValueError:continue
            if t>0:times.append((t,p))
    return sorted(times)

def wall_flux(root,j,T,field_text,patch):
    """Discrete fixedValue boundary flux for an uncoupled planar wall.

    The patch delta is the normal projection of face centre minus cell
    centre. Uncoupled walls have no nonorthogonal correction. With
    constant alpha, no wall velocity and prescribed wall temperature,
    the discrete diffusive heat flow is proportional to (Tw-Tcell)/d_n.
    Integrate per unit virtual depth and divide by deltaT=1 K.
    """
    with np.load(root/"mesh.npz",allow_pickle=False) as data:
        fa,owners,dist=[data[k] for k in ("face_areas","owners","face_owner_normal_distance")]
    v=j["patches"][patch];a,b=v["start"],v["start"]+v["count"]
    wall=boundary_values(field_text,patch,v["count"],1)[:,0]-TC
    expected=TH-TC if patch=="hot" else 0.
    assert np.allclose(wall,expected,rtol=0,atol=1e-8)
    assert np.all(dist[a:b]>0)
    return float(np.dot((wall-T[owners[a:b]])/dist[a:b],fa[a:b])/DEPTH)

def snapshot(root,j,t,p):
    n=j["cells"]
    with np.load(root/"mesh.npz",allow_pickle=False) as data:area=data["cell_area"]
    field_text=strip((p/"T").read_text())
    T=parse_value(field_text,"internalField",n,1)[:,0]-TC
    U=parse_value(strip((p/"U").read_text()),"internalField",n,3)
    assert np.max(np.abs(U[:,2]))<1e-8 and np.all(np.isfinite(T)) and np.all(np.isfinite(U))
    hot,cold=wall_flux(root,j,T,field_text,"hot"),-wall_flux(root,j,T,field_text,"cold")
    assert hot>0 and cold>0 and math.isfinite(hot+cold)
    return {"time_freefall":t,"hot_flux":hot,"cold_flux":cold,
            "balance_relative":abs(hot-cold)/max(hot,cold),
            "temperature_min":float(T.min()),"temperature_max":float(T.max()),
            "velocity_max_freefall":float(np.linalg.norm(U,axis=1).max()),
            "temperature_integral":float(np.dot(T,area))},T,U

def assess(root,j):
    snaps=[snapshot(root,j,t,p) for t,p in time_dirs(root)[-3:]]
    assert len(snaps)==3
    a,T,U=snaps[-1]
    with np.load(root/"mesh.npz",allow_pickle=False) as d:area=d["cell_area"]
    def norm(v):return math.sqrt(float(np.sum(area*np.sum(v*v,axis=1))))
    du=max(norm(U-v)/max(1e-10,norm(U)) for _,_,v in snaps[:-1])
    dT=max(float(np.max(np.abs(T-v))) for _,v,_ in snaps[:-1])
    dq=max(abs(a["hot_flux"]/r["hot_flux"]-1) for r,_,_ in snaps[:-1])
    b=max(r["balance_relative"] for r,_,_ in snaps)
    bounds=all(-.005<=r["temperature_min"]<=r["temperature_max"]<=1.005 for r,_,_ in snaps)
    steady=dq<.01 and dT<.005 and du<.02
    accepted=steady and b<.01 and bounds
    check={"hot_flux_max_relative_change":dq,"max_temperature_change":dT,"velocity_L2_relative_change":du,
           "max_wall_heat_balance_relative":b,"bounded_temperature":bounds,"steady_screen_passed":steady,"accepted":accepted}
    return [r for r,_,_ in snaps],check,T,U

def render(root,out,T,U):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.tri as mt
    with np.load(root/"mesh.npz",allow_pickle=False) as d:xy=d["xy"];tri=d["tri"]
    m=mt.Triangulation(xy[:,0],xy[:,1],tri)
    fig,axs=plt.subplots(1,2,figsize=(10,4.8),layout="constrained")
    for ax,v,title,cmap in zip(axs,[T,np.linalg.norm(U,axis=1)],["Dimensionless temperature","Speed / free-fall velocity"],["inferno","viridis"]):
        im=ax.tripcolor(m,facecolors=v,shading="flat",cmap=cmap)
        fig.colorbar(im,ax=ax,shrink=.8);ax.set(aspect="equal",title=title,xlabel="x / L",ylabel="y / L")
    mid=xy[tri].mean(axis=1);i=np.arange(0,len(tri),max(1,len(tri)//300))
    axs[1].quiver(mid[i,0],mid[i,1],U[i,0],U[i,1],color="white",alpha=.8,scale_units="width",scale=12)
    fig.savefig(out/"flow.png",dpi=150);plt.close(fig)

def quad_cavity(n):
    xy=np.array([(i/n,j/n) for j in range(n+1) for i in range(n+1)])
    cells=[]
    for j in range(n):
        for i in range(n):
            a=j*(n+1)+i;cells.append([a,a+1,a+n+2,a+n+1])
    walls={"hot":np.array([(j*(n+1),(j+1)*(n+1)) for j in range(n)]),
           "cold":np.array([(j*(n+1)+n,(j+1)*(n+1)+n) for j in range(n)]),
           "insulated":np.array([(i,i+1) for i in range(n)]+[(n*(n+1)+i,n*(n+1)+i+1) for i in range(n)])}
    return xy,np.array(cells),walls

def smoke_suite(root):
    """Independent orthogonal baseline, then the triangular mesh adapter.
    Keep both logs, even if the second case fails.
    """
    root.mkdir(parents=True,exist_ok=False)
    xy,cells,walls=quad_cavity(12)
    p=root/"orthogonal"
    j=setup(p,xy,cells,walls,1000.,{"kind":"orthogonal-smoke"},.02)
    assert "Mesh OK." in command(p,["checkMesh"],"checkMesh.log")
    control(p,10,.02);command(p,[SOLVER],"smoke.log")
    ts=time_dirs(p);assert ts and abs(ts[-1][0]-10)<1e-8
    a,_,_=snapshot(p,j,*ts[-1]);assert -.005<=a["temperature_min"]<=a["temperature_max"]<=1.005
    print("Orthogonal smoke",a,flush=True)
    gs.dump(p/"snapshot.json",a)
    run("cavity-1000",root/"triangular",None,.02,True)

def run(name,root,out,dt=.05,smoke=False):
    xy,tri,walls,ra,meta=planar_case(name)
    if smoke:
        xy,tri=gf.cavity_mesh(8);e=gf.boundary_edges(tri);h=np.all(xy[e,0]==0,axis=1);c=np.all(xy[e,0]==1,axis=1)
        walls={"hot":e[h],"cold":e[c],"insulated":e[~(h|c)]};ra=1000.;meta={"kind":"smoke"}
    j=setup(root,xy,tri,walls,ra,meta,dt)
    s=command(root,["checkMesh"],"checkMesh.log")
    assert "Mesh OK." in s and "Failed" not in s
    if smoke:
        # A real short transient checks field output and boundary fluxes.
        control(root,10,dt);command(root,[SOLVER],"smoke.log")
        times=time_dirs(root);assert times and abs(times[-1][0]-10)<1e-8
        a,_,_=snapshot(root,j,*times[-1]);print("Smoke snapshot",a,flush=True)
        return
    for end in (120,240,360):
        control(root,end,dt)
        command(root,[SOLVER],f"solve-{end}.log")
        times=time_dirs(root)
        assert times and abs(times[-1][0]-end)<1e-6
        hist,checks,T,U=assess(root,j)
        print("Screen",checks,flush=True)
        if checks["accepted"]:break
    out.mkdir(parents=True,exist_ok=False)
    r={"schema":"ipb-openfoam-gap-result-v1","case":name,"job":j,"snapshots":hist,"checks":checks,
       "final_time":hist[-1]["time_freefall"],"openfoam_solver":SOLVER}
    if meta["kind"]=="benchmark":
        r["Nu_relative_error"]=abs(hist[-1]["hot_flux"]/meta["reference_Nu"]-1)
        r["benchmark_passed"]=checks["accepted"] and r["Nu_relative_error"]<.03
    if "analytic_conduction_flux" in meta:
        r["enhancement_vs_analytic_conduction"]=hist[-1]["hot_flux"]/meta["analytic_conduction_flux"]
        r["relative_difference_vs_P2_fine"]=abs(hist[-1]["hot_flux"]/P2_FINE_CIRCULAR-1)
    gs.dump(out/"result.json",r)
    shutil.copy2(root/"job.json",out/"job.json")
    shutil.copy2(root/"mesh.npz",out/"mesh.npz")
    np.savez_compressed(out/"field.npz",theta=T,U=U)
    render(root,out,T,U)
    print(r,flush=True)

def summary(root,out):
    rows=[gs.read(root/c/"result.json") for c in CASES];checks=[]
    for c,r in zip(CASES,rows):
        assert r["case"]==c and r["schema"]=="ipb-openfoam-gap-result-v1"
        assert r["job"]["solver"]==SOLVER
        assert len(r["snapshots"])==3 and r["final_time"]==r["snapshots"][-1]["time_freefall"]
    for shape in ("circular","four_angles"):
        a,b=[next(r for r in rows if r["case"]==shape+"-"+v) for v in ("coarse","fine")]
        err=abs(a["snapshots"][-1]["hot_flux"]/b["snapshots"][-1]["hot_flux"]-1)
        checks.append({"shape":shape,"mesh_flux_relative_change":err,
                       "passes_mesh_screen":err<.03 and a["checks"]["accepted"] and b["checks"]["accepted"]})
    data={"schema":"ipb-openfoam-gap-study-v1","cases":rows,"mesh_comparisons":checks,
          "all_benchmarks_passed":all(r.get("benchmark_passed",False) for r in rows[:2]),
          "limitations":["virtual dimensional parameters reproduce Ra and Pr only",
                         "laminar 2D unsteady Boussinesq, isothermal walls; no CHT, no radiation, no full-scale or FEMM feedback",
                         "cell-centred FV; discrete wall heat flux reconstructed from actual T and mesh; 3 last snapshots screen, not a proof of stability",
                         "non-converged/bounds-failed results retained as diagnostics, not accepted coefficients"]}
    out.mkdir(parents=True,exist_ok=True);gs.dump(out/"study.json",data)
    versions={r["job"].get("openfoam_version","1912") for r in rows};assert len(versions)==1
    lines=["# OpenFOAM independent gap-convection pilot","",
        f"OpenFOAM v{next(iter(versions))}, buoyantBoussinesqPimpleFoam, laminar, same nominal polygons as P2 study. Artificial Ra=10000 for gaps.","",
        "| Case | Cells | Final time | Hot Q/(k dT) | Cold Q/(k dT) | Accepted screen | Nu reference error % |",
        "|---|---:|---:|---:|---:|---|---:|"]
    for r in rows:
        a=r["snapshots"][-1]
        err=f"{100*r['Nu_relative_error']:.5g}" if "Nu_relative_error" in r else "n/a"
        lines.append(f"| {r['case']} | {r['job']['cells']} | {r['final_time']} | {a['hot_flux']:.6g} | {a['cold_flux']:.6g} | {r['checks']['accepted']} | {err} |")
    lines+=["","| Shape | Mesh flux change % | Passed 3% screen |","|---|---:|---|"]
    for c in checks:lines.append(f"| {c['shape']} | {100*c['mesh_flux_relative_change']:.5g} | {c['passes_mesh_screen']} |")
    circ=next(r for r in rows if r["case"]=="circular-fine")
    lines+=["",f"Circular fine: difference vs earlier P2 fine Q = {100*circ['relative_difference_vs_P2_fine']:.5g}%.",
             "Previous four-angle P2 result is rejected; no agreement claim is made with it.",
             "A successful workflow may contain rejected physical/numerical screens; consult the table. Do not apply the pilot heat-transfer values to operating IPB."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=("smoke","run","summarize"));p.add_argument("--case",choices=CASES,default="cavity-1000");p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path);p.add_argument("--dt",type=float,default=.05);a=p.parse_args()
    if a.task=="summarize":summary(a.root,a.out)
    elif a.task=="smoke":smoke_suite(a.root)
    else:run(a.case,a.root,a.out,a.dt)
