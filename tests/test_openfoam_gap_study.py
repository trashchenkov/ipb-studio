import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class OpenFoamTests(unittest.TestCase):
    def test_prism_mesh_and_refinement(self):
        import numpy as np
        import openfoam_gap_study as m
        xy=np.array([[0.,0.],[1.,0.],[1.,1.],[0.,1.]])
        tri=np.array([[0,1,2],[0,3,2]])  # intentionally reversed second cell
        walls={"hot":np.array([[0,3]]),"cold":np.array([[1,2]]),"insulated":np.array([[0,1],[2,3]])}
        a,b,c=m.refine(xy,tri,walls)
        self.assertEqual(len(b),8)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"case";j=m.setup(p,a,b,c,1000.,{"kind":"test"})
            self.assertEqual(j["cells"],8)
            self.assertEqual(j["patches"]["frontAndBack"]["count"],16)
            self.assertAlmostEqual(j["area_normalized"],1.)
            self.assertTrue((p/"constant/polyMesh/neighbour").is_file())
            with np.load(p/"mesh.npz",allow_pickle=False) as raw:
                neigh=raw["neighbours"];own=raw["owners"][:len(neigh)]
            self.assertEqual(list(zip(own,neigh)),sorted(zip(own,neigh)))
            self.assertTrue(np.all(own<neigh))
    def test_orthogonal_cavity_mesh(self):
        import openfoam_gap_study as m
        xy,tri,walls=m.quad_cavity(4)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"case";j=m.setup(p,xy,tri,walls,1000.,{"kind":"test"})
            self.assertEqual(j["cells"],16)
            self.assertAlmostEqual(j["area_normalized"],1.)
    def test_linear_wall_flux(self):
        import numpy as np
        import openfoam_gap_study as m
        import gap_flow as gf
        xy,tri=gf.cavity_mesh(4);e=gf.boundary_edges(tri)
        hot=np.all(xy[e,0]==0,axis=1);cold=np.all(xy[e,0]==1,axis=1)
        walls={"hot":e[hot],"cold":e[cold],"insulated":e[~(hot|cold)]}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"case";j=m.setup(p,xy,tri,walls,1000.,{"kind":"test"})
            T=1-xy[tri,0].mean(axis=1)
            text="hot\n{type fixedValue; value uniform 301;}\ncold\n{type fixedValue; value uniform 300;}"
            self.assertAlmostEqual(m.wall_flux(p,j,T,text,"hot"),1.,places=10)
            self.assertAlmostEqual(m.wall_flux(p,j,T,text,"cold"),-1.,places=10)
    def test_quad_conversion_and_split_axial(self):
        import numpy as np
        import openfoam_gap_study as m
        import openfoam_gap_diagnostics as d
        xy,tri,walls=d.cavity(4)
        a,b,c=d.quadrangulate(xy,tri,walls)
        self.assertEqual(len(b),3*len(tri))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"case";j=m.setup(p,a,b,c,1000.,{"kind":"test"},split_axial=True)
            self.assertAlmostEqual(j["area_normalized"],1.)
            self.assertEqual(j["patches"]["front"]["count"],len(b))
            self.assertEqual(j["patches"]["back"]["count"],len(b))
            with np.load(p/"mesh.npz") as data:
                T=1-data["cell_centers"][:,0]
                np.testing.assert_allclose(np.dot(T,data["cell_area"]),.5,atol=1e-12)
            txt="hot\n{type fixedValue; value uniform 301;}\ncold\n{type fixedValue; value uniform 300;}"
            self.assertAlmostEqual(m.wall_flux(p,j,T,txt,"hot"),1.,places=10)
            self.assertAlmostEqual(m.wall_flux(p,j,T,txt,"cold"),-1.,places=10)
    def test_ascii_field_parser(self):
        import numpy as np
        import openfoam_gap_study as m
        a=m.parse_value("internalField nonuniform List<vector> 2\n((1 2 3) (4 -5e-2 6));","internalField",2,3)
        np.testing.assert_allclose(a,[[1,2,3],[4,-.05,6]])
        np.testing.assert_allclose(m.boundary_values("hot\n{type calculated;value uniform (1 2 3);}","hot",2),[[1,2,3]]*2)
        with self.assertRaises(AssertionError):m.parse_value("internalField nonuniform List<scalar> 1 (1);","internalField",2,1)
