import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class RefinementTests(unittest.TestCase):
    def test_only_advection_changed(self):
        import openfoam_cavity_refinement as r
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.dict(r.CASES,{"a":("tri",4,"upwind",10000),"b":("tri",4,"limited",10000)}):
            a,b=Path(d)/"a",Path(d)/"b"
            ja,jb=r.setup(a,"a"),r.setup(b,"b")
            self.assertEqual(ja["cells"],jb["cells"])
            sa=(a/"system/fvSchemes").read_text()
            sb=(b/"system/fvSchemes").read_text()
            self.assertEqual(sa,sb.replace("limitedLinearV 1","upwind").replace("limitedLinear 1","upwind"))
            for path in ("system/fvSolution","system/controlDict","constant/transportProperties","constant/polyMesh/faces"):
                self.assertEqual((a/path).read_bytes(),(b/path).read_bytes())
    def test_orthogonal_control(self):
        import openfoam_cavity_refinement as r
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.dict(r.CASES,{"q":("quad",4,"limited",10000)}):
            j=r.setup(Path(d)/"q","q")
            self.assertEqual(j["cells"],16)
            self.assertAlmostEqual(j["area_normalized"],1.)
