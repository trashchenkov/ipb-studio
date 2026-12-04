from pathlib import Path
import subprocess
import tempfile
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"femm"))
import metallic_return_study as m
import shell_connection_study as sc
from shell_currents import prescribed_currents
import geometry_study as gs

class MetallicReturnTests(unittest.TestCase):
    def test_balance_and_open_end(self):
        Z=[[complex((2 if i==j else .4)*1e-6,(5 if i==j else 1)*1e-5) for j in range(3)] for i in range(3)]
        model={"source_loop_voltage_V_per_m":sc.cv([.3+.5j,.1-.3j,-.2+.1j]),"loop_impedance_ohm_per_m":[sc.cv(row) for row in Z]}
        for links in ([0,None],[None,None],[0,0],[10,1000]):
            I=m.solve(model,100,[[10,1000,10],[10,10,10]],links)
            self.assertLess(abs(sum(I)),1e-8)
            if None in links:self.assertLess(abs(I[3]),1e-8)
            else:self.assertGreater(abs(I[3]),1)
    def test_explicit_return_and_legacy_guard(self):
        j=m.basis_job("a")
        self.assertEqual(prescribed_currents(j),[10000+0j,0j,0j])
        j.pop("return_path")
        with self.assertRaises(ValueError):prescribed_currents(j)
        for name in m.BASIS:
            j=m.basis_job(name)
            with tempfile.TemporaryDirectory() as d:
                p=Path(d);gs.dump(p/"job.json",j)
                subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                lua=(p/("case_"+j["electrical"]["mode"]+".lua")).read_text()
                self.assertIn("Return_Cu",lua);self.assertIn('return,4,',lua)
                if name=="ideal":self.assertIn('mi_addcircprop("bonded_return",0,0)',lua)
                else:self.assertIn('mi_addcircprop("return_wire",',lua)
