import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import cloud_launch as c


class LocalLaunchTests(unittest.TestCase):
    def fixture(self):
        return (ROOT/"femm/parameter_cases/small-bonded-mixed-shell.json").read_bytes()

    def test_dry_run_actual_preflight_all_eight_modes(self):
        cases=(
            ("femm/parameter_cases/small-bonded-mixed-shell.json","femm_harmonic"),
            ("femm/fault_smoke_job.json","femm_harmonic_fault"),
            ("femm/parameter_cases/coupled-mixed-shell.json","femm_lumped_thermal"),
            ("femm/distributed_cases/four-angles-mixed.json","femm_distributed_thermal"),
            ("femm/network_cases/circular-custom.json","femm_shell_network"),
            ("femm/return_network_cases/circular-open-middle.json","femm_return_network"),
            (c.unified.COUPLED_EXAMPLE,"femm_shell_network_thermal"),
            (c.unified.RETURN_THERMAL_EXAMPLE,"femm_return_network_thermal"),
        )
        with patch.object(c,"dispatch",side_effect=AssertionError("Dry run must never dispatch")):
            for name,kind in cases:
                with self.subTest(kind=kind):
                    raw=(ROOT/name).read_bytes()
                    pre,payload=c.prepare(raw)
                    self.assertEqual(pre["kind"],kind)
                    self.assertEqual(pre["status"],"validated_input_not_submitted")
                    self.assertEqual(payload["inputs"]["job_json"].encode("utf-8"),raw)
                    self.assertIs(payload["inputs"]["publish_result"],False)
                    self.assertEqual(c.launch(raw)["request_sha256"],pre["request_sha256"])

    def test_consent_and_receipt_required_before_network(self):
        raw=self.fixture()
        with patch.object(c,"dispatch") as send:
            with self.assertRaisesRegex(ValueError,"public"):c.launch(raw,submit=True)
            with self.assertRaisesRegex(ValueError,"receipt"):c.launch(raw,submit=True,public_confirmed=True)
            send.assert_not_called()

    def response(self,n=123):
        return dict(workflow_run_id=n,html_url=c.URL+str(n),
                    run_url=f"https://api.github.com/repos/{c.REPO}/actions/runs/{n}")

    def test_dispatch_envelope_and_exact_identity_with_stubbed_transport(self):
        raw=self.fixture()
        with tempfile.TemporaryDirectory() as d:
            receipt=Path(d)/"receipt.json"
            pre,payload=c.prepare(raw,True)
            response=self.response()
            stub=subprocess.CompletedProcess([],0,stdout=json.dumps(response).encode(),stderr=b"")
            with patch.object(c.subprocess,"run",return_value=stub) as run:
                result=c.dispatch(pre,payload)
                self.assertEqual(result["run_id"],123)
                args=run.call_args.args[0]
                self.assertEqual(args[-1],c.ENDPOINT)
                self.assertIn("--hostname",args)
                self.assertNotIn(raw.decode(),args)
                self.assertEqual(json.loads(run.call_args.kwargs["input"]),payload)
                self.assertNotIn("shell",run.call_args.kwargs)
                run.assert_called_once()
            with patch.object(c,"dispatch",return_value=result) as send:
                r=c.launch(raw,submit=True,public_confirmed=True,publish=True,receipt_path=receipt)
                self.assertEqual(json.loads(receipt.read_text()),r)
                with self.assertRaises(FileExistsError):
                    c.launch(raw,submit=True,public_confirmed=True,receipt_path=receipt)
                send.assert_called_once()

    def test_unknown_dispatch_not_retried_and_receipt_reserved(self):
        raw=self.fixture()
        with tempfile.TemporaryDirectory() as d:
            receipt=Path(d)/"receipt.json"
            with patch.object(c,"dispatch",side_effect=RuntimeError("unknown")) as send:
                with self.assertRaises(RuntimeError):c.launch(raw,submit=True,public_confirmed=True,receipt_path=receipt)
                self.assertEqual(json.loads(receipt.read_text())["status"],"dispatch_pending_or_unknown")
                with self.assertRaises(FileExistsError):c.launch(raw,submit=True,public_confirmed=True,receipt_path=receipt)
                send.assert_called_once()

    def test_reject_untrusted_or_missing_run_identity(self):
        pre,_=c.prepare(self.fixture())
        for r in ({},{**self.response(),"html_url":"https://example.com"},{**self.response(),"workflow_run_id":True},
                  {**self.response(),"run_url":"https://api.github.com/repos/other/repo/actions/runs/123"}):
            with self.assertRaises(ValueError):c.receipt_from_response(pre,r)
