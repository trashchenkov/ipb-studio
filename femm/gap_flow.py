"""Steady 2D Boussinesq Galerkin FEM: P2 velocity/temperature, P1 pressure.
Length/temperature scaled by L and deltaT, velocity by free-fall scale.
No-slip walls, isothermal hot/cold walls, natural insulation elsewhere.
"""
import math
import numpy as np
from scipy.sparse import coo_matrix,bmat,csr_matrix
from scipy.sparse.linalg import spsolve

# Seven-point degree-five triangle quadrature (weights sum to one).
B=np.array([[1/3]*3]+[[.059715871789770,.470142064105115,.470142064105115][i:]+[.059715871789770,.470142064105115,.470142064105115][:i] for i in range(3)]+[[.797426985353087,.101286507323456,.101286507323456][i:]+[.797426985353087,.101286507323456,.101286507323456][:i] for i in range(3)])
W=np.array([.225]+[.132394152788506]*3+[.125939180544827]*3)
PAIRS=((0,1),(1,2),(2,0))
N=np.column_stack([B*(2*B-1),*[4*B[:,i]*B[:,j] for i,j in PAIRS]])

def cavity_mesh(n):
    xy=np.array([(i/n,j/n) for j in range(n+1) for i in range(n+1)])
    tri=[]
    for j in range(n):
        for i in range(n):
            a=j*(n+1)+i;b=a+1;c=a+n+1;d=c+1
            tri.extend([[a,b,d],[a,d,c]] if (i+j)%2==0 else [[a,b,c],[b,d,c]])
    return xy,np.array(tri)

def annulus_mesh(nr,nt,ri,ro):
    xy=np.array([(r*math.cos(2*math.pi*j/nt),r*math.sin(2*math.pi*j/nt)) for r in np.linspace(ri,ro,nr+1) for j in range(nt)])
    tri=[]
    for i in range(nr):
        for j in range(nt):
            a=i*nt+j;b=i*nt+(j+1)%nt;c=a+nt;d=b+nt
            tri.extend([[a,c,d],[a,d,b]] if (i+j)%2==0 else [[a,c,b],[b,c,d]])
    return xy,np.array(tri)

class Flow:
    def __init__(self,xy,tri,hot_edges,cold_edges,pr=.71):
        self.xy=np.asarray(xy,float);self.tri=np.asarray(tri,int);self.pr=pr
        p=self.xy[self.tri];x=p[:,:,0];y=p[:,:,1]
        twice=(x[:,1]-x[:,0])*(y[:,2]-y[:,0])-(x[:,2]-x[:,0])*(y[:,1]-y[:,0]);assert np.min(abs(twice))>1e-14
        self.area=abs(twice)/2;self.w=self.area[:,None]*W
        gx=np.stack([y[:,1]-y[:,2],y[:,2]-y[:,0],y[:,0]-y[:,1]],axis=1)/twice[:,None]
        gy=np.stack([x[:,2]-x[:,1],x[:,0]-x[:,2],x[:,1]-x[:,0]],axis=1)/twice[:,None]
        def grad(g):
            return np.concatenate([g[:,None,:]*(4*B[None,:,:]-1),np.stack([4*(g[:,None,i]*B[None,:,j]+g[:,None,j]*B[None,:,i]) for i,j in PAIRS],axis=2)],axis=2)
        self.gx=grad(gx);self.gy=grad(gy)
        edges=np.sort(self.tri[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
        unique,inv,count=np.unique(edges,axis=0,return_inverse=True,return_counts=True);assert np.all((count==1)|(count==2))
        self.np=len(xy);self.edges=unique;self.nd=self.np+len(unique)
        self.points=np.vstack([xy,xy[unique].mean(axis=1)]);self.el=np.column_stack([self.tri,self.np+inv.reshape(-1,3)])
        outer=unique[count==1];outer_ids=np.flatnonzero(count==1)
        self.wall=np.unique(np.r_[outer.ravel(),self.np+outer_ids]);emap={tuple(v):i for i,v in enumerate(unique)}
        def wall_dofs(es):
            es=np.sort(np.asarray(es,int),axis=1);ids=[emap[tuple(v)] for v in es];assert all(count[i]==1 for i in ids)
            return np.unique(np.r_[es.ravel(),self.np+np.array(ids)])
        self.hot=wall_dofs(hot_edges);self.cold=wall_dofs(cold_edges);assert not np.intersect1d(self.hot,self.cold).size
        self.vfree=np.setdiff1d(np.arange(self.nd),self.wall);self.tfree=np.setdiff1d(np.arange(self.nd),np.r_[self.hot,self.cold]);self.pfree=np.arange(1,self.np)
        n=self.nd;m=self.np;self.free=np.r_[self.vfree,n+self.vfree,2*n+self.pfree,2*n+m+self.tfree]
        self.K=self.mat(self.intg(self.gx,self.gx)+self.intg(self.gy,self.gy));self.M=self.mat(self.intg(N,N))
        self.Dx=self.mat(self.intg(B,self.gx),self.tri,self.el,m,n);self.Dy=self.mat(self.intg(B,self.gy),self.tri,self.el,m,n)
        self.theta=np.zeros(n);self.theta[self.hot]=1
        self.theta[self.tfree]=spsolve(self.K[self.tfree][:,self.tfree],-(self.K@self.theta)[self.tfree])
        self.Qcond=float((self.K@self.theta)[self.hot].sum());assert self.Qcond>0
        self.state=np.r_[np.zeros(2*n+m),self.theta]
    def intg(self,a,b):
        return np.einsum('eq,eqi,eqj->eij',self.w,np.broadcast_to(a,(len(self.el),)+a.shape[-2:]),np.broadcast_to(b,(len(self.el),)+b.shape[-2:]),optimize=True)
    def mat(self,a,I=None,J=None,n=None,m=None):
        I=self.el if I is None else I;J=self.el if J is None else J;n=self.nd if n is None else n;m=self.nd if m is None else m
        return coo_matrix((a.ravel(),(np.repeat(I,J.shape[1],axis=1).ravel(),np.tile(J,(1,I.shape[1])).ravel())),shape=(n,m)).tocsr()
    def vec(self,a):return np.bincount(self.el.ravel(),weights=a.ravel(),minlength=self.nd)
    def res_jac(self,state,ra,jac=True):
        n=self.nd;m=self.np;u,v,p,T=state[:n],state[n:2*n],state[2*n:2*n+m],state[2*n+m:];nu=math.sqrt(self.pr/ra);alpha=1/math.sqrt(self.pr*ra)
        uq=u[self.el]@N.T;vq=v[self.el]@N.T;tq=T[self.el]@N.T
        du=np.einsum('eqi,ei->eq',self.gx,u[self.el]);dv=np.einsum('eqi,ei->eq',self.gy,u[self.el]);eu=np.einsum('eqi,ei->eq',self.gx,v[self.el]);ev=np.einsum('eqi,ei->eq',self.gy,v[self.el]);adv=uq[:,:,None]*self.gx+vq[:,:,None]*self.gy
        au=self.vec(((uq*du+vq*dv)*self.w)@N);av=self.vec(((uq*eu+vq*ev)*self.w)@N)
        heat=self.vec(-np.einsum('eq,eqi->ei',self.w*tq,adv))
        r=np.r_[nu*(self.K@u)+au-self.Dx.T@p,nu*(self.K@v)+av-self.Dy.T@p-self.M@T,self.Dx@u+self.Dy@v,alpha*(self.K@T)+heat]
        if not jac:return r
        C=self.mat(self.intg(N,adv));grad=lambda q:self.mat(self.intg(N,q[:,:,None]*N));H=self.mat(-self.intg(adv,N));Hu=self.mat(-self.intg(self.gx,tq[:,:,None]*N));Hv=self.mat(-self.intg(self.gy,tq[:,:,None]*N));zero=csr_matrix((n,n))
        J=bmat([[nu*self.K+C+grad(du),grad(dv),-self.Dx.T,zero],[grad(eu),nu*self.K+C+grad(ev),-self.Dy.T,-self.M],[self.Dx,self.Dy,None,None],[Hu,Hv,None,alpha*self.K+H]],format='csr')
        return r,J
    def solve(self,ra,levels=None):
        if levels is None:levels=[r for r in (1e2,1e3,3e3,1e4,3e4,1e5,3e5,1e6) if r<ra]+[ra]
        state=self.state.copy();old=levels[0];n=self.nd;m=self.np;hist=[]
        for R in levels:
            state[:2*n]*=math.sqrt(old/R);state[2*n:2*n+m]*=old/R;old=R
            for it in range(30):
                r,J=self.res_jac(state,R);rr=r[self.free];error=np.linalg.norm(rr,np.inf)
                if error<1e-10:break
                d=spsolve(J[self.free][:,self.free],-rr);assert np.all(np.isfinite(d));norm=np.linalg.norm(rr)
                for k in range(12):
                    trial=state.copy();trial[self.free]+=d*2.**(-k)
                    if np.linalg.norm(self.res_jac(trial,R,False)[self.free])<norm:break
                else:raise RuntimeError(f'Newton line search failed at Ra={R}')
                state=trial
            else:raise RuntimeError(f'Newton failed at Ra={R}')
            hist.append((R,it,error));print('Ra',R,'iterations',it,'res',error,flush=True)
        r=self.res_jac(state,ra,False);alpha=1/math.sqrt(self.pr*ra);heat=r[2*n+m:]/alpha;hot=float(heat[self.hot].sum());cold=-float(heat[self.cold].sum());T=state[2*n+m:];u=state[:n];v=state[n:2*n]
        out={'Ra':ra,'Pr':self.pr,'hot_flux':hot,'cold_flux':cold,'balance_relative':abs(hot-cold)/max(hot,cold),'conduction_flux':self.Qcond,'enhancement':hot/self.Qcond,'temperature_min':float(T.min()),'temperature_max':float(T.max()),'velocity_max_freefall':float(np.hypot(u,v).max()),'continuation':hist,'nodes_p2':n,'triangles':len(self.tri),'pressure_residual':float(np.max(abs(r[2*n:2*n+m])))}
        assert out['balance_relative']<1e-5 and out['pressure_residual']<1e-8
        assert hot>0 and T.min()>-.02 and T.max()<1.02,out
        return out,state

def boundary_edges(tri):
    e,c=np.unique(np.sort(tri[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1),axis=0,return_counts=True);return e[c==1]

def cavity(n,ra):
    xy,tri=cavity_mesh(n);e=boundary_edges(tri);hot=e[np.all(xy[e,0]==0,axis=1)];cold=e[np.all(xy[e,0]==1,axis=1)]
    f=Flow(xy,tri,hot,cold);return f,*f.solve(ra)

def annulus(nr,nt,ra,ri=1.783,ro=2.783):
    xy,tri=annulus_mesh(nr,nt,ri,ro);e=boundary_edges(tri);hot=e[np.all(e<nt,axis=1)];cold=e[np.all(e>=nr*nt,axis=1)]
    f=Flow(xy,tri,hot,cold);return f,*f.solve(ra)
