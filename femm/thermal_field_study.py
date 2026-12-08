#!/usr/bin/env python3
"""Steady 2D heat-conduction FEM on the actual magnetic FEMM mesh.

Fixed electrical losses, no thermal feedback. Effective interior conductivity
represents gap exchange; NOT physical gas temperature, CFD or view factors.
Only the exterior metal surface exchanges heat with the ambient.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path
import subprocess
import sys
import geometry_study as gs

SB=5.670374419e-8
K0=273.15
CASES=(("circular","bonded",2),("circular","bonded",1),
       ("four_angles","bonded",2),("four_angles","bonded",1),
       ("four_angles","isolated",2))
SETTINGS={"ambient_C":25.0,"metal_k_W_mK":200.0,"cavity_k_W_mK":.026,
          "gap_h_reference_W_m2K":5.0,"h_out_W_m2K":10.0,
          "eps_conductor":.3,"eps_shell_inner":.3,"eps_shell_outer":.65,
          "gap_reference_conductor_C":105.0,"gap_reference_shell_C":95.0}
GROUPS=tuple(range(1,4))+tuple(range(11,14))+tuple(range(31,34))+tuple(range(41,44))

def key(shape,mode,h):return f"{shape}-{mode}-h{h}"

def job_for(shape,mode,h):
    assert (shape,mode,h) in CASES
    job=gs.make_job(shape,"row",mode,h)
    job["solver"].pop("external_probe_points_mm")
    job["solver"].update(heat_field_export=True,heat_air_mesh_mm=35 if h==2 else 17.5)
    return job

def gap_k(geom,settings=SETTINGS):
    # Exact resistance equivalence for the *reference circular* annulus.
    # Same effective k is used in both cross sections for controlled comparison.
    rc=geom["conductor_outer_diameter_mm"]/2000
    rs=geom["shell_outer_diameter_mm"]/2000-geom["shell_wall_mm"]/1000
    tc=settings["gap_reference_conductor_C"]+K0
    ts=settings["gap_reference_shell_C"]+K0
    denom=1/settings["eps_conductor"]+(rc/rs)*(1/settings["eps_shell_inner"]-1)
    hrad=SB*(tc+ts)*(tc*tc+ts*ts)/denom
    return (settings["gap_h_reference_W_m2K"]+hrad)*rc*math.log(rs/rc)

def mesh_geometry(xy,tri):
    import numpy as np
    p=xy[tri]
    x=p[:,:,0];y=p[:,:,1]
    twice=(x[:,1]-x[:,0])*(y[:,2]-y[:,0])-(x[:,2]-x[:,0])*(y[:,1]-y[:,0])
    assert np.all(np.isfinite(twice)) and np.all(np.abs(twice)>1e-15),"Degenerate triangles"
    area=np.abs(twice)/2
    gx=np.stack((y[:,1]-y[:,2],y[:,2]-y[:,0],y[:,0]-y[:,1]),axis=1)/twice[:,None]
    gy=np.stack((x[:,2]-x[:,1],x[:,0]-x[:,2],x[:,1]-x[:,0]),axis=1)/twice[:,None]
    return area,gx,gy

def exterior_edges(tri,groups):
    import numpy as np
    edges=np.sort(tri[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
    owner=np.repeat(groups,3)
    u,first,c=np.unique(edges,axis=0,return_index=True,return_counts=True)
    assert np.all((c==1)|(c==2)),"Non-manifold thermal mesh"
    return u[c==1],owner[first[c==1]]

def thermal_solve(xy,tri,k,q,edges,ambient,h,eps,exchange=None):
    """P1 Galerkin FEM; q is sampled at 3 interior quadrature points.
    Outer Robin convection + nonlinear radiation, Newton iterations.
    Coordinates metres; k W/(m K); q W/m³; depth 1 m.
    """
    import numpy as np
    from scipy.sparse import coo_matrix, bmat, eye
    from scipy.sparse.linalg import spsolve
    assert h>0 and 0<=eps<=1 and ambient>-K0
    area,gx,gy=mesh_geometry(xy,tri);n=len(xy)
    assert np.all(k>0) and np.all(q>=0) and q.shape==(len(tri),3)
    loc=area[:,None,None]*k[:,None,None]*(gx[:,:,None]*gx[:,None,:]+gy[:,:,None]*gy[:,None,:])
    ii=np.repeat(tri,3,axis=1).ravel();jj=np.tile(tri,(1,3)).ravel()
    K=coo_matrix((loc.ravel(),(ii,jj)),shape=(n,n)).tocsr()
    # N_i at the i-th point = 2/3, at the other two = 1/6.
    # Degree-2 quadrature conserves the integral of the quadratic source.
    f=np.zeros(n);np.add.at(f,tri.ravel(),(area[:,None]*(q.sum(axis=1)[:,None]+3*q)/18).ravel())
    edge_length=np.linalg.norm(xy[edges[:,1]]-xy[edges[:,0]],axis=1)
    assert np.all(edge_length>0) and len(edges)>0
    t=np.array([(1-math.sqrt(.6))/2,.5,(1+math.sqrt(.6))/2])
    N=np.stack((1-t,t),axis=1);w=np.array([5/18,8/18,5/18])
    we=edge_length[:,None]*w[None,:];ei=np.repeat(edges,2,axis=1).ravel();ej=np.tile(edges,(1,2)).ravel()
    ambientK=ambient+K0
    # Optional conservative surface-group radiation. S maps nodal
    # temperatures to surface-average temperatures. M maps blackbody
    # emissive powers to net outgoing group powers.
    if exchange is not None:
        S=exchange["surface_weights"];M=exchange["radiation_matrix"]
        assert S.shape[1]==n and M.shape==(S.shape[0],S.shape[0])
        assert np.allclose(np.asarray(S.sum(axis=1)).ravel(),1,rtol=0,atol=1e-12)
        assert np.allclose(M,M.T,rtol=1e-9,atol=1e-10)
        if exchange.get("open_radiation",False):
            assert np.min(M.sum(axis=1))>-1e-9
        else:assert np.max(np.abs(M.sum(axis=1)))<1e-9
    def internal(u):
        a=ambientK+S@u
        power=SB*(M@(a**4-ambientK**4))
        derivative=coo_matrix(M*(4*SB*a**3)[None,:]).tocsr()
        return power,derivative
    def boundary(u):
        rise=u[edges]@N.T;absolute=ambientK+rise
        # Difference of fourth powers factored to avoid cancellation.
        rad=eps*SB*rise*(absolute+ambientK)*(absolute**2+ambientK**2)
        conv=h*rise;deriv=h+4*eps*SB*absolute**3
        v=((conv+rad)*we)@N
        load=np.zeros(n);np.add.at(load,edges.ravel(),v.ravel())
        if exchange is not None:
            r,_=internal(u);load+=S.T@r
        jac=np.einsum("eq,qi,qj->eij",deriv*we,N,N)
        B=coo_matrix((jac.ravel(),(ei,ej)),shape=(n,n)).tocsr()
        return load,B,(conv*we).sum(axis=1),(rad*we).sum(axis=1)
    u=np.zeros(n);power=float(f.sum());limit=1e-8*max(1,power)
    for iteration in range(1,31):
        b,J,conv,rad=boundary(u);res=K@u+b-f
        if float(np.linalg.norm(res,np.inf))<limit and (iteration==1 or step<1e-7):break
        if exchange is None:
            delta=spsolve(K+J,-res)
        else:
            _,D=internal(u)
            # Low-rank Jacobian S^T D S without forming the dense
            # coupling between all boundary nodes.
            B=bmat([[K+J,S.T],[-D@S,eye(S.shape[0],format="csr")]],format="csr")
            delta=spsolve(B,np.r_[-res,np.zeros(S.shape[0])])[:n]
        assert np.all(np.isfinite(delta))
        # Backtracking guards high-temperature extrapolations.
        factor=1.;rn=np.linalg.norm(res)
        for _ in range(20):
            v=u+factor*delta
            if np.min(v)>-ambientK and np.max(v)<1000:
                bv,_,_,_=boundary(v)
                if np.linalg.norm(K@v+bv-f)<=rn*(1-1e-4*factor)+limit:break
            factor*=.5
        else:raise RuntimeError("Thermal Newton line search failed")
        u=v;step=float(np.max(np.abs(factor*delta)))
    else:raise RuntimeError("Thermal Newton did not converge")
    b,J,conv,rad=boundary(u);res=K@u+b-f
    assert np.min(u)>-1e-6,"Unphysical subambient temperature for positive sources"
    extra={}
    outgoing=0.
    if exchange is not None:
        p,_=internal(u)
        if exchange.get("open_radiation",False):
            outgoing=float(p.sum())
            assert outgoing>=-1e-7
            extra={"group_radiation_W_per_m":p}
        else:
            assert abs(float(p.sum()))<1e-7*max(1,float(np.abs(p).sum()))
            extra={"internal_radiation_W_per_m":p}
    assert abs(float(conv.sum()+rad.sum())+outgoing-power)<max(1e-4,1e-6*power)
    return {**extra,"T_C":u+ambient,"area_m2":area,"source_W_per_m":area*q.mean(axis=1),
            "conv_W_per_m":conv,"rad_W_per_m":rad,"edge_length_m":edge_length,
            "iterations":iteration,"residual_W_per_m":float(np.linalg.norm(res,np.inf))}

def load_mesh(folder,job,*,domain="abc"):
    """Read and validate all exported groups before selecting one thermal domain."""
    import numpy as np
    mode=job["electrical"]["mode"]
    nodes=np.loadtxt(folder/f"heat_nodes_{mode}.csv",delimiter=",",skiprows=1,ndmin=2)
    e=np.loadtxt(folder/f"heat_elements_{mode}.csv",delimiter=",",skiprows=1,ndmin=2)
    assert nodes.shape[1]==3 and e.shape[1]==12 and np.all(np.isfinite(nodes)) and np.all(np.isfinite(e))
    assert np.array_equal(nodes[:,0],np.arange(1,len(nodes)+1))
    assert np.array_equal(e[:,:5],e[:,:5].astype(np.int64)) and len(np.unique(e[:,0]))==len(e)
    grp=e[:,1].astype(int);ids=e[:,2:5].astype(int)-1
    ret=job.get("return_path") is not None
    assert domain in ("abc","abc_return","return") and (ret==(domain!="abc"))
    assert np.all(ids>=0) and np.all(ids<len(nodes)) and set(grp)<=set(GROUPS)|({20} if ret else set())
    expected_groups=set(range(1,4))|set(range(11,14))|set(range(41,44))
    if job["geometry"].get("conductor_shape","circular")=="circular":expected_groups|=set(range(31,34))
    if ret:expected_groups.add(20)
    assert set(grp)==expected_groups,"Missing interior regions"
    if ret:
        abc_ids=np.unique(ids[grp!=20]);g_ids=np.unique(ids[grp==20])
        assert not np.intersect1d(abc_ids,g_ids).size,"Return and phase thermal meshes share nodes"
        keep=(grp==20) if domain=="return" else (grp!=20)
        e=e[keep];grp=grp[keep];ids=ids[keep]
    used,inv=np.unique(ids.ravel(),return_inverse=True);xy=nodes[used,1:]*.001;tri=inv.reshape(-1,3)
    area,*_=mesh_geometry(xy,tri);assert np.allclose(area,e[:,5]*1e-6,rtol=1e-7,atol=1e-14)
    q=e[:,6:9];jq=e[:,9:12]
    assert np.all(q>=0) and np.all(jq>=0)
    assert np.all(q[grp>=30]==0) and np.all(jq[grp>=30]==0)
    return xy,tri,grp,area,q,jq

def group_stats(T,tri,area,mask):
    import numpy as np
    values=T[tri[mask]]
    mean=float(np.sum(area[mask]*values.mean(axis=1))/area[mask].sum())
    return {"min_C":float(values.min()),"mean_C":mean,"max_C":float(values.max()),
            "span_K":float(values.max()-values.min()),"area_mm2":float(area[mask].sum()*1e6)}

def analyze(folder,out,shape,mode,h):
    import numpy as np
    expected=job_for(shape,mode,h)
    subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(folder),"--check-only"],check=True)
    raw=gs.read(folder/"ipb_result.json");assert raw["job"]==expected
    refs={(r["region"],r["phase"]):r for r in raw["result"]["regions"]}
    xy,tri,grp,area,q,jq=load_mesh(folder,expected)
    edges,eg=exterior_edges(tri,grp)
    assert set(eg)=={11,12,13},"Thermal domain has an uncooled artificial cut or cavity boundary"
    # Each connected phase contains only its own groups; no external air.
    node_phase=np.zeros(len(xy),dtype=int)
    for ph in (1,2,3):
        ids=np.unique(tri[grp%10==ph])
        assert not np.any(node_phase[ids]);node_phase[ids]=ph
    assert np.all(node_phase>0)
    g=expected["geometry"];kgap=gap_k(g)
    # Per-phase outer boundary length must match shell perimeter (polygonal arc error).
    for ph in (1,2,3):
        length=float(np.linalg.norm(xy[edges[eg==10+ph,1]]-xy[edges[eg==10+ph,0]],axis=1).sum())
        assert abs(length/(math.pi*g["shell_outer_diameter_mm"]*.001)-1)<.002
    rows=[]
    for ph in (1,2,3):
        for group,region in ((ph,"main"),(10+ph,"shell")):
            mask=grp==group;a=area[mask];ref=refs[(region,"ABC"[ph-1])]
            power=float(np.dot(a,q[mask].mean(axis=1)));jp=float(np.dot(a,jq[mask].mean(axis=1)))
            err=abs(power-ref["P_W_per_m"])/ref["P_W_per_m"]
            independent=abs(power-jp)/max(1,power)
            assert abs(float(a.sum())*1e6/ref["area_mm2"]-1)<1e-4
            assert err<.001,f"Loss mapping vs FEMM block integral: {group}: {err}"
            assert independent<.001,f"Joule density from Pe versus J: {group}: {independent}"
            rows.append({"phase":"ABC"[ph-1],"region":region,"group":group,
                "FEMM_loss_W_per_m":ref["P_W_per_m"],"mapped_loss_W_per_m":power,
                "J_formula_loss_W_per_m":jp,"loss_mapping_relative_error":err,"J_formula_relative_error":independent})
    k=np.where(grp<20,SETTINGS["metal_k_W_mK"],np.where(grp<40,SETTINGS["cavity_k_W_mK"],kgap))
    sol=thermal_solve(xy,tri,k,q,edges,SETTINGS["ambient_C"],SETTINGS["h_out_W_m2K"],SETTINGS["eps_shell_outer"])
    T=sol["T_C"];balances=[]
    for r in rows:r.update(group_stats(T,tri,area,grp==r["group"]))
    for ph in (1,2,3):
        p=float(sol["source_W_per_m"][grp%10==ph].sum())
        cv=float(sol["conv_W_per_m"][eg==10+ph].sum());rd=float(sol["rad_W_per_m"][eg==10+ph].sum())
        err=abs(cv+rd-p)/max(1,p)
        assert err<1e-6
        balances.append({"phase":"ABC"[ph-1],"source_W_per_m":p,"outer_convection_W_per_m":cv,"outer_radiation_W_per_m":rd,"relative_residual":err})
    out.mkdir(parents=True,exist_ok=True)
    data={"schema":"ipb-thermal-field-v1","case":key(shape,mode,h),"job":expected,
          "settings":SETTINGS,"effective_gap_k_W_mK":kgap,"regions":rows,"phase_heat_balance":balances,
          "mesh":{"nodes":len(xy),"triangles":len(tri),"outer_edges":len(edges)},
          "newton_iterations":sol["iterations"],"max_nodal_residual_W_per_m":sol["residual_W_per_m"],
          "limitations":["fixed electrical losses at 105/95 C; no feedback",
                         "effective conductivity calibrated on circular reference, same value for both shapes",
                         "not actual gas temperature, no fluid motion or local view factors",
                         "constant outer h and emissivity, no solar, supports, mutual radiation or axial heat transport"]}
    gs.dump(out/"thermal-study.json",data)
    # Preserve numerical fields and raw mapping provenance; PNGs show actual P1 nodal fields.
    np.savez_compressed(out/"thermal-field.npz",xy_m=xy,triangles=tri,groups=grp,T_C=T,q_W_m3=q)
    render(xy,tri,grp,T,rows,out)
    lines=["# Fixed-loss 2D thermal field", "",f"Case {data['case']}; FEMM Joule loads at fixed material temperatures.",
        f"Effective interior gap conductivity {kgap:.6g} W/(m K); ambient 25 C, h_out 10 W/(m² K), emissivity .65.",
        "Effective gap field is not physical gas temperature. No electrothermal feedback.","",
        "| Phase | Region | Mapped loss W/m | Mean C | Min C | Max C | Span K |",
        "|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:lines.append(f"| {r['phase']} | {r['region']} | {r['mapped_loss_W_per_m']:.6g} | {r['mean_C']:.6f} | {r['min_C']:.6f} | {r['max_C']:.6f} | {r['span_K']:.6f} |")
    lines+=["",f"Max loss mapping error {100*max(r['loss_mapping_relative_error'] for r in rows):.6g}%; max phase heat balance residual {100*max(r['relative_residual'] for r in balances):.6g}%."]
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

def render(xy,tri,grp,T,rows,out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.tri as mt
    import numpy as np
    from matplotlib.colors import Normalize
    pts=xy*1000
    # Full thermal domain, identical color range across phases.
    fig,axs=plt.subplots(1,3,figsize=(13.5,4.8),layout="constrained")
    norm=Normalize(float(T.min()),float(T.max())+1e-9)
    for ph,ax in enumerate(axs,1):
        mask=grp%10==ph;t=tri[mask];u=np.unique(t);mesh=mt.Triangulation(pts[:,0],pts[:,1],t)
        plot=ax.tripcolor(mesh,T,shading="gouraud",cmap="inferno",norm=norm)
        ax.set(xlim=(pts[u,0].min()-20,pts[u,0].max()+20),ylim=(pts[u,1].min()-20,pts[u,1].max()+20),aspect="equal",title="Phase "+"ABC"[ph-1],xlabel="x, mm",ylabel="y, mm")
    fig.colorbar(plot,ax=axs,label="Temperature, °C",shrink=.76)
    fig.suptitle("Steady P1 temperature field — effective gap exchange, fixed FEMM losses")
    fig.savefig(out/"temperature.png",dpi=155);plt.close(fig)
    # Separate local metal gradients: each panel relative to its own mean.
    fig,axs=plt.subplots(2,3,figsize=(13.5,9),layout="constrained")
    for i,region in enumerate(("main","shell")):
        subset=[r for r in rows if r["region"]==region]
        bound=max(max(abs(r["min_C"]-r["mean_C"]),abs(r["max_C"]-r["mean_C"])) for r in subset)
        norm=Normalize(-max(bound,1e-8),max(bound,1e-8))
        for j,r in enumerate(subset):
            ax=axs[i,j];t=tri[grp==r["group"]];u=np.unique(t);mesh=mt.Triangulation(pts[:,0],pts[:,1],t)
            plot=ax.tripcolor(mesh,T-r["mean_C"],shading="gouraud",cmap="coolwarm",norm=norm)
            ax.set(xlim=(pts[u,0].min()-20,pts[u,0].max()+20),ylim=(pts[u,1].min()-20,pts[u,1].max()+20),aspect="equal",title=f"{region} {r['phase']}: mean {r['mean_C']:.2f} °C",xlabel="x, mm",ylabel="y, mm")
        fig.colorbar(plot,ax=axs[i,:],label="T − region mean, K",shrink=.76)
    fig.suptitle("Local temperature gradients in metal — separate scales for conductor and enclosure")
    fig.savefig(out/"metal-detail.png",dpi=155);plt.close(fig)

def summarize(root,out):
    rows=[]
    for s,m,h in CASES:
        name=key(s,m,h);data=gs.read(root/name/"thermal-study.json")
        assert data["schema"]=="ipb-thermal-field-v1" and data["job"]==job_for(s,m,h) and data["settings"]==SETTINGS
        assert len(data["regions"])==6 and len(data["phase_heat_balance"])==3
        rows.append(data)
    comparisons=[]
    for shape in ("circular","four_angles"):
        coarse,fine=[next(r for r in rows if r["case"]==key(shape,"bonded",h)) for h in (2,1)]
        errors=[]
        for a,b in zip(coarse["regions"],fine["regions"]):
            assert (a["phase"],a["region"])==(b["phase"],b["region"])
            errors.append({"phase":a["phase"],"region":a["region"],
                "mean_delta_K":abs(a["mean_C"]-b["mean_C"]),"max_delta_K":abs(a["max_C"]-b["max_C"]),
                "span_delta_K":abs(a["span_K"]-b["span_K"])})
        comparisons.append({"shape":shape,"coarse_mesh_mm":2,"fine_mesh_mm":1,"regions":errors})
    out.mkdir(parents=True,exist_ok=True)
    gs.dump(out/"study.json",{"schema":"ipb-thermal-field-study-v1","cases":rows,"mesh_comparisons":comparisons})
    lines=["# Steady fixed-loss thermal field — mesh study","",
        "Metal 2→1 mm; interior air 35→17.5 mm, same outer field boundary. Temperature differences are numerical sensitivity, not physical accuracy.","",
        "| Case | Max conductor °C | Max shell °C | Max local conductor span K | Max local shell span K |",
        "|---|---:|---:|---:|---:|"]
    for r in rows:
        a=[v for v in r["regions"] if v["region"]=="main"];b=[v for v in r["regions"] if v["region"]=="shell"]
        lines.append(f"| {r['case']} | {max(v['max_C'] for v in a):.6f} | {max(v['max_C'] for v in b):.6f} | {max(v['span_K'] for v in a):.6f} | {max(v['span_K'] for v in b):.6f} |")
    lines+=["","| Shape | Max mean temperature change K | Max peak temperature change K | Max local-span change K |","|---|---:|---:|---:|"]
    for c in comparisons:lines.append(f"| {c['shape']} | {max(r['mean_delta_K'] for r in c['regions']):.6g} | {max(r['max_delta_K'] for r in c['regions']):.6g} | {max(r['span_delta_K'] for r in c['regions']):.6g} |")
    report="\n".join(lines)+"\n";(out/"REPORT.md").write_text(report,encoding="utf-8");print(report,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("task",choices=("prepare","analyze","summarize"));p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path)
    p.add_argument("--shape",choices=("circular","four_angles"));p.add_argument("--mode",choices=("bonded","isolated"));p.add_argument("--mesh",type=int,choices=(1,2))
    a=p.parse_args()
    if a.task=="prepare":
        a.root.mkdir(parents=True,exist_ok=True);gs.dump(a.root/"job.json",job_for(a.shape,a.mode,a.mesh))
    elif a.task=="analyze":analyze(a.root,a.out,a.shape,a.mode,a.mesh)
    else:summarize(a.root,a.out)

if __name__=="__main__":main()
