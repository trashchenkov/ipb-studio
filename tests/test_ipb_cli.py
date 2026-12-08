import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import ipb_cli as cli

class UnifiedCliTests(unittest.TestCase):
    def read(self,name):return json.loads((ROOT/name).read_text())
    def test_validate_modes_actual_generators(self):
        for name,kind in (
            ("femm/parameter_cases/small-bonded-mixed-shell.json","femm_harmonic"),
            ("femm/fault_smoke_job.json","femm_harmonic_fault"),
            ("femm/parameter_cases/coupled-mixed-shell.json","femm_lumped_thermal"),
            ("femm/distributed_cases/four-angles-mixed.json","femm_distributed_thermal"),
            ("femm/network_cases/circular-custom.json","femm_shell_network"),
            ("femm/return_network_cases/circular-open-middle.json","femm_return_network")):
            with self.subTest(name=name):
                r=subprocess.run([sys.executable,str(ROOT/"femm/ipb_cli.py"),"validate","--job",str(ROOT/name)],
                                 capture_output=True,text=True,check=True)
                m=json.loads(r.stdout)
                self.assertEqual(m["kind"],kind)
                self.assertEqual(m["status"],"validated_input")
    def test_fault_thermal_combination_is_rejected(self):
        j=self.read("femm/fault_smoke_job.json");j["thermal"]={}
        with self.assertRaises(ValueError):cli.dispatch(j)
        with self.assertRaises(ValueError):cli.dispatch({"schema":"arbitrary-python"})
    def test_lifecycle_and_hashes_synthetic(self):
        # Mock expensive numerical work, not the envelope lifecycle.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job=root/"job.json";exe=root/"femm.exe";exe.touch()
            j=self.read("femm/parameter_cases/small-bonded-mixed-shell.json");job.write_text(json.dumps(j))
            def solve(kind,request,out,femm):
                p=out/cli.RESULT_PATH[kind];p.parent.mkdir();p.write_text('{"mock":1}')
            def check(kind,request,out):return out/cli.RESULT_PATH[kind]
            with patch.object(cli,"preflight",return_value={"kind":"femm_harmonic"}),patch.object(cli,"solve_payload",side_effect=solve),patch.object(cli,"verify_payload",side_effect=check):
                out=root/"done";m=cli.run(job,out,exe)
                self.assertEqual(m["status"],"verified");self.assertEqual((out/"request.json").read_bytes(),job.read_bytes())
                self.assertEqual(cli.verify(out)["status"],"verified")
                with self.assertRaises(FileExistsError):cli.run(job,out,exe)
                (out/m["result_path"]).write_text('{"mock":2}')
                with self.assertRaisesRegex(ValueError,"hash mismatch"):cli.verify(out)
            with patch.object(cli,"preflight",return_value={"kind":"femm_harmonic"}),patch.object(cli,"solve_payload",side_effect=RuntimeError("solver failed")):
                out=root/"failed"
                with self.assertRaises(RuntimeError):cli.run(job,out,exe)
                m=cli.gs.read(out/"manifest.json");self.assertEqual(m["status"],"failed");self.assertIsNone(m["result_path"])
                with self.assertRaises(ValueError):cli.verify(out)
