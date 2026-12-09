import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import prepare_publication as prepare
import publish_results as results
import workflow_artifacts as wa


def run_meta(ident=123, attempt=1, kind="network"):
    workflow = prepare.NETWORK_WORKFLOWS["shell-network.yml"] if kind == "network" else prepare.RESULT_WORKFLOWS["femm.yml"]
    return dict(id=ident, run_attempt=attempt, run_number=7, head_sha="a" * 40, name=workflow,
                status="completed", conclusion="success", event="workflow_dispatch", head_branch="main",
                head_repository=dict(id=9, full_name="owner/repo"), created_at="2026-12-09T00:00:00Z",
                run_started_at="2026-12-09T01:00:00Z", updated_at="2026-12-09T01:20:00Z")


class LegacyPublicationTests(unittest.TestCase):
    def artifact(self, run, name, ident, files, *, expired=False, created="2026-12-09T01:10:00Z"):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for filename, body in files.items():
                archive.writestr(filename, body)
        payload = data.getvalue()
        return dict(id=ident, name=name, expired=expired, created_at=created,
                    digest="sha256:" + hashlib.sha256(payload).hexdigest(),
                    workflow_run=dict(id=run["id"], head_sha=run["head_sha"], head_branch="main", head_repository_id=9)), payload

    def test_legacy_network_aliases_download_exact_attempt_ids_and_record_selection(self):
        run = run_meta()
        inputs, input_zip = self.artifact(run, "network-inputs", 100, {"user.json": "{}"})
        result, result_zip = self.artifact(run, "network-user", 101, {"result.json": '{"attempt":1}'})
        newer, _ = self.artifact(run, "network-user", 102, {"result.json": '{"attempt":2}'}, created="2026-12-09T02:10:00Z")
        payloads = {100: input_zip, 101: result_zip}
        downloaded = []

        def download(args, *, stdout, check):
            self.assertTrue(check)
            ident = int(args[2].split("/")[-2])
            downloaded.append(ident)
            stdout.write(payloads[ident])

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(wa, "fetch_run", return_value=run) as fetch, \
                    patch.object(wa, "list_artifacts", return_value=[newer, inputs, result]), \
                    patch.object(wa.subprocess, "run", side_effect=download):
                selected = prepare.prepare("network", "owner/repo", root / "run.json", root / "source", event={"workflow_run": run})
            self.assertEqual(selected["run_attempt"], 1)
            self.assertEqual(fetch.call_args_list[0].args, ("owner/repo", 123, 1))
            self.assertEqual(downloaded, [100, 101])
            self.assertEqual(json.loads((root / "source/network-user/result.json").read_text()), {"attempt": 1})
            proof = json.loads((root / "artifact-selection.json").read_text())
            self.assertEqual(proof["run_attempt"], 1)
            self.assertEqual([a["id"] for a in proof["artifacts"]], [100, 101])
            self.assertEqual(proof["artifacts"][1]["digest"], result["digest"])

    def test_manual_legacy_network_rejects_input_from_before_exact_attempt_window(self):
        listed = run_meta(attempt=2)
        exact = {**listed, "run_started_at": "2026-12-09T02:00:00Z", "updated_at": "2026-12-09T02:20:00Z"}
        inputs, _ = self.artifact(listed, "network-inputs", 100, {"user.json": "{}"})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(wa, "fetch_run", side_effect=lambda repo, ident, attempt=None: exact if attempt else listed) as fetch, \
                    patch.object(wa, "list_artifacts", return_value=[inputs]), patch.object(wa, "download_artifact") as download:
                with self.assertRaises(wa.ArtifactUnavailable):
                    prepare.prepare("network", "owner/repo", root / "run.json", root / "source", run_id=123)
            self.assertEqual(fetch.call_args_list[1].args, ("owner/repo", 123, 2))
            download.assert_not_called()
            self.assertFalse((root / "run.json").exists())

    def test_stale_event_during_new_attempt_does_not_list_or_download(self):
        run = run_meta()
        for status in ("queued", "in_progress", "completed"):
            current = {**run_meta(attempt=2), "status": status, "conclusion": "failure" if status == "completed" else None}
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with patch.object(wa, "fetch_run", side_effect=[run, current]), patch.object(wa, "list_artifacts") as listing:
                    with self.assertRaises(wa.SupersededAttempt):
                        prepare.prepare("network", "owner/repo", root / "run.json", root / "source", event={"workflow_run": run})
                    listing.assert_not_called()
                self.assertFalse((root / "source").exists())

    def test_auto_source_skips_expired_results_even_when_input_manifest_survives(self):
        older = run_meta(123)
        newer = {**run_meta(124), "created_at": "2026-12-09T00:01:00Z"}
        inputs1, zip1 = self.artifact(older, "network-inputs-1", 100, {"user.json": "{}"})
        result1, raw1 = self.artifact(older, "network-user-1", 101, {"result.json": "{}"})
        inputs2, zip2 = self.artifact(newer, "network-inputs-1", 102, {"user.json": "{}"})
        result2, _ = self.artifact(newer, "network-user-1", 103, {}, expired=True)
        payloads = {100: zip1, 101: raw1, 102: zip2}
        downloaded = []

        def download(args, *, stdout, check):
            ident = int(args[2].split("/")[-2]); downloaded.append(ident); stdout.write(payloads[ident])

        def api(repo, path):
            self.assertIn("/runs?branch=main&status=success", path)
            return {"workflow_runs": [newer, older] if "shell-network.yml" in path else []}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(wa, "api_json", side_effect=api), \
                    patch.object(wa, "fetch_run", side_effect=lambda repo, ident, attempt=None: newer if ident == 124 else older), \
                    patch.object(wa, "list_artifacts", side_effect=lambda repo, ident, attempt=None: [inputs2, result2] if ident == 124 else [inputs1, result1]), \
                    patch.object(wa.subprocess, "run", side_effect=download):
                selected = prepare.prepare("network", "owner/repo", root / "run.json", root / "source")
            self.assertEqual(selected["id"], 123)
            self.assertEqual(downloaded, [102, 100, 101])
            self.assertTrue((root / "source/network-user/result.json").exists())

    def test_new_attempt_started_while_downloading_never_becomes_ready(self):
        run = run_meta(kind="results")
        current = {**run_meta(attempt=2, kind="results"), "status": "in_progress", "conclusion": None}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(wa, "fetch_run", side_effect=[run, run, run, current]), \
                    patch.object(wa, "list_artifacts", return_value=[]), patch.object(prepare, "download_source", return_value=[]), \
                    patch.object(wa, "output") as output:
                with self.assertRaises(wa.SupersededAttempt):
                    prepare.prepare("results", "owner/repo", root / "run.json", root / "source", run_id=run["id"])
                output.assert_not_called()
            self.assertFalse((root / "source").exists())
            self.assertFalse((root / "run.json").exists())

    def test_result_source_mapping_and_legacy_manual_event_policy(self):
        for name in prepare.RESULT_WORKFLOWS.values():
            run = {**run_meta(kind="results"), "name": name}
            prepare.check_result_run(run, "owner/repo")
            expected = "ipb-femm-outdoor-123" if "outdoor" in name else "ipb-femm-result-7"
            self.assertEqual(prepare.result_artifact_name(run), expected)
            run["event"] = "push"
            if name in prepare.PILOTS:
                prepare.check_result_run(run, "owner/repo")
            else:
                with self.assertRaises(AssertionError):
                    prepare.check_result_run(run, "owner/repo")


class LegacyResultIndexTests(unittest.TestCase):
    def record(self):
        return dict(job=dict(electrical=dict(mode="bonded_shells"), solver=dict(mesh_mm=10)), result={"loss": 1})

    def test_delayed_run_and_attempt_cannot_roll_back_latest_or_archived_result(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "results"
            results.store_result(run_meta(200, 2, "results"), self.record(), out)
            latest = (out / "latest.json").read_bytes()
            current = (out / "run-200.json").read_bytes()
            results.store_result(run_meta(100, 1, "results"), self.record(), out)
            self.assertEqual((out / "latest.json").read_bytes(), latest)
            self.assertFalse(results.store_result(run_meta(200, 1, "results"), self.record(), out))
            self.assertEqual((out / "latest.json").read_bytes(), latest)
            self.assertEqual((out / "run-200.json").read_bytes(), current)
            entries = json.loads((out / "index.json").read_text())["runs"]
            self.assertEqual([(e["run_id"], e["run_attempt"]) for e in entries], [(200, 2), (100, 1)])

    def test_same_attempt_is_idempotent_and_cannot_replace_different_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "results"; run = run_meta(kind="results")
            results.store_result(run, self.record(), out)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            results.store_result(run, self.record(), out)
            self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)
            changed = copy.deepcopy(self.record()); changed["result"]["loss"] = 2
            with self.assertRaisesRegex(AssertionError, "different result evidence"):
                results.store_result(run, changed, out)
            self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)

    def test_only_complete_artifact_root_is_publishable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); nested = root / "incoming/result/iterations/001"; nested.mkdir(parents=True)
            (nested / "job.json").write_text("{}"); (nested / "ipb_result.json").write_text("{}")
            with patch.object(results.subprocess, "run") as verify, self.assertRaisesRegex(AssertionError, "artifact root"):
                results.publish(run_meta(kind="results"), root / "incoming", root / "results", "owner/repo")
            verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
