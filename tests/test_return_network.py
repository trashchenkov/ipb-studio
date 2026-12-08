import copy
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import return_network as rn
import shell_connection_study as sc
import metallic_return_study as mr
import segmented_return_study as sr

CASE=json.loads((ROOT/"femm/return_network_cases/circular-open-middle.json").read_text())

class ReturnNetworkTests(unittest.TestCase):
    def test_preflight_actual_generators(self):
        for p in (ROOT/"femm/return_network_cases").glob("*.json"):
            j=json.loads(p.read_text());old=copy.deepcopy(j)
            self.assertEqual(rn.preflight(j)["femm_solves"],6+len(j["lengths_m"]))
            self.assertEqual(j,old)
    def test_invalid_returns(self):
        for r in ({"center_mm":[0,600]},{"radius_mm":0},{"center_mm":[1e5,0]},{"rho20_ohm_m":-1e-8}):
            j=copy.deepcopy(CASE);j["return_path"].update(r)
            with self.subTest(r=r),self.assertRaises(ValueError):rn.validate(j)
        for g in ([0],[-1,None,0],[True,None,0]):
            with self.subTest(g=g),self.assertRaises(ValueError):rn.validate({**CASE,"return_links_microohm":g})
    def test_open_link_is_exact_constraint_and_ideal_oracles(self):
        d=[.1+.2j,-.05+.12j,.08-.3j]
        Z=[[.001+.001j,.0002+.0001j,.0001j],[.0002+.0001j,.0012+.0013j,.0001],[.0001j,.0001,.0011+.001j]]
        model={"source_loop_voltage_V_per_m":sc.cv(d),"loop_impedance_ohm_per_m":[sc.cv(x) for x in Z]}
        def volts(I):return [x+y for x,y in zip(d,sc.mm(Z,I[:3]))]+[0j]
        base,ret,L,R,G=rn.validate(CASE)
        records={}
        for name in rn.BASIS:
            j=rn.basis_job(base,ret,name)
            if name in ("ideal","floating"):
                I=sr.solve(model,[sum(L)],[[0]*3,[0]*3],[0,0] if name=="ideal" else [0,None])[0]
            else:I=mr.qfull(sc.uv(j["electrical"]["shell_phasors_rms_A"]))
            records[name]={"currents_rms_A":sc.cv(I),"loop_conductor_voltage_rms_V_per_m":sc.cv(volts(I))}
        m=rn.identify(records,L)
        self.assertLess(m["ideal_current_relative_error"],1e-12)
        self.assertLess(m["floating_current_relative_error"],1e-12)
        I=sr.solve(m,L,R,G)
        self.assertAlmostEqual(abs(I[0][3]-I[1][3]),0,places=10)
        C=sr.closure(m,L,R,G,I,[volts(i) for i in I],10000)
        self.assertLess(C["max_open_return_link_current_A"],1e-10)
        self.assertLess(abs(C["power_balance_residual_W"]),1e-8)
        J=sr.solve(m,L,R,[None,0,None])
        self.assertTrue(all(abs(i[3])<1e-10 for i in J))

    def test_manual_workflow_preparation(self):
        import tempfile
        import prepare_return_network as prep
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"jobs"
            self.assertEqual(prep.prepare(json.dumps(CASE),out),["user"])
            self.assertEqual(json.loads((out/"user.json").read_text()),CASE)
            with self.assertRaises(ValueError):prep.prepare(json.dumps({**CASE,"schema":"ipb-shell-network-job-v1"}),Path(d)/"bad")
            self.assertFalse((Path(d)/"bad").exists())
