from pathlib import Path
import math
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import geometry_study as gs
import thermal_layout_study as m
import coupled_thermal_field_study as ct

class LayoutTests(unittest.TestCase):
    def test_triangle_jobs_and_material_temperature_feedback(self):
        used=ct.initial_temperatures();used["B"]["shell_C"]=65
        for shape,mode in m.CASES:
            j=m.job_for(shape,mode,used)
            centers=j["geometry"]["phase_centers_mm"];pitch=j["geometry"]["phase_pitch_mm"]
            for a,b in ((0,1),(1,2),(0,2)):self.assertAlmostEqual(math.dist(centers[a],centers[b]),pitch)
            self.assertEqual(j["materials"]["phase_temperatures_C"],used)
            self.assertNotIn("thermal",j)
            with tempfile.TemporaryDirectory() as d:
                p=Path(d);gs.dump(p/"job.json",j)
                subprocess.run([sys.executable,str(gs.HERE/"generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                lua=(p/f"case_{mode}.lua").read_text()
                self.assertIn("heat_elements_"+mode+".csv",lua)
                self.assertIn("heat_sample",lua)
