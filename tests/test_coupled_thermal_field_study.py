import importlib.util
import math
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"femm"))
import coupled_thermal_field_study as c
import gap_radiation as r
import thermal_field_study as t

class IterationTests(unittest.TestCase):
    def test_feedback_and_convergence(self):
        a=c.initial_temperatures();b={p:{"conductor_C":60.,"shell_C":40.} for p in "ABC"}
        n=c.next_temperatures(a,b);self.assertLess(c.differences(n,b),c.differences(a,b))
        self.assertEqual(c.job_for("four_angles","bonded",n)["materials"]["phase_temperatures_C"],n)
        self.assertFalse(c.converged({"temperature_residual_K":0,"loss_relative_change":None,"gap_k_relative_residual":0}))
        self.assertTrue(c.converged({"temperature_residual_K":.04,"loss_relative_change":.0005,"gap_k_relative_residual":.001}))
        g=c.job_for("four_angles","bonded")["geometry"]
        self.assertGreater(c.conv_k(g,b["A"]),c.conv_k(g,a["A"]))
        self.assertEqual(c.conv_k(g,{"conductor_C":40,"shell_C":40}),.026)

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated scientific Python environment")
class RadiationTests(unittest.TestCase):
    def test_coaxial_radiosity_exact_limit(self):
        import numpy as np
        A=np.array([2*math.pi*.47575,2*math.pi*.74244]);F=np.array([[0,1],[A[0]/A[1],1-A[0]/A[1]]])
        M=r.radiosity_matrix(A,F,[.3,.3])
        E=r.SB*np.array([(105+r.K0)**4,(95+r.K0)**4])
        p=M@E
        expected=A[0]*(E[0]-E[1])/(1/.3+A[0]/A[1]*(1/.3-1))
        self.assertAlmostEqual(float(p[0]),expected,places=9)
        self.assertAlmostEqual(float(p.sum()),0,places=9)
    def test_four_angles_visibility_convergence_and_reciprocity(self):
        import numpy as np
        g=c.job_for("four_angles","bonded")["geometry"]
        A,W,err=r.trace(g,128);B,V,err2=r.trace(g,256)
        self.assertLess(float(np.max(np.abs(W/A[:,None]-V/B[:,None]))),.005)
        F,corr=r.corrected_view(B,V,B)
        self.assertTrue(np.allclose(F.sum(axis=1),1,rtol=0,atol=1e-10))
        self.assertTrue(np.allclose(B[:,None]*F,(B[:,None]*F).T,rtol=0,atol=1e-9))
        self.assertTrue(np.all((F[:4,-1]>.52)&(F[:4,-1]<.54)))
        M=r.radiosity_matrix(B,F,[.3]*5)
        self.assertLess(float(np.max(np.abs(M@np.ones(5)))),1e-9)
        print("Raw 256-ray reciprocity residual",err2,"view-factor refinement",float(np.max(np.abs(W/A[:,None]-V/B[:,None]))),"F profile to shell",F[:4,-1].tolist())
    def test_conservative_radiation_coupling(self):
        import numpy as np
        from scipy.sparse import csr_matrix
        xy=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.]])
        tri=np.array([[0,1,2],[0,2,3]]);edges,_=t.exterior_edges(tri,np.ones(2,int))
        S=csr_matrix([[.5,.5,0,0],[0,0,.5,.5]])
        M=np.array([[.7,-.7],[-.7,.7]])
        # The two-triangle mesh is only a radiation-coupling unit test.
        # Use moderate Biot number to avoid an unrelated coarse-mesh
        # violation of the discrete maximum principle by Robin terms.
        base=t.thermal_solve(xy,tri,np.full(2,20.),np.array([[120.,120.,120.],[0.,0.,0.]]),edges,25.,10.,.65)
        sol=t.thermal_solve(xy,tri,np.full(2,20.),np.array([[120.,120.,120.],[0.,0.,0.]]),edges,25.,10.,.65,{"surface_weights":S,"radiation_matrix":M})
        self.assertAlmostEqual(float(sol["internal_radiation_W_per_m"].sum()),0,places=8)
        self.assertAlmostEqual(float(sol["conv_W_per_m"].sum()+sol["rad_W_per_m"].sum()),60,places=5)
        self.assertLess(abs(float((S@sol["T_C"])[0]-(S@sol["T_C"])[1])),abs(float((S@base["T_C"])[0]-(S@base["T_C"])[1])))
