import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated CFD audit")
class AuditTests(unittest.TestCase):
    def test_excursion_locates_cells_and_keeps_original_tolerance(self):
        import numpy as np
        import openfoam_ipb_window_audit as a
        r=a.excursion(np.array([309.8,320.,340.1]),np.array([[0.,0.],[1.,0.],[2.,0.]]),
            {2},{0},{"Tcold_K":310.,"Thot_K":340.,"delta_T_K":30.},30.)
        self.assertEqual(r["minimum"]["cell"],0);self.assertTrue(r["minimum"]["cold_wall_owner"])
        self.assertEqual(r["maximum"]["cell"],2);self.assertTrue(r["maximum"]["hot_wall_owner"])
        self.assertEqual(r["below_screen_cells"],1);self.assertEqual(r["above_screen_cells"],0)
        self.assertAlmostEqual(r["screen_tolerance_K"],.15)
