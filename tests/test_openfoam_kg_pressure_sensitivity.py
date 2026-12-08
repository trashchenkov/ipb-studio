import importlib.util
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated CFD dependencies")
class PressureSensitivityTests(unittest.TestCase):
    def test_target_scaling(self):
        import openfoam_kg_pressure_sensitivity as p
        for ra in (88599.263,88944.888):
            initial=p.pressure_for_target(101325.,ra)
            self.assertAlmostEqual(ra*(initial/101325.)**2,p.TARGET_RA)
        for ra in (0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):p.pressure_for_target(101325.,ra)

    def test_setup_pressure_mass_and_unchanged_conditions(self):
        import openfoam_kg_properties as p
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"base";other=Path(d)/"raised"
            a=p.physical_setup(root,"air-95600-constant")
            b=p.physical_setup(other,"air-95600-constant",initial_pressure_Pa=105000.)
            self.assertEqual(a["conditions"],b["conditions"])
            self.assertAlmostEqual(b["initial_mass_kg_per_m"]/a["initial_mass_kg_per_m"],105000./p.P0,places=10)
            self.assertIn("pRefValue 105000;",(other/"system/fvSolution").read_text())
            for key in ("p","p_rgh"):
                self.assertIn("internalField uniform 105000;",(other/"0"/key).read_text())
