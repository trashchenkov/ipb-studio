import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow installs scientific dependencies")
class FlowTests(unittest.TestCase):
    def test_cavity_jacobian(self):
        import numpy as np
        import gap_flow as g
        xy,t=g.cavity_mesh(3);e=g.boundary_edges(t)
        f=g.Flow(xy,t,e[np.all(xy[e,0]==0,axis=1)],e[np.all(xy[e,0]==1,axis=1)])
        rng=np.random.default_rng(5);s=f.state.copy();s[f.free]+=rng.normal(0,.1,len(f.free))
        d=np.zeros(len(s));d[f.free]=rng.normal(0,1,len(f.free))
        _,J=f.res_jac(s,1e4);h=1e-6
        v=(f.res_jac(s+h*d,1e4,False)-f.res_jac(s-h*d,1e4,False))/(2*h)
        self.assertLess(np.linalg.norm(v-J@d)/np.linalg.norm(J@d),1e-7)
    def test_cavity_nusselt(self):
        import gap_flow as g
        f,r,s=g.cavity(12,1000)
        self.assertAlmostEqual(r["conduction_flux"],1,places=8)
        self.assertLess(abs(r["hot_flux"]/1.118-1),.01)
        self.assertLess(r["balance_relative"],1e-6)
    @unittest.skipUnless(importlib.util.find_spec("triangle"),"Conforming gap meshes require Triangle")
    def test_gap_geometry(self):
        import natural_convection_study as s
        import gap_flow as g
        import math
        for shape in ("circular","four_angles"):
            geom,ri,ro,scale=s.source(shape)
            xy,tri,hot,cold=s.make_gap(shape,"coarse",geom,ri,ro)
            f=g.Flow(xy,tri,hot,cold)
            self.assertGreater(f.Qcond,0)
            self.assertGreater(scale["estimated_Ra"],1e7)
            if shape=="circular":self.assertLess(abs(f.Qcond/(2*math.pi/math.log(ro/ri))-1),.005)
