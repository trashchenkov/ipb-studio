import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(importlib.util.find_spec("numpy"),"Dedicated IABC air/layer tests")
class AirLayerTests(unittest.TestCase):
    def test_factorial_and_single_input_increments(self):
        import exterior_iabc_air_layers as m
        self.assertEqual(len(m.CASES),4)
        self.assertEqual({n for c,n in m.CASES if c==m.CIRCLE},{5,7,9})
        for c,n in m.CASES:
            a=m.job_for(c,n,62.5)
            self.assertEqual(a,m.layers.job_for(c,n))
            b=m.job_for(c,n,31.25)
            a["solver"]["external_air_mesh_mm"]=31.25
            self.assertEqual(a,b)
        with self.assertRaises(AssertionError):m.job_for(m.ANGLES,9,31.25)
