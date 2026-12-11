import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))


@unittest.skipUnless(importlib.util.find_spec("numpy"),"Dedicated IABC matrix workflow")
class IABCMatrixTests(unittest.TestCase):
    def test_full_matrix_reuses_only_original_pilot(self):
        import exterior_iabc_matrix as m
        self.assertEqual(len(m.CASES),8)
        self.assertEqual(len(m.NEW_CASES),7)
        self.assertNotIn(m.REUSED,m.NEW_CASES)
        self.assertEqual(m.job_for(m.REUSED),m.pilot.job_for("r12-air62"))
        for name,(shape,layout,mode) in m.CASES.items():
            j=m.job_for(name)
            self.assertEqual(j["geometry"].get("conductor_shape","circular"),shape)
            self.assertEqual("phase_centers_mm" in j["geometry"],layout=="triangle")
            self.assertEqual(j["electrical"]["mode"],mode)
            self.assertEqual(j["solver"]["iabc_layers"],7)
            self.assertEqual(j["solver"]["mesh_mm"],2)

    def test_all_new_lua_are_nominal_same_solve_exports(self):
        import exterior_iabc_matrix as m
        for name in m.NEW_CASES:
            with self.subTest(case=name),tempfile.TemporaryDirectory() as d:
                p=Path(d);j=m.job_for(name);m.gs.dump(p/"job.json",j)
                r=subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),
                    "--outdir",str(p)],capture_output=True,text=True)
                self.assertEqual(r.returncode,0,r.stderr)
                mode=j["electrical"]["mode"]
                lua=(p/f"case_{mode}.lua").read_text()
                self.assertEqual(lua.count("mi_makeABC(7,12000,0,0,0)"),1)
                self.assertNotIn('circle(0,0,12000,"A0")',lua)
                self.assertIn(f"force_elements_{mode}.csv",lua)
                self.assertIn(f"external_{mode}.csv",lua)
