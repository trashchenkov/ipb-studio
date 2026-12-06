import importlib.util
import math
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class PropertiesTests(unittest.TestCase):
    def test_physical_inputs_no_fitting(self):
        import openfoam_kg_properties as p
        c=p.conditions("air-95600")
        self.assertAlmostEqual(c["Thot_K"],362.915)
        self.assertAlmostEqual(c["Tcold_K"],293.645)
        self.assertAlmostEqual(c["gap_m"],.02845)
        self.assertTrue(97000<c["Ra_mean"]<98000)
        self.assertTrue(.68<c["Pr_mean"]<.71)
        self.assertAlmostEqual(c["beta_deltaT"],69.27/328.28)
        self.assertGreater(p.properties(c["Tcold_K"])[0]/p.properties(c["Thot_K"])[0],1.23)
    def test_same_mean_transport_and_distinct_laws(self):
        import openfoam_kg_properties as p
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.dict(p.PHYSICAL,{"a":("air-95600","const",4,1),"b":("air-95600","sutherland",4,1)}):
            a,b=Path(d)/"a",Path(d)/"b";x,y=p.physical_setup(a,"a"),p.physical_setup(b,"b")
            c=x["conditions"];self.assertEqual(c,y["conditions"])
            self.assertEqual(x["initial_mass_kg_per_m"],y["initial_mass_kg_per_m"])
            self.assertAlmostEqual(p.conductivity(c["Tmean_K"],x),p.conductivity(c["Tmean_K"],y))
            self.assertNotEqual(p.conductivity(c["Thot_K"],x),p.conductivity(c["Thot_K"],y))
            for f in ("system/fvSolution","system/fvSchemes","system/controlDict","constant/polyMesh/points","constant/g","0/T","0/p","0/U"):
                self.assertEqual((a/f).read_bytes(),(b/f).read_bytes())
            self.assertIn("transport const;",(a/"constant/thermophysicalProperties").read_text())
            self.assertIn("transport sutherland;",(b/"constant/thermophysicalProperties").read_text())
    def test_sensitivity_uses_reported_discrepancy_not_fitted_flux(self):
        import openfoam_kg_properties as p
        self.assertEqual(p.SENSITIVITY["ra-minus7"],.93)
        self.assertEqual(p.SENSITIVITY["ra-plus7"],1.07)
        self.assertEqual(p.kg.EXPERIMENT_TOL,.05)
    def test_exact_variable_conduction_initial_field(self):
        import numpy as np
        import openfoam_kg_properties as p
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.dict(p.PHYSICAL,{"conduction-check":("air-95600","sutherland",12,1)}):
            root=Path(d)/"case";j=p.physical_setup(root,"conduction-check")
            c=j["conditions"];self.assertEqual(j["g_m_s2"],0)
            self.assertLess(abs(j["analytic_variable_conduction_W_per_m"]/j["reference_conduction_W_per_m"]-1),.01)
            T=p.of.parse_value(p.of.strip((root/"0/T").read_text()),"internalField",j["cells"],1)[:,0]
            self.assertTrue(np.all((T>c["Tcold_K"])&(T<c["Thot_K"])))
