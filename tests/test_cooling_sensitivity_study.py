from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import cooling_sensitivity_study as s
import coupled_thermal_field_study as ct

class CoolingSensitivityTests(unittest.TestCase):
    def test_one_at_a_time(self):
        for name,changes in s.VARIANTS.items():
            v=s.settings_for(name)
            self.assertEqual({k for k in v if v[k]!=s.BASE_SETTINGS[k]},set(changes))
            self.assertTrue(v["h_out_W_m2K"]>0 and v["gap_convection_multiplier"]>0)
            self.assertTrue(all(0<v[k]<=1 for k in ("eps_conductor","eps_shell_inner","eps_shell_outer")))
    def test_gap_convection_separate_from_radiation(self):
        g=ct.job_for("four_angles","bonded")["geometry"];t={"conductor_C":70,"shell_C":40}
        a=s.gap_k(g,t,s.settings_for("reference"))
        self.assertAlmostEqual(a,ct.conv_k(g,t))
        self.assertAlmostEqual(s.gap_k(g,t,s.settings_for("gap_half")),a/2)
        self.assertAlmostEqual(s.gap_k(g,t,s.settings_for("gap_double")),2*a)
        self.assertEqual(s.gap_k(g,t,s.settings_for("conductor_eps01")),a)
