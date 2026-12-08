"""Check the real generator/preflight path without a Windows solver."""
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import geometry_study as gs
import shell_network_thermal as nt

class CoupledNetworkPreflight(unittest.TestCase):
    def cases(self):
        for p in sorted((ROOT/"femm/network_cases").glob("*.json")):
            net=gs.read(p)
            net["lengths_m"]=[30,70]
            net["links_microohm"]=[[10,500,10],[200,100,200],[10,10,10]]
            net["electromagnetic_job"]["electrical"]["phase_current_rms_A"]=5000
            yield p.stem,dict(schema=nt.SCHEMA,network=net,section_thermal=[
                dict(ambient_C=25,h_out_W_m2K=10),dict(ambient_C=35,h_out_W_m2K=7)])

    def test_pilot_preflight_both_geometries(self):
        for name,req in self.cases():
            with self.subTest(case=name):
                original=copy.deepcopy(req)
                result=nt.preflight(req)
                self.assertEqual(result["solves_per_iteration"],10)
                self.assertEqual(req,original)

    def test_prescribed_nonzero_currents_and_guard(self):
        for name,req in self.cases():
            base,L,R,t,u=nt.validate(req)
            j=nt.direct_job(base,t[0],u[0],[1000+200j,-300-100j,-700-100j])
            for invalid in (False,True):
                with self.subTest(case=name,invalid=invalid), tempfile.TemporaryDirectory() as d:
                    job=copy.deepcopy(j)
                    if invalid:job["fault_case"]={}
                    folder=Path(d);gs.dump(folder/"job.json",job)
                    run=subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),
                        "--job",str(folder/"job.json"),"--outdir",str(folder)],
                        capture_output=True,text=True)
                    if invalid:
                        self.assertNotEqual(run.returncode,0)
                        self.assertIn("Heat-field export requires nominal",run.stderr)
                    else:
                        self.assertEqual(run.returncode,0,run.stderr)
                        lua=(folder/"case_prescribed_shells.lua").read_text()
                        self.assertIn("heat_elements_prescribed_shells.csv",lua)
                        self.assertIn("heat_nodes_prescribed_shells.csv",lua)
                        self.assertIn("prescribed_shell_1",lua)
