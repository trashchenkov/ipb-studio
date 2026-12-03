import math
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import fault_force_study as f

class FaultForceStudyTest(unittest.TestCase):
    def test_controlled_AB(self):
        for mode in f.MODES:
            a,b,c=[f.job_for(mode,ka,h) for ka,h in f.STATES]
            self.assertEqual(len(f.EXPECTED),6)
            self.assertEqual(a["geometry"],b["geometry"])
            self.assertEqual(a["materials"],b["materials"])
            self.assertEqual(a["solver"],b["solver"])
            for ka,j in [(20,a),(100,b),(100,c)]:
                self.assertEqual(j["electrical"]["fault_phasors_rms_A"],[{"re":ka*1000,"im":0},{"re":-ka*1000,"im":0},{"re":0,"im":0}])
                self.assertEqual(j["fault_case"]["type"],"harmonic_section")
                self.assertTrue(j["solver"]["force_density_export"])
            self.assertEqual({k:v for k,v in b.items() if k!="solver"},{k:v for k,v in c.items() if k!="solver"})
            self.assertEqual([k for k in b["solver"] if b["solver"][k]!=c["solver"][k]],["mesh_mm"])

    def test_compare_coefficients_scaling(self):
        def sample(factor):
            item={"phase":"A","region":"main",**{k:factor*(i+1) for i,k in enumerate(f.KEYS)}}
            item["sectors"]=[{"radial":[factor,0,0],"tangential":[0,factor,0]}]*72
            return {"regions":[item],"profiles":[{**item,"profile":"NE"}]}
        a,b=sample(1),sample(25)
        r=f.compare(a,b,25,"test")
        self.assertEqual(r["regions"]["max_delta_N_per_m"],0)
        self.assertEqual(r["profiles"]["normalized_by_max_reference_percent"],0)
        self.assertEqual(r["sectors"][0]["components"][0]["relative_percent"],0)
        self.assertGreater(f.compare(a,b,1,"wrong")["regions"]["max_delta_N_per_m"],0)

    def test_peak_sampling(self):
        r=dict(zip(f.KEYS,[3,4,0,0,0,0]))
        self.assertAlmostEqual(f.sampled_peak(r),5)
        r=dict(zip(f.KEYS,[0,0,5,0,0,0]))
        self.assertAlmostEqual(f.sampled_peak(r),5)
