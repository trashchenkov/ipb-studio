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


class SectionSpecificTests(unittest.TestCase):
    @staticmethod
    def response(z,d):
        return {"model":{"loop_impedance_ohm_per_m":[sc.cv(row) for row in z],
                         "source_loop_voltage_V_per_m":sc.cv(d)}}

    def test_equal_response_legacy(self):
        a=self.response([[.002+.001j,.0002j],[.0002j,.003+.001j]],[1+.2j,-.6j])
        L=[20,80];R=[[10,20,30],[100,200,300],[50,60,70]]
        self.assertEqual(m.solve(a,L,R),m.solve_sections([a,a],L,R))

    def test_unequal_ideal_stations_and_balance(self):
        a=self.response([[.002,0],[0,.004]],[1,-2])
        b=self.response([[.004,0],[0,.008]],[1,-2])
        L=[20,80];R=[[0]*3 for _ in range(3)]
        I=m.solve_sections([a,b],L,R)
        self.assertEqual(I,[[-500+0j,500+0j,0j],[-250+0j,250+0j,0j]])
        V=[[0j]*3,[0j]*3]
        c=m.closure_sections([a,b],L,R,I,V,100)
        self.assertEqual(c["link_losses_W"],0)
        self.assertEqual(c["max_kcl_residual_A"],0)
        self.assertEqual(max(c["section_loop_residual_relative"]),0)

    def test_unequal_finite_contacts_kvl_and_power(self):
        bases=[self.response([[.002+.001j,.0003],[.0003,.003+.002j]],[1+.2j,-.8j]),
               self.response([[.004+.002j,.0001],[.0001,.006+.003j]],[.8-.1j,-.6j])]
        L=[20,80];R=[[1000,2000,3000],[5000,3000,4000],[2000,1000,5000]]
        I=m.solve_sections(bases,L,R)
        V=[]
        for base,cur in zip(bases,I):
            model=base["model"]
            z=[sc.uv(row) for row in model["loop_impedance_ohm_per_m"]]
            d=sc.uv(model["source_loop_voltage_V_per_m"])
            v=[a+b for a,b in zip(d,sc.mm(z,cur[:2]))]
            V.append(v+[0j])
        c=m.closure_sections(bases,L,R,I,V,10000)
        self.assertLess(max(c["section_loop_residual_relative"]),1e-10)
        self.assertLess(abs(c["shell_power_balance_residual_W"]),1e-8)
        self.assertGreater(c["link_losses_W"],0)
        with self.assertRaises(ValueError):m.solve_sections(bases[:1],L,R)
        with self.assertRaises(ValueError):m.closure_sections(bases[:1],L,R,I,V,10000)
