import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated IABC force audit")
class IABCForceAuditTests(unittest.TestCase):
    def test_sector_parts_are_not_normalized_by_cancelled_net_force_or_each_other(self):
        import exterior_iabc_force_audit as m
        def fixture(factor):
            return {"regions":[{"phase":p,"region":r,"sectors":[
                {"start_deg":i*5,"end_deg":(i+1)*5,"radial":[(-1)**i*factor,100.,0.],
                 "tangential":[(-1)**i*factor,100.,0.]} for i in range(m.fs.N_BINS)]}
                for p in "ABC" for r in ("main","shell")]}
        rows=m.sector_change(fixture(2.),fixture(1.))
        self.assertEqual(len(rows),24)
        self.assertTrue(all(v["relative_percent"]==(100. if v["part"]=="mean" else 0.) for v in rows))
