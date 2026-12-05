import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class TopologyTests(unittest.TestCase):
    def test_annulus_identical_polygon_and_native_projection(self):
        import math
        import numpy as np
        import openfoam_topology_study as st
        import openfoam_gap_study as of
        ri,ro=1.8,2.8
        areas=[]
        for n,split in ((12,1),(24,2)):
            xy,tri,walls=st.ring_mesh(ri,ro,n,216,split)
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/"mesh";j=of.setup(p,xy,tri,walls,10000.,{"kind":"test"})
                areas.append(j["area_normalized"])
                with np.load(p/"mesh.npz") as raw:
                    c=raw["cell_centers"][:,:2];normal=raw["face_normals"];area=raw["face_areas"]
                    T=np.log(ro/np.linalg.norm(c,axis=1))/math.log(ro/ri)
                exact=2*math.pi/math.log(ro/ri)
                text="hot\n{type fixedValue; value uniform 301;}\ncold\n{type fixedValue; value uniform 300;}"
                self.assertLess(abs(of.wall_flux(p,j,T,text,"hot")/exact-1),.03)
                self.assertLess(abs(-of.wall_flux(p,j,T,text,"cold")/exact-1),.03)
                # Manufacture unit native outward normal derivatives.
                parts=[]
                for k,sign in (("hot",1),("cold",-1)):
                    a=j["patches"][k]["start"];b=a+j["patches"][k]["count"]
                    v=[of.vector(x*sign) for x in normal[a:b]]
                    parts.append(k+"\n{type calculated; value nonuniform List<vector>\n"+of.foam_list(v)+";\n}")
                flux=st.native_flux_from_gradient(p,j,"\n".join(parts))
                for k in ("hot","cold"):
                    a=j["patches"][k]["start"];b=a+j["patches"][k]["count"]
                    self.assertAlmostEqual(flux[k],float(area[a:b].sum()/of.DEPTH),places=9)
        self.assertAlmostEqual(areas[0],areas[1],places=10)
    def test_corrected_cavity_differs_only_in_diffusion(self):
        import openfoam_topology_study as st
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.dict(st.CASES,{"a":("cavity","tri",4,"limited","limited","gauss"),
                "b":("cavity","tri",4,"limited","corrected","gauss")}):
            a,b=Path(d)/"a",Path(d)/"b"
            st.prepare(a,"a");st.prepare(b,"b")
            self.assertEqual((a/"system/fvSchemes").read_text().replace("limited 0.3333333333","corrected"),(b/"system/fvSchemes").read_text())
            for f in ("system/fvSolution","system/controlDict","constant/polyMesh/faces"):
                self.assertEqual((a/f).read_bytes(),(b/f).read_bytes())
