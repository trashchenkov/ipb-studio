from pathlib import Path
import math
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import shell_length_study as s
import shell_connection_study as sc

class ShellLengthTests(unittest.TestCase):
    def test_ratio_and_legacy(self):
        base=s.load_base()
        for L,R in [(8,1),(50,10),(300,1)]:
            a=s.current_for(base,L,R)
            b=s.current_for(base,2*L,2*R)
            self.assertLess(sc.vnorm(sc.subtract(a,b)),1e-8)
            self.assertLess(abs(sum(a)),1e-8)
            j=s.job_for(base,L,R)
            self.assertEqual(j["geometry"]["display_length_m"],8)
            self.assertEqual(j["shell_connection"]["physical_length_m"],L)
            self.assertEqual(j["solver"]["mesh_mm"],2)
        for a in base["cases"]:
            R=a["resistance_mohm_per_shell"]
            pred=s.current_for(base,100,R)
            self.assertLess(sc.vnorm(sc.subtract(pred,sc.uv(a["job"]["electrical"]["shell_phasors_rms_A"]))),1e-8)

    def test_complex_superposition(self):
        self.assertEqual(s.interpolate(1+2j,3+4j,5+6j,1j,0),-1+4j)
        self.assertEqual(s.interpolate(1+2j,3+4j,5+6j,0,1),5+6j)
        with self.assertRaises(AssertionError):s.current_for(s.load_base(),0,1)
        with self.assertRaises(AssertionError):s.current_for(s.load_base(),100,-1)
