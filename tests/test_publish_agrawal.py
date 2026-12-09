"""Publication boundary tests; numerical study validation has its own tests."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import sys
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "femm/publish_agrawal.py"
sys.path.insert(0, str(MODULE.parent))
SPEC = importlib.util.spec_from_file_location("publish_agrawal", MODULE)
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)
SHA = "a" * 40


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()} if root.exists() else {}


def fixture(root, run_id="101", passed=True):
    root.mkdir(parents=True)
    manifest = {"schema": "ipb-agrawal-study-manifest-v1", "status": "completed", "source_sha": SHA,
                "run_id": run_id, "planned_meshes_mm": [4, 2, 1], "completed_cases": []}
    for mesh in (4, 2, 1):
        folder = root / f"cases/mesh-{mesh}"
        folder.mkdir(parents=True)
        files = {"job.json": '{"test_fixture":true}\n', "ipb_result.json": '{"test_fixture":true}\n',
                 "case_bonded.lua": "-- fixture, not a FEMM experiment\n", "case_bonded.fem": "fixture model\n",
                 "RESULTS.md": "Fixture report\n", "results_bonded.csv": "region,phase\n",
                 "field_bonded.csv": "x_mm,y_mm\n", "circuits_bonded.csv": "circuit\n", "forces_bonded.csv": "region,phase\n"}
        for name, content in files.items():
            (folder / name).write_text(content, encoding="utf-8")
        manifest["completed_cases"].append({"mesh_mm": mesh, "path": f"cases/mesh-{mesh}",
                                           "result_path": f"cases/mesh-{mesh}/ipb_result.json",
                                           "sha256": {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in files}})
    write_json(root / "manifest.json", manifest)
    write_json(root / "study.json", {"schema": "ipb-agrawal-study-v1", "status": "completed", "source_sha": SHA,
                                    "run_id": run_id, "convergence": {"passed": passed}, "cases": manifest["completed_cases"]})
    write_json(root / "reference.json", {"literal_reference": True})
    (root / "report.md").write_text("# Fixture\nConvergence: " + str(passed), encoding="utf-8")
    (root / "report.html").write_text("<!doctype html><title>Fixture</title>", encoding="utf-8")
    return root


class AgrawalPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.destination = self.root / "studies/agrawal"
        self.verifier = patch.object(publisher.subprocess, "run")
        self.checked = self.verifier.start()
        self.addCleanup(self.verifier.stop)
        self.addCleanup(self.temporary.cleanup)

    def publish(self, source, run_id="101", attempt="1"):
        return publisher.publish(source, self.destination, SHA, run_id, attempt, created_at="2026-12-09T00:00:00Z")

    def test_publication_is_idempotent_and_preserves_reference_and_other_studies(self):
        self.destination.mkdir(parents=True)
        reference = b"independent literal reference must remain\n"
        (self.destination / "reference.md").write_bytes(reference)
        first = fixture(self.root / "first", "101")
        source_before = snapshot(first)
        self.publish(first)
        self.assertEqual(snapshot(first), source_before)
        published = snapshot(self.destination / "run-101/attempt-1")
        for name, data in source_before.items():
            self.assertEqual(published[name], data)
        provenance = json.loads(published["provenance.json"])
        self.assertEqual(provenance["workflow_run_id"], 101)
        self.assertEqual(provenance["source_commit_sha"], SHA)
        self.assertEqual(provenance["status"], "validated")
        self.assertEqual(provenance["files_sha256"], {name: hashlib.sha256(data).hexdigest() for name, data in source_before.items()})
        self.checked.assert_called_once()
        command = self.checked.call_args.args[0]
        self.assertEqual(command[-4:], ["--source-sha", SHA, "--run-id", "101"])
        self.assertTrue(self.checked.call_args.kwargs["check"])
        second = fixture(self.root / "second", "102")
        self.publish(second, "102")
        all_before = snapshot(self.destination)
        self.publish(first)
        self.assertEqual(snapshot(self.destination), all_before)
        self.assertEqual((self.destination / "reference.md").read_bytes(), reference)
        self.assertEqual(snapshot(self.destination / "run-101/attempt-1"), published)
        latest = json.loads((self.destination / "latest.json").read_text())
        self.assertEqual(latest["run_id"], "102")
        self.assertIn("run-102/attempt-1/report.html", (self.destination / "latest.html").read_text())

    def test_failed_convergence_is_published_as_completed_with_false_gate(self):
        source = fixture(self.root / "source", passed=False)
        self.publish(source)
        latest = json.loads((self.destination / "latest.json").read_text())
        self.assertEqual(latest["status"], "completed")
        self.assertIs(latest["convergence_passed"], False)
        self.assertIn("не выполнен", (self.destination / "latest.html").read_text(encoding="utf-8"))
        study = json.loads((self.destination / "run-101/attempt-1/study.json").read_text())
        self.assertIs(study["convergence"]["passed"], False)

    def test_attempts_have_separate_immutable_evidence_and_late_attempt_cannot_roll_back_latest(self):
        source = fixture(self.root / "source")
        original = (source / "report.md").read_bytes()
        self.publish(source)
        first = snapshot(self.destination / "run-101/attempt-1")
        (source / "report.md").write_bytes(original + b"\nUpdated report in the second completed attempt.\n")
        self.publish(source, attempt="2")
        self.assertEqual(snapshot(self.destination / "run-101/attempt-1"), first)
        before = snapshot(self.destination)
        (source / "report.md").write_bytes(original)
        self.publish(source)
        self.assertEqual(snapshot(self.destination), before)
        latest = json.loads((self.destination / "latest.json").read_text())
        self.assertEqual(latest["run_attempt"], 2)
        self.assertTrue(latest["workflow_url"].endswith("/101/attempts/2"))

    def test_historical_unknown_attempt_remains_a_readable_separate_entry(self):
        source = fixture(self.root / "source")
        historical = publisher.pointer("101", SHA, True)
        write_json(self.destination / "index.json", {"schema": "ipb-agrawal-index-v1", "runs": [historical]})
        path = self.destination / "run-101/report.html";path.parent.mkdir()
        path.write_bytes(b"Historical report must remain unchanged\n")
        self.publish(source)
        self.assertEqual(path.read_bytes(), b"Historical report must remain unchanged\n")
        runs = json.loads((self.destination / "index.json").read_text())["runs"]
        self.assertEqual(runs[-1], historical)
        self.assertNotIn("run_attempt", runs[-1])

    def test_incomplete_wrong_identity_and_traversal_are_rejected_before_publication(self):
        source = fixture(self.root / "source")
        path = source / "manifest.json"
        original = json.loads(path.read_text())
        for mutation in ("incomplete", "wrong_sha", "wrong_id", "traversal", "missing_case"):
            with self.subTest(mutation=mutation):
                value = json.loads(json.dumps(original))
                if mutation == "incomplete":
                    value["status"] = "failed"
                elif mutation == "wrong_sha":
                    value["source_sha"] = "b" * 40
                elif mutation == "wrong_id":
                    value["run_id"] = "999"
                elif mutation == "traversal":
                    value["completed_cases"][0]["path"] = "../../results"
                else:
                    value["completed_cases"].pop()
                write_json(path, value)
                with self.assertRaises(ValueError):
                    self.publish(source)
                self.assertFalse(self.destination.exists())
        self.checked.assert_not_called()

    def test_verifier_failure_cannot_modify_published_studies(self):
        first = fixture(self.root / "first")
        self.publish(first)
        before = snapshot(self.destination)
        second = fixture(self.root / "second", "102")
        self.checked.side_effect = subprocess.CalledProcessError(1, ["study", "verify"])
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish(second, "102")
        self.assertEqual(snapshot(self.destination), before)

    def test_run_id_is_immutable_and_symlinks_are_rejected(self):
        source = fixture(self.root / "source")
        self.publish(source)
        before = snapshot(self.destination)
        (source / "report.md").write_text("different report", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "different published evidence"):
            self.publish(source)
        self.assertEqual(snapshot(self.destination), before)
        external = self.root / "outside.txt"
        external.write_text("not evidence", encoding="utf-8")
        (source / "cases/mesh-4/external.txt").symlink_to(external)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            self.publish(source)
        self.assertEqual(snapshot(self.destination), before)


class AgrawalPublicationIntegrationTests(unittest.TestCase):
    def test_real_verifier_publication_replay_and_failed_mesh_gate(self):
        # The electromagnetic values are synthetic and explicitly marked in the
        # fixture. All CSV parsing, hashes, report replay and publisher checks
        # below run through the production code, without a mocked verifier.
        from test_agrawal_study import make_synthetic_study, TEST_SHA, TEST_RUN_ID
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for passed, factors in ((True, {4: 1.002, 2: 1.0005, 1: 1.0}), (False, {4: 1.3, 2: 1.2, 1: 1.0})):
                with self.subTest(convergence_passed=passed):
                    source = root / ("source-pass" if passed else "source-fail")
                    destination = root / ("published-pass" if passed else "published-fail")
                    make_synthetic_study(source, factors=factors)
                    source_before = snapshot(source)
                    destination.mkdir()
                    reference = b"Separate literal reference remains unchanged\n"
                    (destination / "reference.md").write_bytes(reference)
                    entry = publisher.publish(source, destination, TEST_SHA, TEST_RUN_ID, "1", created_at="2026-12-09T00:00:00Z")
                    self.assertIs(entry["convergence_passed"], passed)
                    self.assertEqual(snapshot(source), source_before)
                    copied = snapshot(destination / ("run-" + TEST_RUN_ID + "/attempt-1"))
                    for name, payload in source_before.items():
                        self.assertEqual(copied[name], payload)
                    complete_before = snapshot(destination)
                    publisher.publish(source, destination, TEST_SHA, TEST_RUN_ID, "1", created_at="2026-12-09T00:00:00Z")
                    self.assertEqual(snapshot(destination), complete_before)
                    self.assertEqual((destination / "reference.md").read_bytes(), reference)
                    self.assertIs(json.loads((destination / "latest.json").read_text())["convergence_passed"], passed)


if __name__ == "__main__":
    unittest.main()
