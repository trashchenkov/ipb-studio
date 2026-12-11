import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated KG1978 workflow")
class KG1978Tests(unittest.TestCase):
    def test_reported_similarity_parameters_and_initialization(self):
        import numpy as np
        import openfoam_kg1978_similarity as k
        self.assertAlmostEqual(k.RO/k.RI,92.6/35.6)
        self.assertEqual(k.EXP["Ra_gap"],2510000)
        self.assertEqual(k.EXP["Pr"],.731)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"case";j=k.setup(root,"medium")
            self.assertEqual(j["cells"],24*144)
            self.assertAlmostEqual(j["nu_virtual_m2_s"]/j["alpha_virtual_m2_s"],.731)
            self.assertAlmostEqual(1/(j["nu_virtual_m2_s"]*j["alpha_virtual_m2_s"]),2510000)
            theta=k.of.parse_value(k.of.strip((root/"0/T").read_text()),"internalField",j["cells"],1)[:,0]-300
            self.assertTrue(np.all((theta>0)&(theta<1)))
            self.assertGreater(float(theta.max()-theta.min()),.9)
            self.assertIn("purgeWrite 0;",(root/"system/controlDict").read_text())

    def test_visual_band_never_accepts_validation(self):
        import openfoam_kg1978_similarity as k
        rows=[dict(time_freefall=t,keq_hot=7.8,keq_cold=7.8,mean_theta=.5,
                   velocity_rms=.1,temperature_min=.01,temperature_max=.99) for t in range(2,61,2)]
        profiles={"hot":{"mirror_mean_keq":[1.5,10.5]},"cold":{"mirror_mean_keq":[30.5,.2]}}
        r=k.stats(rows,profiles)
        self.assertTrue(r["finite_window_screen_passed"])
        self.assertTrue(all(v["inside_visual_band"] for v in r["visual_comparison"].values()))
        self.assertFalse(r["validation_passed"]);self.assertFalse(r["stationary_confirmed"])
