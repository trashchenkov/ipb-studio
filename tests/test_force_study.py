"""Static tests; real FEMM integration and plots are checked in the force study."""
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import force_study as f
import geometry_study as gs

class ForceTest(unittest.TestCase):
    def test_harmonic_identity(self):
        j=2+3j;bx=5-7j;by=-1+4j
        d=f.density(j,bx,by)
        for k in range(30):
            theta=k*math.pi/15
            exp=complex(math.cos(theta),math.sin(theta))
            z=(j*exp).real
            a=f.at_angle(d,theta)
            self.assertAlmostEqual(a[0],-z*(by*exp).real)
            self.assertAlmostEqual(a[1],z*(bx*exp).real)

    def test_current_and_force_scale(self):
        a=f.accumulator()
        # 2 A/mm² peak and 0.1 T in phase, 100 mm² -> 200 A and +10 N/m mean.
        f.accumulate(a,100e-6,2e6+0j,f.density(2e6+0j,.1+0j,0j))
        self.assertAlmostEqual(a["current"].real,200)
        self.assertAlmostEqual(a["force"][1],10)
        self.assertAlmostEqual(a["force"][4],10)
        ref={"area_mm2":100,"I_re_peak_A":200,"I_im_peak_A":0,**dict(zip(f.COMPONENTS,[0,10,0,0,10,0]))}
        f.validate_integral(a,ref,"fixture")
        ref[f.COMPONENTS[1]]=-10
        with self.assertRaises(AssertionError):f.validate_integral(a,ref,"wrong sign")

    def test_generator_contract(self):
        for shape in ("circular","four_angles"):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)
                f.prepare(p,shape,"row","bonded",4)
                subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                lua=(p/"case_bonded.lua").read_text()
                self.assertIn('mo_smooth("off")',lua)
                self.assertIn('force_elements_bonded.csv',lua)
                self.assertIn('local J=Je+Js',lua)
                self.assertIn('mo_getelement(el)',lua)
                self.assertEqual(lua.count('mo_selectblock('),12 if shape=="four_angles" else 0)
                j=gs.read(p/"job.json");del j["solver"]["force_density_export"];gs.dump(p/"job.json",j)
                subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                self.assertNotIn('force_elements_bonded.csv',(p/"case_bonded.lua").read_text())
