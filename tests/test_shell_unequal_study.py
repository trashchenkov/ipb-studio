from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import shell_unequal_study as u
import shell_connection_study as sc
import shell_length_study as sl

class UnequalLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base,cls.response=u.load_sources()
    def test_equal_limit(self):
        for L,R in [(8,0),(50,1),(100,10),(300,100)]:
            a=u.predict(self.base,self.response,L,[R*500]*6)
            b=sl.predict(self.base,self.response,L,R)
            self.assertLess(sc.vnorm(sc.subtract(sc.uv(a["shell_current_rms_A"]),sc.uv(b["shell_current_rms_A"]))),1e-8)
            self.assertLess(max(abs(x-y) for x,y in zip(a["external_samples_mT"],b["external_samples_mT"])),1e-10)
            self.assertAlmostEqual(a["end_losses_W"],b["end_losses_W"],places=5)
    def test_moving_defect(self):
        a=u.predict(self.base,self.response,100,u.CASES["b_start200"])
        b=u.predict(self.base,self.response,100,u.CASES["b_end200"])
        self.assertEqual(a["shell_current_rms_A"],b["shell_current_rms_A"])
        self.assertEqual(a["external_samples_mT"],b["external_samples_mT"])
        self.assertEqual(a["link_losses_W"][1],b["link_losses_W"][4])
        self.assertAlmostEqual(a["end_losses_W"],b["end_losses_W"],places=7)
    def test_kcl_and_power(self):
        for name,values in u.CASES.items():
            r=u.predict(self.base,self.response,100,values)
            self.assertLess(abs(sum(sc.uv(r["shell_current_rms_A"]))),1e-8)
            self.assertAlmostEqual(sum(r["link_losses_W"]),r["end_losses_W"])
            self.assertEqual(u.job_for(self.base,name)["geometry"]["display_length_m"],8)
        with self.assertRaises(ValueError):u.current_for(self.base,100,[0,0,0,0,0,-1])
        with self.assertRaises(ValueError):u.current_for(self.base,0,[0]*6)
