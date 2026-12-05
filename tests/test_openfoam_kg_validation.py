import importlib.util
import math
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class KGTests(unittest.TestCase):
    def test_reference_and_prandtl(self):
        import openfoam_kg_validation as k
        import openfoam_gap_study as of
        self.assertAlmostEqual(k.RI,.625);self.assertAlmostEqual(k.RO,1.625)
        self.assertAlmostEqual(k.RO/k.RI,2.6)
        self.assertEqual(k.REF["air-47000"]["keq"],3.)
        self.assertEqual(k.REF["air-95600"]["Pr"],.702)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"case";xy,tri,walls=of.quad_cavity(4)
            j=of.setup(p,xy,tri,walls,95600,{"kind":"test"},pr=.702)
            self.assertAlmostEqual(j["nu_virtual_m2_s"]/j["alpha_virtual_m2_s"],.702)
            self.assertAlmostEqual(j["g_virtual_m_s2"]*j["beta_virtual_per_K"]/(j["nu_virtual_m2_s"]*j["alpha_virtual_m2_s"]),95600)
            self.assertIn("Pr [0 0 0 0 0 0 0] 0.702;",(p/"constant/transportProperties").read_text())
    def test_geometry_and_angular_conduction(self):
        import numpy as np
        import openfoam_kg_validation as k
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"case";j=k.setup(p,"air-21100-coarse")
            self.assertEqual(j["cells"],12*144)
            with np.load(p/"mesh.npz") as a:
                r=np.linalg.norm(a["cell_centers"][:,:2],axis=1)
            T=np.log(k.RO/r)/math.log(k.RO/k.RI)
            local=k.angular_flux(p,j,T)
            for patch in ("hot","cold"):
                self.assertLess(abs(local[patch]["wall_flux_W_over_k_dT"]/k.CONDUCTION-1),.04)
                self.assertLess(max(abs(v-1) for v in local[patch]["keq"]),.04)
    def test_error_uses_distinct_numerical_wall_values(self):
        import openfoam_kg_validation as k
        self.assertEqual(k.reference_error(k.REF["numerical-10000"],2.010,2.005),0)
        self.assertAlmostEqual(k.reference_error(k.REF["air-47000"],3.03,3.03),.01)
