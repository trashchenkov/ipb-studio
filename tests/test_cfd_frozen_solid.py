import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated solid CFD interface workflow")
class FrozenSolidTests(unittest.TestCase):
    def test_two_disconnected_bodies_with_signed_load_and_exact_solution(self):
        import numpy as np
        from scipy.sparse import csr_matrix
        import cfd_frozen_solid as s
        # Two unit squares. One radiating edge per body, one exterior
        # cooled edge of the second. Construct a known isothermal solution
        # on each body, with actual signed nodal source terms.
        xy=np.array([[0,0],[1,0],[1,1],[0,1],[3,0],[4,0],[4,1],[3,1]],float)
        tri=np.array([[0,1,2],[0,2,3],[4,5,6],[4,6,7]])
        k=np.full(4,2.)
        q=np.full((4,3),30.)
        outer=np.array([[5,6]])
        S=csr_matrix(np.array([[0,.5,.5,0,0,0,0,0],[0,0,0,0,.5,0,0,.5]]))
        M=np.array([[.4,-.4],[-.4,.4]])
        ambient,h,eps=25.,10.,.65
        expected=np.array([60.]*4+[40.]*4)
        _,joule,_=s.conduction_and_source(xy,tri,k,q)
        p=s.SB*M@(np.array([60.,40.])+s.K0)**4
        outside=h*15+eps*s.SB*((40+s.K0)**4-(25+s.K0)**4)
        wall=np.asarray(S.T@p)-joule
        wall[[5,6]]+=outside/2
        self.assertLess(wall.min(),0)
        self.assertGreater(wall.max(),0)
        sol=s.solve(xy,tri,k,q,outer,ambient,h,eps,S,M,wall,np.full(8,45.))
        np.testing.assert_allclose(sol["T_C"],expected,rtol=0,atol=1e-7)
        self.assertAlmostEqual(float(sol["internal_radiation"].sum()),0.,places=8)
        self.assertAlmostEqual(float(sol["outer_convection"].sum()+sol["outer_radiation"].sum()),outside,places=7)

    def test_gap_eliminated_and_only_original_outer_boundary_cooled(self):
        import numpy as np
        import cfd_frozen_solid as s
        # Ring-like topological strip: two metal triangles on either
        # side of a connected-air triangle. Mock perimeter geometry
        # from the original exterior shell edge lengths.
        xy=np.array([[0.,0.],[1.,0.],[0.,1.],[1.,1.],[2.,1.]],float)
        tri=np.array([[0,1,2],[1,3,2],[1,4,3]])
        grp=np.array([2,42,12])
        e,owners=s.tf.exterior_edges(tri,grp)
        perimeter=float(np.linalg.norm(xy[e[owners==12,1]]-xy[e[owners==12,0]],axis=1).sum())
        g={"conductor_shape":"four_angles","shell_outer_diameter_mm":1000*perimeter/np.pi}
        keep,nodes,sub,outer=s.split_domain(xy,tri,grp,g)
        np.testing.assert_array_equal(keep,[True,False,True])
        self.assertEqual(len(sub),2)
        np.testing.assert_array_equal(nodes[outer],e[owners==12])

    def test_reject_nonconservative_radiation(self):
        import numpy as np
        from scipy.sparse import csr_matrix
        import cfd_frozen_solid as s
        xy=np.array([[0.,0.],[1.,0.],[0.,1.]])
        with self.assertRaisesRegex(ValueError,"Nonconservative"):
            s.solve(xy,np.array([[0,1,2]]),np.ones(1),np.ones((1,3)),np.array([[0,1]]),
                25.,10.,.5,csr_matrix([[1.,0.,0.]]),np.array([[1.]]),np.zeros(3),np.full(3,30.))
