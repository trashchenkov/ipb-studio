import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated KG1978 long history")
class LongHistoryTests(unittest.TestCase):
    def test_half_step_control_changes_only_limits_and_end(self):
        import openfoam_kg1978_long_history as m
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"case"
            job=m.kg.setup(root,"medium")
            static=m.kg.hashes(root,True)
            normal=m.control(root,140.,job,1.)
            before=(root/"system/controlDict").read_text()
            half=m.control(root,140.,job,.5)
            after=(root/"system/controlDict").read_text()
            self.assertEqual(half["max_delta_t"],normal["max_delta_t"]/2)
            self.assertEqual(half["max_Courant"],normal["max_Courant"]/2)
            self.assertEqual(before.replace("maxCo 0.125;","maxCo 0.0625;").replace("maxDeltaT 0.02;","maxDeltaT 0.01;"),after)
            self.assertEqual(m.kg.hashes(root,True),static)

    def test_finite_window_balance_cannot_be_replaced_by_drift(self):
        import openfoam_kg1978_long_history as m
        fields={k:{"mean":v} for k,v in (("keq_hot",7.),("keq_cold",8.),("velocity_rms",.1),("mean_theta",.3))}
        w=dict(values=fields,balance_relative=.125,sampled_energy={"residual_relative_to_throughput":0.})
        r=m.diagnostic([{"temperature_min":.01,"temperature_max":.99}],[w,w],[True])
        self.assertTrue(r["checks"]["heat_drift"])
        self.assertFalse(r["checks"]["wall_balance"])
        self.assertFalse(r["finite_window_screen_passed"])
        self.assertFalse(r["validation_passed"])


    def test_independently_regenerated_float_mesh_allows_only_roundoff(self):
        import numpy as np
        import openfoam_kg1978_long_history as m
        a=np.array([0.,.123,1.])
        b=np.nextafter(a,np.inf)
        self.assertLess(m.mesh_replay(a,b),1e-15)
        b[1]+=1e-9
        with self.assertRaises(AssertionError):m.mesh_replay(a,b)
        with self.assertRaises(AssertionError):m.mesh_replay(np.array([1,2]),np.array([1,3]))
