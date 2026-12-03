import itertools
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import agrawal_force_study as a
import geometry_study as gs

class AgrawalForceStudyTest(unittest.TestCase):
    def test_source_and_phase_currents(self):
        self.assertEqual(a.AB_TEST_A,113460)
        self.assertEqual(a.RATING_A,122000)
        self.assertEqual(len(a.EXPECTED),8)
        for shape,mode,regime in a.EXPECTED:
            j=a.job_for(shape,mode,regime)
            e=j["electrical"];p=[complex(x["re"],x["im"]) for x in e["fault_phasors_rms_A"]]
            self.assertLess(abs(sum(p)),1e-8)
            if regime=="ab_test":self.assertEqual(p,[113460,-113460,0])
            else:
                for v in p:self.assertAlmostEqual(abs(v),122000,places=7)
                self.assertLess(p[1].imag,0)
                self.assertGreater(p[2].imag,0)
            self.assertEqual(e["phase_current_rms_A"],a.AB_TEST_A if regime=="ab_test" else a.RATING_A)
            self.assertEqual(j["reference_basis"]["rated_duration_s"],1)
            self.assertTrue(j["require_circuit_diagnostics"])
            self.assertTrue(j["solver"]["force_density_export"])

    def test_only_shape_and_shell_mode_vary_for_each_current(self):
        for regime in a.REGIMES:
            c=a.job_for("circular","bonded",regime)
            s=a.job_for("four_angles","bonded",regime)
            self.assertAlmostEqual(gs.metal_areas(c["geometry"])["main"],gs.metal_areas(s["geometry"])["main"],places=6)
            self.assertEqual({k:v for k,v in c.items() if k!="geometry"},{k:v for k,v in s.items() if k!="geometry"})
            b=a.job_for("four_angles","isolated",regime)
            self.assertEqual({k:v for k,v in s.items() if k!="electrical"},{k:v for k,v in b.items() if k!="electrical"})
            self.assertEqual({k:v for k,v in s["electrical"].items() if k!="mode"},{k:v for k,v in b["electrical"].items() if k!="mode"})

    def test_generate_all_real_job_variants(self):
        for k in a.EXPECTED:
            with tempfile.TemporaryDirectory() as d:
                p=Path(d);a.prepare(p,*k)
                subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                self.assertIn("force_elements_", (p/("case_"+k[1]+".lua")).read_text())

    def test_incomplete_summary_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AssertionError):a.summary(Path(d),Path(d)/"out")
