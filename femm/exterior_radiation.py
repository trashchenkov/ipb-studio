"""External diffuse-gray radiation between circular IPB enclosures.

Infinite parallel cylinders, each outer surface divided into angular groups.
First ray intersection accounts for shadowing; rays missing all shells see
a black surrounding at ambient temperature. Unit axial depth.
"""
import math
from geometry import phase_centers

SECTORS=12
TAU=2*math.pi

def trace(centers,radius,sectors=SECTORS,positions=64,directions=512):
    import numpy as np
    centers=np.asarray(centers,float);count=len(centers);N=count*sectors
    assert count>=1 and sectors>=1 and positions>=1 and directions>=1 and radius>0
    for i in range(count):
        for j in range(i):assert np.linalg.norm(centers[i]-centers[j])>2*radius
    A=np.full(N,TAU*radius/sectors)
    F=np.zeros((N,N));escape=np.zeros(N)
    u=(np.arange(directions)+.5)*2/directions-1
    normal_part=np.sqrt(1-u*u)
    for i in range(count):
        for k in range(sectors):
            phi=(k+(np.arange(positions)+.5)/positions)*TAU/sectors
            normal=np.stack([np.cos(phi),np.sin(phi)],axis=1)
            tangent=np.stack([-normal[:,1],normal[:,0]],axis=1)
            origin=centers[i]+radius*normal
            d=normal[:,None,:]*normal_part[None,:,None]+tangent[:,None,:]*u[None,:,None]
            closest=np.full((positions,directions),np.inf);hit=np.full(closest.shape,-1,int)
            for j in range(count):
                if j==i:continue
                off=centers[j]-origin
                along=np.einsum("pi,pdi->pd",off,d)
                disc=along**2-((off*off).sum(axis=1)-radius**2)[:,None]
                s=along-np.sqrt(np.maximum(disc,0))
                ok=(disc>=0)&(s>1e-10)&(s<closest)
                if not np.any(ok):continue
                loc=origin[:,None,:]+s[:,:,None]*d-centers[j]
                angle=np.mod(np.arctan2(loc[:,:,1],loc[:,:,0]),TAU)
                group=np.minimum((angle*sectors/TAU).astype(int),sectors-1)
                hit[ok]=j*sectors+group[ok];closest[ok]=s[ok]
            idx=i*sectors+k
            F[idx]=np.bincount(hit[hit>=0],minlength=N)/hit.size
            escape[idx]=np.count_nonzero(hit<0)/hit.size
    assert np.max(np.abs(F.sum(axis=1)+escape-1))<1e-12
    W=A[:,None]*F
    return A,F,escape,float(np.max(np.abs(W-W.T))/A.min())

def surface_weights(xy,edges,eg,geometry,sectors=SECTORS):
    """Integrate linear edge shape functions over angular sectors.
    Split edges at rays from the phase center through sector boundaries.
    """
    import numpy as np
    from scipy.sparse import coo_matrix
    centers=np.array(phase_centers(geometry,geometry["shell_outer_diameter_mm"]/2))*.001
    N=3*sectors;A=np.zeros(N);ii=[];jj=[];values=[]
    angles=np.arange(sectors)*TAU/sectors
    dirs=np.stack([np.cos(angles),np.sin(angles)],axis=1)
    for edge,group in zip(edges,eg):
        phase=int(group)-11;assert phase in (0,1,2)
        a,b=xy[edge]-centers[phase];v=b-a;l=float(np.linalg.norm(v));assert l>0
        splits=[0.,1.]
        for direction in dirs:
            cross=lambda x,y:x[0]*y[1]-x[1]*y[0]
            den=cross(v,direction)
            if abs(den)<1e-15:continue
            s=-cross(a,direction)/den
            if 1e-12<s<1-1e-12 and np.dot(a+s*v,direction)>0:splits.append(float(s))
        splits.sort()
        for lo,hi in zip(splits,splits[1:]):
            mid=(lo+hi)/2;p=a+mid*v
            k=min(sectors-1,int((math.atan2(p[1],p[0])%TAU)*sectors/TAU))
            row=phase*sectors+k;length=(hi-lo)*l
            A[row]+=length;ii.extend([row,row]);jj.extend(edge);values.extend([length*(1-mid),length*mid])
    assert np.all(A>0)
    S=coo_matrix((np.array(values)/A[ii],(ii,jj)),shape=(N,len(xy))).tocsr()
    assert np.max(np.abs(np.asarray(S.sum(axis=1)).ravel()-1))<1e-12
    assert abs(A.sum()-np.linalg.norm(xy[edges[:,1]]-xy[edges[:,0]],axis=1).sum())<1e-8
    return S,A

def corrected(A,F,target):
    import numpy as np
    assert np.max(np.abs(target/A-1))<.005
    W=A[:,None]*F;W=(W+W.T)/2
    scale=np.sqrt(target/A);W=scale[:,None]*W*scale[None,:]
    G=W/target[:,None];escape=1-G.sum(axis=1)
    assert np.min(escape)>0 and np.max(np.abs(G-F))<.01
    assert np.max(np.abs(target[:,None]*G-(target[:,None]*G).T))<1e-10
    return G,escape,float(np.max(np.abs(G-F)))

def matrix(A,F,epsilon):
    import numpy as np
    assert 0<epsilon<=1
    eye=np.eye(len(A))
    # J-J_ambient = eps * (E-E_ambient) + (1-eps) F (J-J_ambient).
    M=A[:,None]*(eye-F)@np.linalg.solve(eye-(1-epsilon)*F,epsilon*eye)
    assert np.max(np.abs(M-M.T))<1e-9
    assert np.min(M.sum(axis=1))>0
    assert np.max(M-np.diag(np.diag(M)))<1e-9
    assert np.min(np.linalg.eigvalsh((M+M.T)/2))>0
    return M

def geometry_trace(g,sectors=SECTORS):
    import numpy as np
    radius=g["shell_outer_diameter_mm"]*.0005
    centers=np.asarray(phase_centers(g,radius*1000))*.001
    A,F,escape,rec=trace(centers,radius,sectors,32,256)
    B,G,esc,rec2=trace(centers,radius,sectors,64,512)
    err=float(np.max(np.abs(F-G)))
    assert rec2<.008 and err<.008,(rec2,err)
    return B,G,esc,rec2,err

def build(xy,edges,eg,g,eps,raw,mutual=True):
    import numpy as np
    S,A=surface_weights(xy,edges,eg,g)
    nominal,F,esc,rec,err=raw
    G,escape,corr=corrected(nominal,F,A)
    if not mutual:G=np.zeros_like(G);escape=np.ones_like(escape)
    M=matrix(A,G,eps)
    # phase-to-phase view factor averaged over emitting outer circumference
    phaseF=np.zeros((3,4))
    for i in range(3):
        a=slice(i*SECTORS,(i+1)*SECTORS)
        for j in range(3):
            b=slice(j*SECTORS,(j+1)*SECTORS)
            phaseF[i,j]=np.sum(A[a,None]*G[a,b])/A[a].sum()
        phaseF[i,3]=np.dot(A[a],escape[a])/A[a].sum()
    return {"surface_weights":S,"radiation_matrix":M,"open_radiation":True,
            "lengths_m":A.tolist(),"phase_view_factors":phaseF.tolist(),
            "sector_view_factors":G.tolist(),"sector_escape_factors":escape.tolist(),
            "raw_reciprocity_error":rec,"refinement_error":err,"max_correction":corr,"sectors_per_phase":SECTORS}

def combine(inner,outer):
    from scipy.sparse import vstack
    from scipy.linalg import block_diag
    return {"surface_weights":vstack([inner["surface_weights"],outer["surface_weights"]],format="csr"),
            "radiation_matrix":block_diag(inner["radiation_matrix"],outer["radiation_matrix"]),
            "open_radiation":True}
