import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated profile diagnostic")
class LateProfilesTests(unittest.TestCase):
    def test_local_variation_is_not_hidden_by_equal_mean(self):
        import numpy as np
        import openfoam_kg1978_late_profiles as m
        a=np.ones(19);b=a.copy();b[0]+=1;b[-1]-=1
        self.assertEqual(a.mean(),b.mean())
        self.assertGreater(m.profile_delta(a,b)["relative_l2_percent"],0)
        self.assertEqual(m.profile_delta(a,b)["max_absolute"],1.)
        self.assertIsNone(m.profile_delta(np.zeros(19),b)["relative_l2_percent"])
    def test_angle_contract(self):
        import openfoam_kg1978_late_profiles as m
        with self.assertRaises(ValueError):m.profiles(dict(angle_deg=list(reversed(m.ANGLES))))
