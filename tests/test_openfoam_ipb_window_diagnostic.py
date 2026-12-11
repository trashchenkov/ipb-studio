import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated IPB window diagnostics")
class WindowTests(unittest.TestCase):
    def data(self):
        import numpy as np
        return [dict(time_freefall=float(t),time_s=float(t),hot_W_per_m=20.,cold_W_per_m=20.,
            net_wall_heat_into_gas_W_per_m=0.,total_J_per_m=1000.,
            mass_weighted_mean_temperature_K=320.,mass_weighted_velocity_rms_m_s=.1,
            temperature_min_K=310.,temperature_max_K=330.,mass_relative_error=0.,max_Mach=.001)
            for t in np.arange(3.,30.01,.5)]

    def test_bounded_pass_is_never_stationary_acceptance(self):
        import openfoam_ipb_window_diagnostic as w
        j={"conditions":{"delta_T_K":30.,"Thot_K":340.,"Tcold_K":310.}}
        r=w.screen(self.data(),j,[{"passed":True}])
        self.assertTrue(r["finite_window_screen_passed"])
        self.assertFalse(r["stationary_confirmed"]);self.assertFalse(r["coefficient_accepted"])
        self.assertEqual(len(r["windows"]),3)

    def test_flux_drift_cannot_hide_behind_mean_balance(self):
        import openfoam_ipb_window_diagnostic as w
        rows=self.data()
        for r in rows:
            if r["time_freefall"]>25:r["hot_W_per_m"]=r["cold_W_per_m"]=23.
        j={"conditions":{"delta_T_K":30.,"Thot_K":340.,"Tcold_K":310.}}
        result=w.screen(rows,j,[{"passed":True}])
        self.assertTrue(result["checks"]["mean_wall_balance"])
        self.assertFalse(result["checks"]["heat_mean_drift"])
        self.assertFalse(result["finite_window_screen_passed"])

    def test_missing_window_sample_rejected(self):
        import openfoam_ipb_window_diagnostic as w
        rows=[r for r in self.data() if r["time_freefall"]!=27.5]
        with self.assertRaisesRegex(ValueError,"Incomplete"):w.window(rows,25.,30.,30.)
