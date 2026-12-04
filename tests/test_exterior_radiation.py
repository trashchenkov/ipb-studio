import importlib.util
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import exterior_radiation as e
import thermal_field_study as t

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated scientific Python environment")
class ExteriorTests(unittest.TestCase):
    def test_two_cylinder_analytic_limit(self):
        import numpy as np
        R=.7493;D=1.7272;x=D/(2*R)
        expected=(math.sqrt(x*x-1)+math.asin(1/x)-x)/math.pi
        A,F,esc,rec=e.trace([[0,0],[D,0]],R,12,64,512)
        observed=float((A[:12,None]*F[:12,12:]).sum()/A[:12].sum())
        self.assertAlmostEqual(observed,expected,delta=.001)
        self.assertLess(rec,.008)
        G,escape,_=e.corrected(A,F,A)
        M=e.matrix(A,G,.65)
        self.assertTrue(np.all(M.sum(axis=1)>0))
        print("Two-cylinder view factor:",observed,"analytical:",expected)
    def test_row_shadow_and_ambient_limit(self):
        import numpy as np
        A,F,esc,rec=e.trace([[-1.7272,0],[0,0],[1.7272,0]],.7493,12,64,512)
        self.assertEqual(float(F[:12,24:].sum()),0.)
        self.assertTrue(np.allclose(F.sum(axis=1)+esc,1))
        self.assertTrue(np.allclose(e.matrix(A,np.zeros_like(F),.65),np.diag(.65*A)))
    def test_open_radiation_heat_balance(self):
        import numpy as np
        from scipy.sparse import csr_matrix
        xy=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.]])
        tri=np.array([[0,1,2],[0,2,3]]);edges,_=t.exterior_edges(tri,np.ones(2,int))
        S=csr_matrix([[.25]*4]);M=np.array([[4*.65]])
        sol=t.thermal_solve(xy,tri,np.full(2,200.),np.full((2,3),100.),edges,25.,10.,0.,{"surface_weights":S,"radiation_matrix":M,"open_radiation":True})
        self.assertAlmostEqual(float(sol["conv_W_per_m"].sum()+sol["group_radiation_W_per_m"].sum()),100,places=5)
        self.assertEqual(float(sol["rad_W_per_m"].sum()),0.)
