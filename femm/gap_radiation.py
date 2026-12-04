"""Two-dimensional diffuse-gray enclosure, surface-group approximation.

A group is one L profile or the inner shell, or one circular conductor and
inner shell. Rays trace actual opaque cross-section contours; net radiation
is distributed uniformly over each group's FEM boundary. A group has one
surface-mean temperature and one radiosity, not a local angular flux field.
"""
import math
from geometry import four_angles, phase_centers

SB=5.670374419e-8
K0=273.15

def polygons(geometry):
    import numpy as np
    r=(geometry["shell_outer_diameter_mm"]/2-geometry["shell_wall_mm"])*.001
    a=np.arange(120)*2*np.pi/120
    circle=np.stack((np.cos(a),np.sin(a)),axis=1)
    if geometry.get("conductor_shape","circular")=="circular":
        return [geometry["conductor_outer_diameter_mm"]*.0005*circle,r*circle]
    profiles,_=four_angles(geometry,r*1000)
    return [np.array(p)*.001 for p,_ in profiles]+[r*circle]

def trace(geometry,angles=256,step=.035):
    """Lambertian rays after integrating the longitudinal direction.

    Position: 3-point Gauss quadrature per subdivided straight panel.
    Direction: equal-weight midpoints in sin(theta), i.e. cos(theta)/2.
    The first intersection includes self-occlusion and other profiles.
    """
    import numpy as np
    poly=polygons(geometry);count=len(poly);seg=[]
    for k,p in enumerate(poly):
        if np.sum(p[:,0]*np.roll(p[:,1],-1)-p[:,1]*np.roll(p[:,0],-1))<0:p=p[::-1]
        for a,b in zip(p,np.roll(p,-1,axis=0)):
            d=b-a;l=np.linalg.norm(d);n=max(1,math.ceil(l/step));u=d/l
            normal=np.array([u[1],-u[0]])*(1 if k<count-1 else -1)
            for i in range(n):seg.append((a+d*i/n,a+d*(i+1)/n,normal,k))
    a=np.array([s[0] for s in seg]);b=np.array([s[1] for s in seg]);v=b-a
    length=np.linalg.norm(v,axis=1);group=np.array([s[3] for s in seg]);normals=np.array([s[2] for s in seg])
    A=np.bincount(group,weights=length,minlength=count);W=np.zeros((count,count))
    u=(np.arange(angles)+.5)*2/angles-1
    for i in range(len(seg)):
        tangent=v[i]/length[i];normal=normals[i];d=np.sqrt(1-u*u)[:,None]*normal+u[:,None]*tangent
        den=d[:,0,None]*v[None,:,1]-d[:,1,None]*v[None,:,0];safe=np.where(abs(den)>1e-13,den,1.)
        for p0,w in zip(((1-math.sqrt(.6))/2,.5,(1+math.sqrt(.6))/2),(5/18,8/18,5/18)):
            p=a[i]+v[i]*p0;q=a-p
            dist=(q[:,0]*v[:,1]-q[:,1]*v[:,0])[None,:]/safe
            along=(q[None,:,0]*d[:,1,None]-q[None,:,1]*d[:,0,None])/safe
            valid=(abs(den)>1e-13)&(dist>1e-8)&(along>=-1e-10)&(along<=1+1e-10)
            dist=np.where(valid,dist,np.inf);hits=np.argmin(dist,axis=1)
            assert np.all(np.isfinite(dist[np.arange(angles),hits])),"A ray escaped the closed enclosure"
            W[group[i]]+=np.bincount(group[hits],minlength=count)*(w*length[i]/angles)
    assert np.max(np.abs(W.sum(axis=1)-A))<1e-10
    rec=float(np.max(np.abs(W-W.T))/A.min())
    assert rec<.005,f"Raw ray reciprocity error {rec}"
    return A,W,rec

def corrected_view(A,W,target):
    """Symmetrically balance exchanged lengths, preserving nonnegativity.
    Target is the actual FE surface length. Record the size of correction.
    """
    import numpy as np
    assert np.max(np.abs(target/A-1))<.002
    S=(W+W.T)/2
    for _ in range(1000):
        current=S.sum(axis=1)
        if np.max(np.abs(current/target-1))<1e-12:break
        f=np.sqrt(target/current);S=f[:,None]*S*f[None,:]
    else:raise RuntimeError("View-factor balancing did not converge")
    F=S/target[:,None]
    corr=float(np.max(np.abs(F-W/A[:,None])))
    assert corr<.01 and np.min(F)>=0
    assert np.max(np.abs(F.sum(axis=1)-1))<1e-11
    assert np.max(np.abs(target[:,None]*F-(target[:,None]*F).T))<1e-10
    return F,corr

def radiosity_matrix(A,F,eps):
    """Net outgoing power = M sigma T^4 (surface lengths for unit depth)."""
    import numpy as np
    e=np.array(eps)
    assert np.all(e>0) and np.all(e<=1)
    eye=np.eye(len(A))
    M=A[:,None]*(eye-F)@np.linalg.solve(eye-(1-e)[:,None]*F,np.diag(e))
    assert np.max(np.abs(M-M.T))<1e-9 and np.max(np.abs(M.sum(axis=1)))<1e-9
    assert np.min(np.linalg.eigvalsh((M+M.T)/2))>-1e-9
    assert np.max(M-np.diag(np.diag(M)))<1e-9
    return M

def interfaces(xy,tri,grp,geometry):
    """Identify *only* metal-to-connected-gap interfaces; not outer shell
    or closed central cavity. Surface mean uses FE linear-edge weights.
    """
    import numpy as np
    from scipy.sparse import coo_matrix
    edges=np.sort(tri[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
    owner=np.repeat(grp,3)
    u,inv,c=np.unique(edges,axis=0,return_inverse=True,return_counts=True)
    assert np.all((c==1)|(c==2))
    order=np.argsort(inv,kind="stable");starts=np.r_[0,np.cumsum(c)[:-1]];idx=np.flatnonzero(c==2)
    a=owner[order[starts[idx]]];b=owner[order[starts[idx]+1]]
    metal=np.minimum(a,b);air=np.maximum(a,b)
    mask=(metal<20)&(air==40+metal%10)
    edge=u[idx[mask]];metal=metal[mask]
    length=np.linalg.norm(xy[edge[:,1]]-xy[edge[:,0]],axis=1)
    centers=phase_centers(geometry,geometry["shell_outer_diameter_mm"]/2)
    is_angles=geometry.get("conductor_shape","circular")=="four_angles"
    ng=5 if is_angles else 2
    mid=xy[edge].mean(axis=1);surface=np.zeros(len(edge),dtype=int)
    labels=[]
    for ph,(cx,cy) in enumerate(centers,1):
        main=metal==ph;shell=metal==10+ph
        surface[shell]=(ph-1)*ng+ng-1
        if is_angles:
            x=mid[:,0]-cx*.001;y=mid[:,1]-cy*.001
            for k,(sx,sy) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
                surface[main&(sx*x>0)&(sy*y>0)]=(ph-1)*ng+k
            labels.extend([f"{'ABC'[ph-1]}-{z}" for z in ("NE","NW","SW","SE","shell_inner")])
        else:
            surface[main]=(ph-1)*ng;labels.extend([f"{'ABC'[ph-1]}-main",f"{'ABC'[ph-1]}-shell_inner"])
    A=np.bincount(surface,weights=length,minlength=3*ng)
    assert np.all(A>0)
    weight=length/(2*A[surface])
    S=coo_matrix((np.repeat(weight,2),(np.repeat(surface,2),edge.ravel())),shape=(len(A),len(xy))).tocsr()
    assert np.max(np.abs(np.asarray(S.sum(axis=1)).ravel()-1))<1e-12
    return S,A,labels,ng

def build(xy,tri,grp,geometry,settings,raw=None):
    import numpy as np
    from scipy.linalg import block_diag
    S,A,labels,ng=interfaces(xy,tri,grp,geometry)
    if ng==5:
        if raw is None:raw=trace(geometry)
        nominal,W,rec=raw
    else:
        rec=0.
    Ms=[];Fs=[];corrections=[]
    for ph in range(3):
        area=A[ng*ph:ng*(ph+1)]
        if ng==2:
            assert 0<area[0]<area[1]
            F=np.array([[0.,1.],[area[0]/area[1],1-area[0]/area[1]]]);corr=0.
        else:F,corr=corrected_view(nominal,W,area)
        eps=[settings["eps_conductor"]]*(ng-1)+[settings["eps_shell_inner"]]
        Ms.append(radiosity_matrix(area,F,eps));Fs.append(F.tolist());corrections.append(corr)
    return {"surface_weights":S,"radiation_matrix":block_diag(*Ms),
            "labels":labels,"lengths_m":A.tolist(),"view_factors_by_phase":Fs,
            "raw_reciprocity_error":rec,"max_view_factor_correction":max(corrections),
            "groups_per_phase":ng}
