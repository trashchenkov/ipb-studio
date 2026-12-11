import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle","matplotlib")),"Dedicated IABC tests")
class MetalRadiusTests(unittest.TestCase):
    def test_only_one_control_changes(self):
        import exterior_iabc_metal_radius as m
        self.assertEqual(len(m.CASES),4)
        for state,(shape,axis) in m.CASES.items():
            case=m.audit.PINS[shape+"-fine"][0]
            baseline=m.air.job_for(case,7,31.25)
            key,value=m.CONTROLS[axis]
            self.assertNotEqual(baseline["solver"][key],value)
            baseline["solver"][key]=value
            self.assertEqual(baseline,m.job_for(state))
