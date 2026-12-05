"""Geometry and Lua contract checks; not a replacement for a FEMM solve."""
import copy
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
from geometry import four_angles, phase_centers
BASE=json.loads((ROOT/"femm/example_job.json").read_text())
ANGLES=json.loads((ROOT/"femm/four_angles_job.json").read_text())


class GeometryTests(unittest.TestCase):
    def generate(self,job):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"job.json").write_text(json.dumps(job))
            result=subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],capture_output=True,text=True)
            lua=p/f"case_{job['electrical']['mode']}.lua"
            return result,lua.read_text() if lua.exists() else ""

    def test_equal_area_and_polygon_areas(self):
        g=ANGLES["geometry"]
        profiles,area=four_angles(g,g["shell_outer_diameter_mm"]/2-g["shell_wall_mm"])
        expected=math.pi*BASE["geometry"]["conductor_wall_mm"]*(BASE["geometry"]["conductor_outer_diameter_mm"]-BASE["geometry"]["conductor_wall_mm"])
        self.assertAlmostEqual(area,expected,places=7)
        self.assertEqual(len(profiles),4)
        for polygon,label in profiles:
            shoelace=sum(x1*y2-x2*y1 for (x1,y1),(x2,y2) in zip(polygon,polygon[1:]+polygon[:1]))
            self.assertAlmostEqual(abs(shoelace)/2,area/4,places=7)
            self.assertTrue(all(x*label[0]>0 and y*label[1]>0 for x,y in polygon))

    def test_parallel_phase_and_four_labels(self):
        for mode in ("bonded","isolated"):
            job=copy.deepcopy(ANGLES);job["electrical"]["mode"]=mode
            run,lua=self.generate(job)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(lua.count("mi_addsegment("),72)
            for k,ph in enumerate("ABC",1):
                self.assertRegex(lua,rf'mi_addcircprop\("phase_{k}",.*?,0\)')
                self.assertEqual(len(re.findall(rf'label\([^\n]+"Conductor_{ph}","phase_{k}",{k},',lua)),4)
            self.assertIn("mo_blockintegral(7)",lua)

    def test_triangle(self):
        job=copy.deepcopy(ANGLES)
        p=job["geometry"]["phase_pitch_mm"]
        job["geometry"]["phase_centers_mm"]=[[-p/2,0],[p/2,0],[0,p*math.sqrt(3)/2]]
        centers=phase_centers(job["geometry"],job["geometry"]["shell_outer_diameter_mm"]/2)
        self.assertAlmostEqual(math.dist(centers[0],centers[2]),p)
        run,lua=self.generate(job)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertIn(f"circle(0,{format(p*math.sqrt(3)/2,'.12g')},",lua)

    def test_reject_bad_geometry_and_unsupported_thermal(self):
        for changes in ({"conductor_gap_x_mm":0},{"conductor_width_mm":2000},{"conductor_profile_thickness_mm":500},{"phase_centers_mm":[[0,0],[0,0],[2000,0]]}):
            job=copy.deepcopy(ANGLES);job["geometry"].update(changes)
            run,_=self.generate(job);self.assertNotEqual(run.returncode,0)
        job=copy.deepcopy(ANGLES);job["thermal"]={}
        run,_=self.generate(job);self.assertNotEqual(run.returncode,0)

    def test_row_boundary_contains_field_grid(self):
        job=copy.deepcopy(BASE)
        job["geometry"].update(conductor_outer_diameter_mm=180,conductor_wall_mm=5,
            shell_outer_diameter_mm=300,shell_wall_mm=4,phase_pitch_mm=5000)
        for radius in (5301, math.hypot(5400,1750)+0.01):
            job["solver"]["outer_radius_mm"]=radius
            run,_=self.generate(job)
            self.assertNotEqual(run.returncode,0)
            self.assertIn("Outer boundary",run.stderr)
        job["solver"]["outer_radius_mm"]=6500
        run,lua=self.generate(job)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertIn("label(0,3500,",lua)

    def test_large_row_exterior_air_label_is_outside_shell(self):
        job=copy.deepcopy(BASE)
        job["geometry"].update(conductor_outer_diameter_mm=6500,
            shell_outer_diameter_mm=8000,phase_pitch_mm=9000)
        job["solver"]["outer_radius_mm"]=18000
        run,lua=self.generate(job)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertIn('label(0,17500,"Air","<None>",0,250)',lua)
        self.assertNotIn('label(0,3500,"Air","<None>",0,250)',lua)
