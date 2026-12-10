import importlib.util
import math
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated dimensional CFD workflow")
class DimensionalGapStartupTests(unittest.TestCase):
    def test_ra_ladder_uses_same_actual_inputs(self):
        import openfoam_ipb_dimensional_startup as s
        for shape in ("circular","angles"):
            a,b=(s.parameters(shape+"-"+mode) for mode in ("bridge","physical"))
            self.assertEqual(a["geometry"],b["geometry"])
            for key in ("Thot_K","Tcold_K","gap_m","radii_m","Pr_mean","rho_mean_kg_m3"):
                self.assertEqual(a["conditions"][key],b["conditions"][key])
            self.assertEqual(a["initial_pressure_Pa"],b["initial_pressure_Pa"])
            self.assertAlmostEqual(a["conditions"]["Ra_mean"]/1e6,1.)
            self.assertTrue(1e7<b["conditions"]["Ra_mean"]<1e8)
            self.assertAlmostEqual(b["g_m_s2"],9.81)
            self.assertAlmostEqual(a["conditions"]["gap_m"],.26669)
            self.assertAlmostEqual(a["conditions"]["Ra_mean"]/b["conditions"]["Ra_mean"],
                                   a["g_m_s2"]/b["g_m_s2"])

    def test_actual_mesh_and_boundary_identity(self):
        import numpy as np
        import openfoam_ipb_dimensional_startup as s
        for shape in ("circular","angles"):
            a=s.make_mesh(s.parameters(shape+"-physical"))
            b=s.make_mesh(s.parameters(shape+"-bridge"))
            for x,y in zip(a[:2],b[:2]):
                np.testing.assert_array_equal(x,y)
            self.assertEqual(set(a[2]),{"hot","cold"})
            for patch in a[2]:
                np.testing.assert_array_equal(a[2][patch],b[2][patch])
            xy,cells,walls=a
            self.assertEqual(cells.shape[1],4)
            self.assertLess(float(np.max(np.linalg.norm(xy,axis=1))),.75)
            self.assertGreater(float(np.max(np.linalg.norm(xy,axis=1))),.74)

    def test_cold_start_dictionaries_use_physical_scale(self):
        import openfoam_ipb_dimensional_startup as s
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"case"
            j=s.setup(root,"circular-physical")
            c=j["conditions"]
            self.assertAlmostEqual(j["initial_mass_kg_per_m"],
                j["gas_cross_section_m2"]*c["rho_mean_kg_m3"])
            T=s.of.strip((root/"0/T").read_text())
            n=j["cells"]
            self.assertAlmostEqual(float(s.of.parse_value(T,"internalField",n,1)[0,0]),c["Tmean_K"])
            for patch,key in (("hot","Thot_K"),("cold","Tcold_K")):
                v=s.of.boundary_values(T,patch,j["patches"][patch]["count"],1)
                self.assertAlmostEqual(float(v[0,0]),c[key])
            d=(root/"system/controlDict").read_text()
            self.assertIn("endTime "+s.of.number(.15*c["freefall_time_s"])+";",d)
            self.assertFalse(s.of.time_dirs(root))


if __name__=="__main__":
    unittest.main()
