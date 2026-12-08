import copy
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import shell_network as n
import shell_connection_study as sc
import shell_intermediate_study as si

CASE=json.loads((ROOT/"femm/network_cases/circular-custom.json").read_text())

class ShellNetworkTests(unittest.TestCase):
    def test_preflight_actual_arbitrary_geometry_and_materials(self):
        for p in (ROOT/"femm/network_cases").glob("*.json"):
            request=json.loads(p.read_text());old=copy.deepcopy(request)
            pre=n.preflight(request);self.assertEqual(request,old)
            self.assertEqual(pre["femm_solves"],4+len(request["lengths_m"]))
            base,_,_=n.validate(request)
            for name in n.BASIS:
                j=n.basis_job(base,name)
                self.assertEqual(j["geometry"],base["geometry"])
                self.assertEqual(j["materials"],base["materials"])
                self.assertEqual(j["electrical"]["phase_current_rms_A"],base["electrical"]["phase_current_rms_A"])
    def test_invalid_inputs(self):
        for extra in ({"lengths_m":[-1,70]},{"links_microohm":[[0,0,0]]},
                      {"links_microohm":[[0,0,0],[0,-1,0],[0,0,0]]},{"lengths_m":[10000,1]},
                      {"lengths_m":[1]*7,"links_microohm":[[0,0,0]]*8}):
            with self.subTest(extra=extra),self.assertRaises(ValueError):n.validate({**CASE,**extra})
        bad=copy.deepcopy(CASE);bad["electromagnetic_job"]["thermal"]={}
        with self.assertRaises(ValueError):n.validate(bad)
    def test_identification_and_network_closure_synthetic(self):
        # Known passive symmetric complex 2x2 impedance, affine voltage.
        # This is an algebra test, not a FEMM result.
        d=[.1+.2j,-.05+.12j]
        Z=[[.001+.001j,.0002+.0001j],[.0002+.0001j,.0012+.0013j]]
        L=[30,70];R=[[10,500,10],[0,0,0],[10,10,10]]
        model={"model":{"source_loop_voltage_V_per_m":sc.cv(d),"loop_impedance_ohm_per_m":[sc.cv(x) for x in Z]}}
        def volt(I):
            q=[x+y for x,y in zip(d,sc.mm(Z,I[:2]))];return [q[0],q[1],0j]
        a=sc.BASIS_A;records={}
        for name,I in (("isolated",[0j]*3),("basis_a",[a+0j,0j,-a+0j]),("basis_b",[0j,a+0j,-a+0j])):
            records[name]={"shell_voltage_rms_V_per_m":sc.cv(volt(I))}
        oracle=si.solve(model,[100],[[0,0,0],[0,0,0]])[0]
        records["bonded"]={"job":CASE["electromagnetic_job"],"shell_current_rms_A":sc.cv(oracle)}
        actual=n.identify(records,L)
        self.assertLess(actual["model"]["ideal_bonded_current_relative_error"],1e-12)
        I=si.solve(actual,L,R)
        checks=si.closure(actual,L,R,I,[volt(x) for x in I],10000.)
        self.assertLess(max(checks["section_loop_residual_relative"]),1e-10)
        self.assertLess(abs(checks["shell_power_balance_residual_W"]),1e-8)
        self.assertGreater(checks["link_losses_W"],0)
