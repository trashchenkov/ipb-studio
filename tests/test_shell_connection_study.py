import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import shell_connection_study as s
from shell_currents import prescribed_currents
import geometry_study as gs

class ShellConnectionTests(unittest.TestCase):
    def test_loop_solution_and_limits(self):
        Z=[[2e-6+3e-5j,1e-6+1e-5j],[1e-6+1e-5j,3e-6+4e-5j]]
        d0=[.4+.6j,-.7+.1j]
        for R in (0,.001,.01,.1,1,1e8):
            I=s.solve(d0,Z,R)
            self.assertAlmostEqual(abs(sum(I)),0)
            v=[a+b for a,b in zip(d0,s.mm(Z,I[:2]))]
            self.assertLess(s.vnorm([s.LENGTH_M*z+R*w for z,w in zip(v,s.loops(I))]),1e-8)
        self.assertLess(s.vnorm(s.solve(d0,Z,1e8)),1e-5)
    def test_identification(self):
        v0=[.4+.6j,-.7+.1j,0j]
        a=[v0[0]+s.BASIS_A*(2e-6+3e-5j),v0[1]+s.BASIS_A*(1e-6+1e-5j),0j]
        b=[v0[0]+s.BASIS_A*(1e-6+1e-5j),v0[1]+s.BASIS_A*(3e-6+4e-5j),0j]
        d,Z,res=s.identify(v0,a,b)
        self.assertLess(res,1e-12)
        self.assertAlmostEqual(Z[0][0],2e-6+3e-5j)
        with self.assertRaises(AssertionError):s.identify(v0,[-x for x in a],b)
    def test_explicit_shell_phasors_and_lua(self):
        j=s.basis_job("basis_a")
        self.assertEqual(prescribed_currents(j),[10000+0j,0j,-10000+0j])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);gs.dump(p/"job.json",j)
            cmd=[sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)]
            subprocess.run(cmd,check=True,capture_output=True)
            lua=(p/"case_prescribed_shells.lua").read_text()
            for k in range(1,4):self.assertIn(f'mi_addcircprop("prescribed_shell_{k}",',lua)
            self.assertIn("circuits_prescribed_shells.csv",lua)
            j["electrical"]["shell_phasors_rms_A"][2]["re"]=0
            gs.dump(p/"job.json",j)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
    def test_legacy_and_thermal_rejection(self):
        self.assertIsNone(prescribed_currents(s.basis_job("bonded")))
        j=s.basis_job("basis_b");j["thermal"]={}
        with self.assertRaises(ValueError):prescribed_currents(j)
