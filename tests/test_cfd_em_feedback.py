import copy
import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated EM feedback workflow")
class ElectromagneticFeedbackTests(unittest.TestCase):
    def base(self):
        import coupled_thermal_field_study as c
        return c.job_for("circular","bonded",{p:{"conductor_C":60.,"shell_C":40.} for p in "ABC"})

    def test_changes_only_B_conductivities(self):
        import cfd_em_feedback as m
        old=self.base();before=copy.deepcopy(old)
        new=m.update_job(old,80.,38.)
        self.assertEqual(old,before)
        self.assertEqual(new["materials"]["phase_temperatures_C"]["B"],{"conductor_C":80.,"shell_C":38.})
        for p in "AC":
            for kind in ("main","shell"):
                self.assertEqual(m.material.conductivity_ms_m(old["materials"],kind,p),
                                 m.material.conductivity_ms_m(new["materials"],kind,p))
        self.assertLess(m.material.conductivity_ms_m(new["materials"],"main","B"),
                        m.material.conductivity_ms_m(old["materials"],"main","B"))
        self.assertGreater(m.material.conductivity_ms_m(new["materials"],"shell","B"),
                        m.material.conductivity_ms_m(old["materials"],"shell","B"))

    def test_reject_unsupported_or_out_of_range(self):
        import cfd_em_feedback as m
        old=self.base()
        for t in (float("nan"),201.,-1.):
            with self.assertRaises(ValueError):m.update_job(old,t,40.)
        old["solver"]["iabc_layers"]=7
        with self.assertRaises(ValueError):m.update_job(old,80.,40.)
