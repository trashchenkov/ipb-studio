import importlib.util
from pathlib import Path
import math
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated scientific workflow")
class KGGridTests(unittest.TestCase):
    def test_nested_polygons_and_wall_grading(self):
        import numpy as np
        import openfoam_kg_grid_study as g
        from unittest.mock import patch
        area=[]
        for nr,split,beta in ((12,1,0),(24,2,0),(48,4,0),(24,2,1.5),(48,4,1.5)):
            xy,tri,walls=g.ring_grid(nr,split,beta)
            nt=144*split;self.assertEqual(len(tri),nr*nt)
            self.assertEqual(len(walls["hot"]),nt);self.assertEqual(len(walls["cold"]),nt)
            self.assertTrue(np.allclose(xy[:nt:split],g.ring_grid(12,1,0)[0][:144],rtol=0,atol=1e-12))
            p=xy[tri];nxt=np.roll(p,-1,axis=1)
            area.append(float(np.abs(np.sum(p[:,:,0]*nxt[:,:,1]-p[:,:,1]*nxt[:,:,0],axis=1)).sum()/2))
            z=g.radial_fraction(nr,beta)
            self.assertTrue(np.allclose(z,1-z[::-1]))
            if beta:self.assertLess(z[1],1/nr)
        self.assertLess(max(area)-min(area),1e-10)
        # Actual polyMesh writer exercised on a smaller graded case.
        with tempfile.TemporaryDirectory() as d,patch.dict(g.CASES,{"unit":("air-21100",6,1,1.5,False)}):
            j=g.setup(Path(d)/"case","unit")
            self.assertEqual(j["cells"],864)
            self.assertAlmostEqual(j["area_normalized"],area[0],places=10)
    def test_initial_interpolation_periodic_and_linear_wall_field(self):
        import numpy as np
        import openfoam_kg_grid_study as g
        nr,nt=24,288
        s=(np.arange(nr)+.5)/nr;t=(np.arange(nt)+.5)/nt
        T=np.broadcast_to(301-s[:,None],(nr,nt))
        for beta in (0,1.5):
            v=g.interpolate_field(T,24,288,48,576,beta,(301,300)).reshape(48,576)
            z=g.radial_fraction(48,beta)
            np.testing.assert_allclose(v,np.broadcast_to(301-(z[:-1]+z[1:])[:,None]/2,v.shape),rtol=0,atol=1e-12)
        q=np.broadcast_to(np.cos(2*np.pi*t)[None,:],(nr,nt))
        v=g.interpolate_field(q,24,288,48,576,0).reshape(48,576)
        self.assertLess(float(np.max(np.abs(v-np.cos(2*np.pi*(np.arange(576)+.5)/576)))),1e-4)
        np.testing.assert_allclose(v[:,0],v[:,-1],rtol=0,atol=1e-12)
    def test_richardson_known_second_order_and_invalid_sequences(self):
        import openfoam_kg_grid_study as g
        r=g.richardson(2.16,2.04,2.01)
        self.assertTrue(r["credible"]);self.assertAlmostEqual(r["observed_order"],2.)
        self.assertAlmostEqual(r["extrapolated"],2.)
        self.assertAlmostEqual(r["gci_fine_relative"],1.25*.01/2.01)
        self.assertFalse(g.richardson(2.16,2.04,2.06)["credible"])
        self.assertFalse(g.richardson(2.1,2.05,1.95)["credible"])
        self.assertFalse(g.richardson(2.16,2.04,2.01,drift=(0,0,.02))["credible"])
        self.assertFalse(g.richardson(2.16,2.02,2.01)["credible"])
    def test_coarse_and_medium_use_same_boundary_and_scheme(self):
        import openfoam_kg_grid_study as g
        import openfoam_kg_validation as k
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/"old",Path(d)/"new"
            j0=k.setup(a,"air-47000-fine");j=g.setup(b,"air-47000-graded")
            self.assertEqual(j["cells"],j0["cells"])
            for name in ("system/fvSchemes","system/fvSolution","constant/transportProperties","constant/g"):
                self.assertEqual((a/name).read_bytes(),(b/name).read_bytes())
