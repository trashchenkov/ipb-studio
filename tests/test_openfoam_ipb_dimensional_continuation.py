import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated dimensional CFD workflow")
class ContinuationTests(unittest.TestCase):
    def test_energy_balance_sign_and_quadrature(self):
        import openfoam_ipb_dimensional_continuation as c
        rows=[dict(time_s=float(t),hot_W_per_m=15.,cold_W_per_m=10.,
                   net_wall_heat_into_gas_W_per_m=5.,total_J_per_m=1000.+5*t) for t in range(5)]
        d=c.energy_balance(rows)
        self.assertEqual(d["net_wall_heat_J_per_m"],20.)
        self.assertEqual(d["residual_J_per_m"],0.)
        self.assertEqual(d["absolute_wall_heat_throughput_J_per_m"],100.)
        rows[-1]["total_J_per_m"]+=2.
        self.assertAlmostEqual(c.energy_balance(rows)["relative_to_throughput"],.02)

    def test_gas_energy_includes_motion_and_gravity(self):
        import numpy as np
        import openfoam_ipb_dimensional_continuation as c
        T=np.array([300.,310.]);rho=np.array([1.,2.])
        P=rho*c.prop.R*T
        U=np.array([[1.,0.,0.],[0.,2.,0.]])
        energy=c.gas_energy(np.array([2.,3.]),np.array([[0.,1.,0.],[0.,-1.,0.]]),
                            dict(T_K=T,U_m_s=U,p_Pa=P),10.)
        self.assertAlmostEqual(energy["internal_J_per_m"],(600.+1860.)*(c.prop.CP-c.prop.R))
        self.assertAlmostEqual(energy["kinetic_J_per_m"],13.)
        self.assertAlmostEqual(energy["gravitational_J_per_m"],-40.)

    def test_replay_comparator_rejects_changed_flags_and_values(self):
        import openfoam_ipb_dimensional_continuation as c
        with self.assertRaises(AssertionError):c.close({"accepted":True},{"accepted":False})
        with self.assertRaises(AssertionError):c.close([1.,2.],[1.,2.1])


if __name__=="__main__":
    unittest.main()
