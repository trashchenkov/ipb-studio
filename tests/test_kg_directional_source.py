"""Exercise directional restart transfers with synthetic GitHub API responses and real ZIPs."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "femm"))
import openfoam_kg_directional_source as transfer


class DirectionalSourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "cases" / "radial"
        self.proof = Path(temporary.name) / "reports" / "input.json"
        self.env = dict(GITHUB_REPOSITORY=transfer.REPOSITORY, GITHUB_REPOSITORY_ID="42",
                        GITHUB_REF="refs/heads/main", GITHUB_SHA="a" * 40,
                        GITHUB_RUN_ID="905", GITHUB_RUN_ATTEMPT="3")
        self.own = dict(id=905, run_attempt=3, head_sha="a" * 40, event="workflow_dispatch",
                        head_repository=dict(full_name=transfer.REPOSITORY, id=42), head_branch="main",
                        name=transfer.WORKFLOW, path=transfer.WORKFLOW_PATH, workflow_id=8,
                        created_at="2026-12-10T00:01:00Z", run_started_at="2026-12-10T02:00:00Z",
                        status="in_progress", conclusion=None)
        self.previous = dict(self.own, id=712, run_attempt=2, event="push", status="completed",
                             conclusion="success", updated_at="2026-12-09T19:00:00Z",
                             created_at="2026-12-09T00:01:00Z", run_started_at="2026-12-09T02:00:00Z")
        self.request = dict(artifact_id=111, level="radial", end=60, root=self.root, proof=self.proof,
                            environment=self.env)
        self.fixture(self.own)
        self.calls = []
        self.downloaded = False
        self.stale = None
        for mocked in (patch.object(transfer.artifacts, "api_json", side_effect=self.api),
                       patch("subprocess.run", side_effect=self.download)):
            mocked.start()
            self.addCleanup(mocked.stop)

    def fixture(self, producer, *, entry="checkpoint.json", level="radial", end=60):
        buffer = io.BytesIO()
        result = dict(level=level, end_freefall=end, complete=True, implementation_sha256={"solver": "1"})
        with ZipFile(buffer, "w") as zipped:
            zipped.writestr(entry, json.dumps({"result": result}))
        self.content = buffer.getvalue()
        checksum = hashlib.sha256(self.content).hexdigest()
        self.request["expected_digest"] = checksum
        self.artifact = dict(id=111, digest="sha256:" + checksum, size_in_bytes=len(self.content),
                             name=f"kg-directional-checkpoint-radial-60-a{producer['run_attempt']}",
                             created_at=producer["run_started_at"][:11] + "02:30:00Z", expired=False,
                             workflow_run=dict(id=producer["id"], head_sha=producer["head_sha"],
                                               head_branch="main", head_repository_id=42, repository_id=42))
        if producer is self.previous:
            self.request.update(source_run=712, source_attempt=2)

    def api(self, repo, path):
        self.assertEqual(repo, transfer.REPOSITORY)
        self.calls.append(path)
        if path == "actions/artifacts/111":
            return self.artifact
        for run in (self.own, self.previous):
            url = f"actions/runs/{run['id']}"
            if path == url:
                if self.stale == (run["id"], self.downloaded):
                    return dict(run, run_attempt=run["run_attempt"] + 1, status="in_progress", conclusion=None)
                return run
            if path == url + f"/attempts/{run['run_attempt']}":
                return run
        self.fail(f"Unexpected API path {path}")

    def download(self, command, *, check, stdout):
        self.assertTrue(check)
        self.assertEqual(command, ["gh", "api", f"repos/{transfer.REPOSITORY}/actions/artifacts/111/zip"])
        self.downloaded = True
        stdout.write(self.content)

    def rejected(self, **options):
        with self.assertRaises(AssertionError):
            transfer.fetch_checkpoint(**dict(self.request, **options))
        self.assertFalse(self.root.exists())
        self.assertFalse(self.proof.exists())

    def test_cli_uses_job_id_digest_and_receipt_for_completed_grid(self):
        args = ["transfer", "--artifact-id", "111", "--digest", self.artifact["digest"],
                "--level", "radial", "--end", "60", "--root", str(self.root), "--proof", str(self.proof)]
        with patch.object(sys, "argv", args), patch.dict(os.environ, self.env):
            transfer.main()
        self.assertEqual(self.calls, ["actions/runs/905/attempts/3", "actions/runs/905",
                                     "actions/artifacts/111", "actions/runs/905"])
        self.assertTrue(json.loads((self.root / "checkpoint.json").read_bytes())["result"]["complete"])
        receipt = json.loads(self.proof.read_bytes())
        self.assertTrue(receipt["source_url"].endswith("/905/attempts/3"))
        self.assertEqual(receipt["artifact"]["digest"], self.artifact["digest"])
        self.assertTrue(receipt["zip_sha256_verified"])
        with self.assertRaises(AssertionError):
            transfer.fetch_checkpoint(**self.request)

    def test_attempt_mismatch_cannot_be_overridden_by_explicit_source(self):
        for kw in (dict(source_run=905, source_attempt=1), dict(source_run=905, source_attempt=3),
                   dict(source_run=712), dict(source_attempt=2), dict(source_sha="a" * 40)):
            with self.subTest(kw=kw):
                self.rejected(**kw)
        self.assertFalse(self.downloaded)

    def test_wrong_run_identity_and_trigger(self):
        for key, value in (("head_sha", "b" * 40), ("name", "different"), ("path", "other.yml"),
                           ("event", "pull_request"), ("head_branch", "topic"),
                           ("head_repository", dict(id=42, full_name="other/ipb-studio")),
                           ("head_repository", dict(id=999, full_name=transfer.REPOSITORY)),
                           ("conclusion", "failure")):
            with self.subTest(key=key), patch.dict(self.own, {key: value}):
                self.rejected()
        self.rejected(environment=dict(self.env, GITHUB_REF="refs/heads/topic"))
        self.assertFalse(self.downloaded)

    def test_wrong_artifact_and_metadata(self):
        for key, value in (("id", 112), ("expired", True), ("digest", "sha256:" + "a" * 64),
                           ("name", "kg-directional-checkpoint-radial-60-a2"),
                           ("created_at", "2026-12-10T01:59:00Z")):
            with self.subTest(key=key), patch.dict(self.artifact, {key: value}):
                self.rejected()
        for key, value in (("id", 712), ("head_sha", "b" * 40), ("head_repository_id", 43),
                           ("repository_id", 43), ("head_branch", "topic")):
            with self.subTest(key=key), patch.dict(self.artifact["workflow_run"], {key: value}):
                self.rejected()
        for kw in (dict(level="angular"), dict(end=30), dict(end=65), dict(end=540),
                   dict(expected_digest="sha256:000"), dict(level="fine")):
            with self.subTest(kw=kw):
                self.rejected(**kw)
        self.assertFalse(self.downloaded)

    def test_zip_digest_paths_and_embedded_case_must_agree(self):
        self.content += b"changed"
        self.rejected()
        for args in (dict(entry="../escape"), dict(level="angular"), dict(end=90)):
            with self.subTest(args=args):
                self.fixture(self.own, **args)
                self.rejected()
        self.assertFalse((self.root.parent / "escape").exists())

    def test_superseded_producer_or_consumer_leaves_no_checkpoint(self):
        self.fixture(self.previous)
        for run in (905, 712):
            for after in (False, True):
                with self.subTest(run=run, after=after):
                    self.stale = (run, after)
                    self.downloaded = False
                    self.rejected()
                    self.assertEqual(self.downloaded, after)

    def test_cross_run_requires_successful_current_attempt_and_matching_workflow(self):
        self.fixture(self.previous)
        for key, value in (("conclusion", "failure"), ("status", "in_progress"), ("workflow_id", 9),
                           ("updated_at", "2026-12-09T02:20:00Z")):
            with self.subTest(key=key), patch.dict(self.previous, {key: value}):
                self.rejected()
        self.rejected(source_sha="b" * 40)
        self.assertFalse(self.downloaded)
        transfer.fetch_checkpoint(**self.request, source_sha=self.previous["head_sha"])
        saved = json.loads(self.proof.read_bytes())
        self.assertTrue(saved["source_url"].endswith("/712/attempts/2"))
        self.assertTrue(saved["consuming_run_url"].endswith("/905/attempts/3"))

    def test_cross_commit_requires_unchanged_scientific_implementation(self):
        self.previous["head_sha"] = "b" * 40
        self.fixture(self.previous)
        hashes = {"solver": "2"}
        study = SimpleNamespace(implementation_hashes=lambda: hashes)
        with patch.dict(sys.modules, {"openfoam_kg_directional": study}):
            self.rejected()
            hashes["solver"] = "1"
            transfer.fetch_checkpoint(**self.request)
        self.assertTrue(self.proof.exists())


if __name__ == "__main__":
    unittest.main()
