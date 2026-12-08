import copy
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import return_network_thermal as rt
import geometry_study as gs

class ReturnThermalTests(unittest.TestCase):
    def test_real_preflight_and_export(self):
        for f in sorted((ROOT/"femm/return_thermal_cases").glob("*.json")):
            req=gs.read(f);old=copy.deepcopy(req)
            with self.subTest(case=f.stem):
                b,g,L,R,G,t,gt,u=rt.validate(req)
                self.assertEqual(rt.preflight(req)["solves_per_iteration"],7*len(L))
                self.assertEqual(req,old)
                job=rt.direct_job(b,g,t[0],u[0],[1+2j,3+4j,5+6j,-9-12j])
                with tempfile.TemporaryDirectory() as d:
                    p=Path(d);gs.dump(p/"job.json",job)
                    subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True)
                    lua=(p/"case_prescribed_return.lua").read_text()
                    self.assertIn("or grp==20 then",lua)
                    self.assertIn("elseif grp==20 then sigma=",lua)
                    self.assertIn("heat_elements_prescribed_return.csv",lua)
                    job["fault_case"]={};gs.dump(p/"job.json",job)
                    a=subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],capture_output=True,text=True)
                    self.assertNotEqual(a.returncode,0)

    def test_invalid_return_cooling_and_temperature(self):
        req=gs.read(ROOT/"femm/return_thermal_cases/circular-open-middle.json")
        for change in ({"return_thermal":[]},{"return_initial_temperatures_C":[201,50]},{"return_initial_temperatures_C":[True,50]}):
            with self.subTest(change=change),self.assertRaises(ValueError):rt.validate({**req,**change})
        for key,value in (("h_out_W_m2K",0),("k_W_mK",-1),("emissivity",1.1)):
            bad=copy.deepcopy(req);bad["return_thermal"][0][key]=value
            with self.assertRaises(ValueError):rt.validate(bad)
