"""Static and numerical checks of the experiment contract; real solves are in Actions."""
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import geometry_study as study
from geometry import phase_centers


class GeometryStudyTest(unittest.TestCase):
    def test_controlled_matrix(self):
        jobs=[study.make_job(*case) for case in itertools.product(study.SHAPES,study.LAYOUTS,study.MODES,study.MESHES)]
        self.assertEqual(len(jobs),24)
        areas=[study.metal_areas(j["geometry"]) for j in jobs]
        for a in areas:self.assertAlmostEqual(a["main"],areas[0]["main"],places=6)
        for j in jobs:
            g=j["geometry"];r=g["shell_outer_diameter_mm"]/2
            c=phase_centers(g,r)
            self.assertAlmostEqual(sum(x for x,y in c),0,places=8)
            self.assertAlmostEqual(sum(y for x,y in c),0,places=8)
            self.assertEqual(j["electrical"]["phase_current_rms_A"],20000)
            self.assertEqual(j["solver"]["outer_radius_mm"],12000)
            self.assertEqual(len(j["solver"]["external_probe_points_mm"]),72)
            for (x,y) in study.points():
                self.assertGreater(min(math.hypot(x-a,y-b)-r for a,b in c),0)

    def test_optional_direct_probe_export(self):
        job=study.make_job("four_angles","triangle","isolated",4)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);f=p/"job.json";f.write_text(json.dumps(job))
            cmd=[sys.executable,str(ROOT/"femm/generate.py"),"--job",str(f),"--outdir",str(p)]
            subprocess.run(cmd,check=True,capture_output=True)
            lua=(p/"case_isolated.lua").read_text()
            self.assertIn('external_isolated.csv',lua)
            self.assertIn('mesh_isolated.csv',lua)
            self.assertEqual(lua.count('local A,Bx,By=mo_getpointvalues('),73)
            self.assertIn('mo_numelements()',lua)
            self.assertEqual(lua.count('\ndo\nlocal A,Bx,By=mo_getpointvalues('),72)
            job["solver"]["external_probe_points_mm"]=[job["geometry"]["phase_centers_mm"][0]]
            f.write_text(json.dumps(job))
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)

    def test_missing_results_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AssertionError):study.summary(Path(d),Path(d)/"report")
