import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import geometry_study as gs


class IABCTests(unittest.TestCase):
    def generate(self,job):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);gs.dump(p/"job.json",job)
            r=subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),
                              "--outdir",str(p)],capture_output=True,text=True)
            f=p/"case_bonded.lua"
            return r,f.read_text() if f.is_file() else ""

    def test_legacy_and_iabc_geometry(self):
        j=gs.make_job("four_angles","row","bonded",2)
        j["solver"].update(force_density_export=True,external_air_mesh_mm=62.5)
        a,legacy=self.generate(j)
        self.assertEqual(a.returncode,0,a.stderr)
        self.assertIn('circle(0,0,12000,"A0")',legacy)
        self.assertNotIn("mi_makeABC(",legacy)
        j["solver"]["iabc_layers"]=7
        b,open_model=self.generate(j)
        self.assertEqual(b.returncode,0,b.stderr)
        self.assertNotIn('circle(0,0,12000,"A0")',open_model)
        self.assertEqual(open_model.count("mi_makeABC(7,12000,0,0,0)"),1)
        self.assertLess(open_model.index("mi_makeABC("),open_model.index("mi_saveas("))
        self.assertEqual(open_model.replace("mi_makeABC(7,12000,0,0,0)\n",""),
                         legacy.replace('circle(0,0,12000,"A0")\n',""))

    def test_reject_invalid_and_heat_export(self):
        base=gs.make_job("circular","row","bonded",2)
        for val in (True,0,11,7.0,None,"7"):
            j=copy.deepcopy(base);j["solver"]["iabc_layers"]=val
            r,_=self.generate(j)
            self.assertNotEqual(r.returncode,0)
            self.assertIn("iabc_layers",r.stderr)
        j=copy.deepcopy(base);j["solver"].update(iabc_layers=7,heat_field_export=True)
        r,_=self.generate(j);self.assertNotEqual(r.returncode,0)
        self.assertIn("IABC pilot",r.stderr)


if __name__=="__main__":
    unittest.main()
