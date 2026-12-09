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
import openfoam_kg_fine_time_source as transfer


class FineTimeSourceTests(unittest.TestCase):
    def source(self):
        run = dict(id=transfer.SOURCE_RUN, run_attempt=1, head_sha=transfer.SOURCE_SHA,
                   name=transfer.SOURCE_WORKFLOW, path=transfer.SOURCE_PATH,
                   event="push", status="completed", conclusion="success", head_branch="main",
                   head_repository=dict(id=12, full_name=transfer.REPOSITORY),
                   created_at="2026-12-08T21:39:21Z", run_started_at="2026-12-08T21:39:21Z",
                   updated_at="2026-12-09T08:06:06Z")
        artifact = dict(id=transfer.SOURCE_ARTIFACT, name=transfer.SOURCE_NAME,
                        digest=transfer.SOURCE_DIGEST, expired=False, size_in_bytes=34561002,
                        created_at="2026-12-09T08:05:38Z",
                        workflow_run=dict(id=run["id"], head_sha=run["head_sha"],
                                          head_branch="main", head_repository_id=12))
        return run, artifact

    def current(self, attempt=2):
        run, artifact = self.source()
        run.update(id=12345, run_attempt=attempt, head_sha="a" * 40, name=transfer.WORKFLOW,
                   path=transfer.WORKFLOW_PATH, status="in_progress", conclusion=None,
                   created_at="2026-12-09T10:00:00Z", run_started_at="2026-12-09T12:00:00Z")
        artifact.update(id=678, name=f"kg-fine-time-checkpoint-normal-210-{attempt}",
                        digest="sha256:" + "b" * 64, created_at="2026-12-09T13:00:00Z",
                        workflow_run=dict(id=12345, head_sha="a" * 40,
                                          head_branch="main", head_repository_id=12))
        env = dict(GITHUB_REPOSITORY=transfer.REPOSITORY, GITHUB_REPOSITORY_ID="12",
                   GITHUB_RUN_ID="12345", GITHUB_RUN_ATTEMPT=str(attempt),
                   GITHUB_SHA="a" * 40, GITHUB_REF="refs/heads/main")
        return run, artifact, env

    def test_scientific_source_is_exact_without_latest_substitution(self):
        run, artifact = self.source()
        transfer.source_identity(run, artifact)
        for key, value in (("id", run["id"] + 1), ("run_attempt", 2),
                           ("head_sha", "f" * 40), ("path", transfer.WORKFLOW_PATH),
                           ("status", "in_progress"), ("conclusion", "failure")):
            with self.subTest(key=key):
                changed = copy.deepcopy(run)
                changed[key] = value
                with self.assertRaises(AssertionError):
                    transfer.source_identity(changed, artifact)

    def test_pinned_source_rejects_wrong_id_digest_or_attempt_window(self):
        run, artifact = self.source()
        for key, value in (("id", 999), ("digest", "sha256:" + "f" * 64),
                           ("expired", True), ("created_at", run["run_started_at"]),
                           ("name", "kg-dimensional-checkpoint-fine-180-a2")):
            with self.subTest(key=key):
                changed = copy.deepcopy(artifact)
                changed[key] = value
                with self.assertRaises(AssertionError):
                    transfer.source_identity(run, changed)

    def test_running_own_execution_is_checked_separately_from_published_source(self):
        run, artifact, env = self.current()
        transfer.execution_identity(run, env)
        transfer.checkpoint_identity(run, artifact, 678, "b" * 64, "normal", 210)
        with self.assertRaises(AssertionError):
            transfer.artifacts.check_run(run, transfer.REPOSITORY)

    def test_execution_refuses_foreign_failed_superseded_or_changed_source(self):
        run, _, env = self.current()
        for key, value in (("id", 9), ("run_attempt", 3), ("head_sha", "f" * 40),
                           ("head_branch", "feature"), ("name", "unrelated"),
                           ("path", transfer.SOURCE_PATH), ("event", "pull_request"),
                           ("head_repository", dict(id=99, full_name=transfer.REPOSITORY))):
            with self.subTest(key=key):
                changed = copy.deepcopy(run)
                changed[key] = value
                with self.assertRaises(AssertionError):
                    transfer.execution_identity(changed, env)
        for key, value in (("GITHUB_REPOSITORY", "someone/fork"),
                           ("GITHUB_REF", "refs/pull/1/merge")):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                transfer.execution_identity(run, dict(env, **{key: value}))
        with self.assertRaises(AssertionError):
            transfer.execution_identity(dict(run, status="completed", conclusion="failure"), env)

    def test_transfer_refuses_wrong_branch_endpoint_attempt_or_digest(self):
        run, artifact, _ = self.current()
        for key, value in (("id", 999), ("digest", "sha256:" + "c" * 64),
                           ("name", "kg-fine-time-checkpoint-refined-210-2"),
                           ("name", "kg-fine-time-checkpoint-normal-180-2"),
                           ("name", "kg-fine-time-checkpoint-normal-210-1"),
                           ("expired", True), ("created_at", "2026-12-09T11:00:00Z")):
            with self.subTest(key=key, value=value):
                changed = copy.deepcopy(artifact)
                changed[key] = value
                with self.assertRaises(AssertionError):
                    transfer.checkpoint_identity(run, changed, 678, "b" * 64, "normal", 210)
        for key, value in (("id", 999), ("head_sha", "f" * 40),
                           ("head_branch", "feature"), ("head_repository_id", 99)):
            with self.subTest(key=key):
                changed = copy.deepcopy(artifact)
                changed["workflow_run"][key] = value
                with self.assertRaises(AssertionError):
                    transfer.checkpoint_identity(run, changed, 678, "b" * 64, "normal", 210)

    def zipped(self, filename="checkpoint.json", content="{}"):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr(filename, content)
        return stream.getvalue()

    def fake_download(self, content):
        def run(command, *, stdout, check):
            self.assertTrue(check)
            self.assertEqual(command, ["gh", "api", f"repos/{transfer.REPOSITORY}/actions/artifacts/678/zip"])
            stdout.write(content)
        return run

    def test_download_uses_immutable_id_and_checks_actual_zip_bytes(self):
        _, artifact, _ = self.current()
        content = self.zipped(content='{"immutable": true}')
        artifact["digest"] = "sha256:" + hashlib.sha256(content).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                transfer.subprocess, "run", side_effect=self.fake_download(content)):
            root = Path(tmp) / "case"
            transfer.download_zip(artifact, root)
            self.assertEqual(json.loads((root / "checkpoint.json").read_text()), {"immutable": True})
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                transfer.subprocess, "run", side_effect=self.fake_download(content + b"changed")):
            root = Path(tmp) / "case"
            with self.assertRaisesRegex(AssertionError, "digest mismatch"):
                transfer.download_zip(artifact, root)
            self.assertFalse(root.exists())

    def test_unsafe_zip_is_refused_even_with_matching_digest(self):
        _, artifact, _ = self.current()
        content = self.zipped("../escape.json")
        artifact["digest"] = "sha256:" + hashlib.sha256(content).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                transfer.subprocess, "run", side_effect=self.fake_download(content)):
            root = Path(tmp) / "case"
            with self.assertRaisesRegex(AssertionError, "Unsafe artifact path"):
                transfer.download_zip(artifact, root)
            self.assertFalse((Path(tmp) / "escape.json").exists())

    def test_transfer_records_proof_only_after_current_attempt_guard(self):
        run, artifact, env = self.current()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(transfer.artifacts, "fetch_run", side_effect=[run, run, run]), \
                patch.object(transfer.artifacts, "api_json", return_value=artifact), \
                patch.object(transfer, "download_zip") as download:
            root, proof = Path(tmp) / "case", Path(tmp) / "receipt.json"
            transfer.fetch_checkpoint(678, artifact["digest"], "normal", 210, root, proof, env)
            download.assert_called_once_with(artifact, root)
            saved = json.loads(proof.read_text())
            self.assertEqual(saved["producing_run_attempt"], 2)
            self.assertTrue(saved["source_url"].endswith("/12345/attempts/2"))
            self.assertEqual(saved["artifact"]["id"], 678)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(transfer.artifacts, "fetch_run", side_effect=[run, run, dict(run, run_attempt=3)]), \
                patch.object(transfer.artifacts, "api_json", return_value=artifact), \
                patch.object(transfer, "download_zip"):
            proof = Path(tmp) / "receipt.json"
            with self.assertRaises(AssertionError):
                transfer.fetch_checkpoint(678, artifact["digest"], "normal", 210,
                                          Path(tmp) / "case", proof, env)
            self.assertFalse(proof.exists())

    def test_stale_attempt_is_refused_before_download(self):
        run, artifact, env = self.current()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(transfer.artifacts, "fetch_run", side_effect=[run, dict(run, run_attempt=3)]), \
                patch.object(transfer, "download_zip") as download:
            with self.assertRaises(AssertionError):
                transfer.fetch_checkpoint(678, artifact["digest"], "normal", 210,
                                          Path(tmp) / "case", Path(tmp) / "receipt.json", env)
            download.assert_not_called()

    def test_existing_source_outputs_are_never_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, metadata, proof = [Path(tmp) / name for name in ("case", "run.json", "receipt.json")]
            metadata.write_text("retained evidence")
            with patch.object(transfer.artifacts, "fetch_run") as fetch:
                with self.assertRaisesRegex(AssertionError, "replace existing"):
                    transfer.fetch_source(root, metadata, proof)
                fetch.assert_not_called()
            self.assertEqual(metadata.read_text(), "retained evidence")


if __name__ == "__main__":
    unittest.main()
