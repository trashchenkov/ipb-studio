import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class PressureRestartTests(unittest.TestCase):
    def test_initial_state_and_exact_saved_reference(self):
        import openfoam_kg_restart_validation as r
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=root/"system";s.mkdir();f=s/"fvSolution"
            f.write_text("PIMPLE\n{\npRefCell 1;\npRefValue 101325;\n}\n")
            j={"cells":3}
            self.assertIsNone(r.preserve_pressure(root,j))
            t=root/"1.5";t.mkdir()
            (t/"p").write_text("internalField nonuniform List<scalar>\n3\n(96850.5 96851.125 96852.0)\n;\n")
            x=r.preserve_pressure(root,j)
            self.assertEqual(x["cell"],1);self.assertEqual(x["time_s"],1.5)
            self.assertEqual(x["saved_cell_pressure_Pa"],96851.125)
            self.assertIn("pRefValue 96851.125;",f.read_text())
            self.assertEqual(r.preserve_pressure(root,j)["previous_reference_Pa"],96851.125)
    def test_ambiguous_reference_is_not_silently_changed(self):
        import openfoam_kg_restart_validation as r
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"system").mkdir();(root/"2").mkdir()
            (root/"system/fvSolution").write_text("pRefCell 0; pRefValue 101325; pRefValue 100000;")
            with self.assertRaises(AssertionError):r.preserve_pressure(root,{"cells":1})
