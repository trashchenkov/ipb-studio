import math
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"femm"))
import shell_intermediate_study as m
import shell_unequal_study as u
import shell_connection_study as sc

class IntermediateBondsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base,cls.response,cls.prior=m.load_sources()

    def test_one_section_matches_unequal(self):
        for r in u.CASES.values():
            a=m.predict(self.base,self.response,[100],[r[:3],r[3:]])
            b=u.predict(self.base,self.response,100,r)
            self.assertLess(sc.vnorm(sc.subtract(sc.uv(a["sections"][0]["shell_current_rms_A"]),sc.uv(b["shell_current_rms_A"]))),1e-8)
            self.assertAlmostEqual(a["total_losses_W"],b["total_losses_W"],places=5)

    def test_symmetric_midpoint_has_no_link_current(self):
        c=m.CASES["symmetric"];a=m.predict(self.base,self.response,c["lengths_m"],c["links_microohm"])
        self.assertLess(sc.vnorm(sc.uv(a["station_current_rms_A"][1])),1e-8)
        self.assertLess(sc.vnorm(sc.subtract(sc.uv(a["sections"][0]["shell_current_rms_A"]),sc.uv(a["sections"][1]["shell_current_rms_A"]))),1e-8)

    def test_ideal_station_decouples_sections(self):
        c=m.CASES["ideal_middle"];I=m.solve(self.base,c["lengths_m"],c["links_microohm"])
        for k,L in enumerate(c["lengths_m"]):
            r=c["links_microohm"]
            v=u.current_for(self.base,L,r[k]+r[k+1])
            self.assertLess(sc.vnorm(sc.subtract(I[k],v)),1e-8)
        p=m.predict(self.base,self.response,c["lengths_m"],c["links_microohm"])
        self.assertGreater(abs(sc.uv(p["station_current_rms_A"][1])[1]),8000)
        self.assertEqual(sum(p["station_link_losses_W"][1]),0)

    def test_high_resistance_recovers_no_middle(self):
        c=m.CASES["finite_middle"];r=c["links_microohm"]
        I=m.solve(self.base,c["lengths_m"],[r[0],[1e8]*3,r[2]])
        ref=u.current_for(self.base,100,r[0]+r[2])
        for a in I:self.assertLess(sc.vnorm(sc.subtract(a,ref)),1)

    def test_general_n_and_invalid_input(self):
        p=m.predict(self.base,self.response,[20,30,50],[[10]*3,[200,0,50],[10,100,20],[50,10,10]])
        self.assertEqual(len(p["sections"]),3)
        self.assertLess(p["max_kcl_residual_A"],1e-8)
        self.assertLess(max(p["section_loop_residual_relative"]),1e-5)
        with self.assertRaises(ValueError):m.solve(self.base,[100],[[10]*3])
        with self.assertRaises(ValueError):m.solve(self.base,[0],[[10]*3,[10]*3])
        with self.assertRaises(ValueError):m.solve(self.base,[100],[[10]*3,[-1,0,0]])
