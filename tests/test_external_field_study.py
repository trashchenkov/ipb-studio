"""Verify controlled independent parameter changes and actual Lua mesh assignments."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import geometry_study as gs
import external_field_study as ext

class ExternalFieldTest(unittest.TestCase):
    def test_design(self):
        for l,m in itertools.product(gs.LAYOUTS,gs.MODES):
            jobs={s:ext.job_for(l,m,s) for s,*_ in ext.STATES}
            self.assertEqual(len(jobs),6)
            for _,h,air,r in ext.STATES:
                self.assertGreaterEqual(r,12000)
            for new,old,_ in ext.PAIRS:
                a,b=jobs[new],jobs[old]
                self.assertEqual({k:v for k,v in a.items() if k!="solver"},{k:v for k,v in b.items() if k!="solver"})
                self.assertEqual(len([k for k in a["solver"] if a["solver"][k]!=b["solver"][k]]),1)
            for j in jobs.values():self.assertEqual(j["solver"]["external_probe_points_mm"],gs.points())

    def test_lua_air_and_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);f=p/"job.json"
            j=ext.job_for("row","bonded","radius24")
            f.write_text(json.dumps(j))
            cmd=[sys.executable,str(ROOT/"femm/generate.py"),"--job",str(f),"--outdir",str(p)]
            subprocess.run(cmd,check=True,capture_output=True)
            lua=(p/"case_bonded.lua").read_text()
            self.assertIn('circle(0,0,24000,"A0")',lua)
            self.assertIn('label(0,23500,"Air","<None>",0,62.5)',lua)
            self.assertIn('label(0,0,"Air","<None>",0,35)',lua)
            j["solver"]["external_air_mesh_mm"]=0
            f.write_text(json.dumps(j))
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
    def test_missing_cases(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AssertionError):ext.summary(Path(d),Path(d)/"report")
