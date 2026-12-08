import copy
import math
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import distributed_thermal as dt
import geometry_study as gs

class DistributedJobTests(unittest.TestCase):
    def setUp(self):
        self.jobs={p.stem:gs.read(p) for p in (ROOT/"femm"/"distributed_cases").glob("*.json")}
    def test_three_real_jobs_generate(self):
        self.assertEqual(len(self.jobs),5)
        for name,j in self.jobs.items():
            with self.subTest(name=name):
                original=copy.deepcopy(j)
                base,t,used=dt.preflight(j)
                magnetic=dt.magnetic_job(base,t,used)
                self.assertEqual(j,original)
                self.assertTrue(magnetic["solver"]["heat_field_export"])
                self.assertEqual(magnetic["materials"]["phase_temperatures_C"],used)
                self.assertEqual(magnetic["geometry"],j["electromagnetic_job"]["geometry"])
                self.assertNotIn("thermal",magnetic)
                self.assertTrue(all(k>0 for k in dt.gap_values(base["geometry"],t,used).values()))
    def test_invalid_jobs(self):
        a=self.jobs["four-angles-triangle"]
        for changes in ({"gap_model":"agrawal_circular"},{"eps_shell_inner":0},{"gap_k_W_mK":.001},{"ambient_C":200},{"max_iterations":True},{"sun":800}):
            j=copy.deepcopy(a);j["thermal"].update(changes)
            with self.subTest(changes=changes),self.assertRaises(ValueError):dt.validate(j)
        j=copy.deepcopy(a);j["electromagnetic_job"]["fault_case"]={}
        with self.assertRaises(ValueError):dt.validate(j)
    def test_gap_pressure_and_relaxation(self):
        g,t,used=dt.validate(self.jobs["circular-indoor"]);g=g["geometry"]
        a=dt.gap_values(g,t,used)
        b=dt.gap_values(g,{**t,"pressure_atm":4},used)
        for p in "ABC":self.assertAlmostEqual(b[p],2*a[p])
        z={p:{"conductor_C":25.,"shell_C":25.} for p in "ABC"}
        self.assertEqual(dt.gap_values(g,t,z),dict.fromkeys("ABC",t["cavity_k_W_mK"]))
        new=dt.relax(used,z,t)
        self.assertLess(abs(new["A"]["conductor_C"]-25),abs(used["A"]["conductor_C"]-25))
    def test_acceptance_requires_all_three_criteria(self):
        t=dt.DEFAULTS
        a=dict(temperature_residual_K=.04,loss_relative_change=.0005,gap_k_relative_residual=.001)
        self.assertTrue(dt.accepted(a,t))
        for k,v in (("temperature_residual_K",.06),("loss_relative_change",None),("gap_k_relative_residual",.003)):
            self.assertFalse(dt.accepted({**a,k:v},t))
