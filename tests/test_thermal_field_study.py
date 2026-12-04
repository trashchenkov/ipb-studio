import importlib.util
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"femm"))
import thermal_field_study as t
import geometry_study as gs

class ThermalExportTests(unittest.TestCase):
    def test_optional_export_and_geometry(self):
        for s,m,h in t.CASES:
            with tempfile.TemporaryDirectory() as d:
                p=Path(d);j=t.job_for(s,m,h);gs.dump(p/"job.json",j)
                subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                lua=(p/f"case_{m}.lua").read_text()
                self.assertIn("heat_elements_"+m+".csv",lua)
                self.assertIn("heat_nodes_"+m+".csv",lua)
                self.assertIn("heat_sample",lua)
                self.assertGreater(t.gap_k(j["geometry"]),.026)
                self.assertLess(t.gap_k(j["geometry"]),10)
                j["solver"].pop("heat_field_export");j["solver"].pop("heat_air_mesh_mm");gs.dump(p/"job.json",j)
                subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],check=True,capture_output=True)
                self.assertNotIn("heat_elements_", (p/f"case_{m}.lua").read_text())

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Thermal solver dependencies installed in dedicated workflow")
class ThermalSolverTests(unittest.TestCase):
    def test_radial_manufactured_uniform_source(self):
        import numpy as np
        # Disk with uniform source and Robin cooling. Exact solution:
        # T(r)=Tamb+q R/(2h)+q(R²-r²)/(4k), no radiation.
        nr,nt=20,100;radius=.5;k=20.;h=10.;q=800.;ambient=25.
        xy=[(0.,0.)];tri=[]
        for j in range(1,nr+1):
            for i in range(nt):xy.append((radius*j/nr*math.cos(2*math.pi*i/nt),radius*j/nr*math.sin(2*math.pi*i/nt)))
        for i in range(nt):tri.append([0,1+i,1+(i+1)%nt])
        for j in range(1,nr):
            a=1+(j-1)*nt;b=a+nt
            for i in range(nt):
                k2=(i+1)%nt;tri.extend([[a+i,b+i,b+k2],[a+i,b+k2,a+k2]])
        xy=np.array(xy);tri=np.array(tri);edges,_=t.exterior_edges(tri,np.ones(len(tri),int))
        sol=t.thermal_solve(xy,tri,np.full(len(tri),k),np.full((len(tri),3),q),edges,ambient,h,0.)
        exact=ambient+q*radius/(2*h)+q*(radius**2-(xy**2).sum(axis=1))/(4*k)
        self.assertLess(float(np.max(np.abs(sol["T_C"]-exact))),.04)
        self.assertLess(abs(sol["conv_W_per_m"].sum()-sol["source_W_per_m"].sum()),1e-4)
    def test_uniform_robin_radiation_and_zero_source(self):
        import numpy as np
        xy=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.]])
        tri=np.array([[0,1,2],[0,2,3]]);edges,_=t.exterior_edges(tri,np.ones(2,int))
        for q in (0.,100.):
            sol=t.thermal_solve(xy,tri,np.full(2,200.),np.full((2,3),q),edges,25.,10.,.65)
            self.assertTrue(np.all(sol["T_C"]>=25.-1e-6))
            self.assertAlmostEqual(float(sol["conv_W_per_m"].sum()+sol["rad_W_per_m"].sum()),q,places=5)
