import contextlib
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import verify_publication_acceptance as acceptance

PDF_AVAILABLE = all(importlib.util.find_spec(name) for name in ("fitz", "numpy", "scipy"))


class PublicationAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = "trashchenkov/ipb-studio"

    def inputs(self, kind=acceptance.archive.KIND):
        """Small envelopes test orchestration; solver/PDF validators have their own tests."""
        self.kind = kind
        filename = ("acceptance_cases/return-thermal-custom.json" if kind == acceptance.archive.RETURN_KIND
                    else "network_thermal_cases/circular-custom.json")
        self.request_file = self.root / "submitted.json"
        shutil.copyfile(ROOT / "femm" / filename, self.request_file)
        self.request = json.loads(self.request_file.read_bytes())
        self.run = dict(id=42, run_attempt=2, head_sha="a" * 40,
                        head_repository=dict(full_name=self.repo, id=314), head_branch="main",
                        name=acceptance.unified.NAME, path=".github/workflows/unified-calculation.yml",
                        event="workflow_dispatch", status="completed", conclusion="success",
                        created_at="2026-12-09T00:00:00Z", run_started_at="2026-12-09T01:00:00Z",
                        updated_at="2026-12-09T02:00:00Z")
        self.bundle = self.root / "raw"
        self.proof = self.root / "verified"
        self.prepared = self.root / "prepared"
        self.archive = self.root / "archive"
        self.proof.mkdir()
        self.calc = self.bundle / "calculation"
        self.calc.mkdir(parents=True)
        self.result = dict(requested_job=self.request, history=[dict(iteration=5)])
        source = self.calc / acceptance.cli.RESULT_PATH[kind]
        source.parent.mkdir(parents=True)
        acceptance.cli.gs.dump(source, self.result)
        for path in (self.bundle / "input.json", self.calc / "request.json"):
            shutil.copyfile(self.request_file, path)
        identity = acceptance.unified.identity(42, 2, self.run["head_sha"])
        self.intent = dict(schema=acceptance.unified.SCHEMA, **identity, event="workflow_dispatch",
                           publish_result=True, kind=kind, request_sha256=acceptance.cli.digest(self.request_file))
        acceptance.cli.gs.dump(self.bundle / "intent.json", self.intent)
        self.prepared.mkdir()
        for name in ("input.json", "intent.json"):
            shutil.copyfile(self.bundle / name, self.prepared / name)
        acceptance.cli.gs.dump(self.calc / "manifest.json", dict(source_version=dict(repository_commit_sha=self.run["head_sha"])))
        self.verified = dict(kind=kind, request_sha256=self.intent["request_sha256"],
                             result_sha256=acceptance.cli.digest(source), result_path=acceptance.cli.RESULT_PATH[kind])
        (self.proof / "report.pdf").write_bytes(b"Local proof PDF checked by the existing validator")
        self.verification = dict(schema=acceptance.unified.PROOF, **identity, event="workflow_dispatch",
                                 publish_result=True, kind=kind, request_sha256=self.verified["request_sha256"],
                                 result_sha256=self.verified["result_sha256"],
                                 report_sha256=acceptance.cli.digest(self.proof / "report.pdf"), report_pages=3)
        acceptance.cli.gs.dump(self.proof / "verification.json", self.verification)
        sections = len(self.request["network"]["lengths_m"])
        self.folder = self.archive / "run-42/attempt-2/user"
        self.folder.mkdir(parents=True)
        for rel in acceptance.archive.expected_files(sections, kind):
            path = self.folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"Compact field or public PDF checked by the existing validator")
        shutil.copyfile(self.request_file, self.folder / "request.json")
        shutil.copyfile(source, self.folder / "result.json")
        self.entry = dict(id="run-42/attempt-2/user", path="run-42/attempt-2/user/result.json",
                          run_id=42, run_attempt=2, workflow_run_attempt=2, case="user", kind=kind,
                          status="validated", source_commit_sha=self.run["head_sha"], created_at=self.run["created_at"],
                          source_provenance_version=2,source_run_url=acceptance.source_url(self.run),
                          section_count=sections, length_m=sum(self.request["network"]["lengths_m"]),
                          iterations=5, total_losses_W=1200, contact_losses_W=100,
                          max_conductor_C=52, max_shell_C=42,
                          files_sha256={rel: acceptance.cli.digest(self.folder / rel)
                                        for rel in acceptance.archive.expected_files(sections, kind)})
        if kind == acceptance.archive.RETURN_KIND:
            self.entry.update(max_return_C=44, return_losses_W=80)
        self.copy_raw_fields()
        self.save_index()

    def copy_raw_fields(self):
        for section in range(1, self.entry["section_count"] + 1):
            root = self.calc / "payload/final" / f"{section:03d}"
            fields = {"thermal-field.npz": root / "thermal-field.npz"}
            if self.entry["kind"] == acceptance.archive.RETURN_KIND:
                fields = {"thermal-field.npz": root / "abc/thermal-field.npz",
                          "return-field.npz": root / "return/thermal-field.npz"}
            iteration = self.result["history"][-1]["iteration"]
            fields["section.json"] = (self.calc / "payload/iterations" / f"{iteration:03d}" /
                                      f"{section:03d}/direct/ipb_result.json")
            for name, path in fields.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.folder / f"{section:03d}" / name, path)

    def save_index(self):
        acceptance.cli.gs.dump(self.archive / "index.json", dict(schema=acceptance.archive.INDEX, entries=[self.entry]))

    @contextlib.contextmanager
    def validators(self):
        # Keep real intent/proof/source/attempt/hash checks; isolate the costly
        # numerical and PDF validators, which the committed-archive test also exercises.
        with patch.object(acceptance.cli, "verify", return_value=self.verified) as replay, \
             patch.object(acceptance.archive, "read_publication", return_value=self.result) as read, \
             patch.object(acceptance.report_local, "check_pdf", return_value=3) as pdf:
            yield replay, read, pdf

    def verify(self, **kwargs):
        return acceptance.verify(self.run, self.repo, self.request_file, self.bundle, self.proof, self.archive, **kwargs)

    def test_both_thermal_modes_bind_raw_proof_archive_and_pdf_without_writes(self):
        for kind in acceptance.archive.KINDS:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                self.inputs(kind)
                before = acceptance.tree_files(self.root)
                with self.validators() as (replay, read, pdf):
                    evidence = self.verify(input_bundle=self.prepared, require_attempt_path=True)
                self.assertEqual(acceptance.tree_files(self.root), before)
                self.assertEqual(evidence["kind"], kind)
                self.assertEqual(evidence["source_run"]["run_attempt"], 2)
                self.assertEqual(evidence["archive"]["id"], "run-42/attempt-2/user")
                self.assertEqual(evidence["archive"]["section_count"], 2 if kind == acceptance.archive.KIND else 1)
                self.assertTrue(evidence["scope"]["input_artifact"])
                self.assertFalse(evidence["scope"]["live_browser_interactions"])
                self.assertFalse(evidence["scope"]["artifact_zip_integrity"])
                replay.assert_called_once_with(self.calc)
                read.assert_called_once_with(self.archive, self.entry)
                self.assertEqual(pdf.call_count, 2)
                self.assertEqual(pdf.call_args.kwargs["publication"]["source_commit_sha"], self.run["head_sha"])
                self.assertEqual(pdf.call_args.kwargs["publication"]["source_run_url"],acceptance.source_url(self.run))
                self.assertEqual(pdf.call_args.kwargs["publication"]["created_at"],self.run["created_at"])
                self.assertEqual(evidence["source_run_url"],acceptance.source_url(self.run))
                self.assertFalse(evidence["public_pdf"]["legacy_provenance"])
                self.assertEqual(evidence["public_pdf"]["source_created_at"],self.run["created_at"])

    def test_untrusted_failed_or_nonmanual_run_never_replays(self):
        self.inputs()
        for change in ({"event": "push"}, {"conclusion": "failure"}, {"status": "in_progress"},
                       {"head_branch": "topic"}, {"name": "another workflow"},
                       {"path": ".github/workflows/another.yml"}, {"run_attempt": True},
                       {"head_repository": dict(full_name="someone/else", id=314)}):
            with self.subTest(change=change), self.validators() as (replay, _, _), self.assertRaises(AssertionError):
                acceptance.verify({**self.run, **change}, self.repo, self.request_file, self.bundle, self.proof, self.archive)
            replay.assert_not_called()

    def test_missing_or_conflicting_attempt_and_wrong_source_commit_rejected(self):
        self.inputs()
        original = copy.deepcopy(self.entry)
        for change in ({"run_attempt": 1, "workflow_run_attempt": 1}, {"workflow_run_attempt": 3},
                       {"source_commit_sha": "b" * 40}):
            self.entry = {**original, **change}
            self.save_index()
            with self.subTest(change=change), self.validators(), self.assertRaises(AssertionError):
                self.verify()
        self.entry = {key: value for key, value in original.items() if key not in ("run_attempt", "workflow_run_attempt")}
        self.entry.update(id="run-42/user", path="run-42/user/result.json")
        self.entry.pop("source_provenance_version");self.entry.pop("source_run_url")
        self.save_index()
        with self.validators(), self.assertRaisesRegex(AssertionError, "exact source attempt"):
            self.verify()

    def test_known_historical_attempt_works_but_cannot_satisfy_new_path_gate(self):
        self.inputs()
        old = self.archive / "run-42/user"
        self.folder.rename(old)
        self.folder = old
        self.entry.update(id="run-42/user", path="run-42/user/result.json")
        self.entry.pop("source_provenance_version");self.entry.pop("source_run_url")
        self.save_index()
        with self.validators():
            self.assertFalse(self.verify()["archive"]["attempt_qualified_path"])
            with self.assertRaisesRegex(AssertionError, "attempt-qualified"):
                self.verify(require_attempt_path=True)

    def test_complete_origin_rejects_source_date_and_attempt_url_mismatch(self):
        self.inputs()
        original=copy.deepcopy(self.entry)
        for change in ({"created_at":"2026-12-08T23:59:59Z"},
                       {"source_run_url":acceptance.source_url(self.run["id"],repo=self.repo)},
                       {"source_run_url":acceptance.source_url(self.run["id"],3,repo=self.repo)},
                       {"source_run_url":acceptance.source_url(self.run["id"],2,repo="someone/else")}):
            self.entry={**original,**change};self.save_index()
            with self.subTest(change=change),self.validators(),self.assertRaises((AssertionError,ValueError)):
                self.verify()

    def test_legacy_attempt_path_does_not_imply_new_pdf_provenance(self):
        self.inputs()
        self.entry.pop("source_provenance_version");self.entry.pop("source_run_url")
        self.save_index()
        before=acceptance.tree_files(self.root)
        with self.validators() as (_,_,pdf):
            evidence=self.verify(require_attempt_path=True)
        base=acceptance.source_url(self.run["id"],repo=self.repo)
        self.assertEqual(pdf.call_args.kwargs["publication"]["source_run_url"],base)
        self.assertNotIn("created_at",pdf.call_args.kwargs["publication"])
        self.assertEqual(evidence["source_run_url"],acceptance.source_url(self.run))
        self.assertEqual(evidence["public_pdf"]["source_run_url"],base)
        self.assertTrue(evidence["public_pdf"]["legacy_provenance"])
        self.assertEqual(acceptance.tree_files(self.root),before)

    def test_explicit_consent_and_exact_submitted_bytes_are_required(self):
        self.inputs()
        acceptance.cli.gs.dump(self.bundle / "intent.json", {**self.intent, "publish_result": False})
        with self.validators() as (replay, _, _), self.assertRaisesRegex(AssertionError, "consent"):
            self.verify()
        replay.assert_not_called()
        acceptance.cli.gs.dump(self.bundle / "intent.json", self.intent)
        self.request_file.write_bytes(self.request_file.read_bytes() + b"\n")
        with self.validators(), self.assertRaisesRegex(AssertionError, "Submitted request bytes changed"):
            self.verify()

    def test_prepared_proof_and_public_result_cannot_mix_attempts_or_inputs(self):
        self.inputs()
        acceptance.cli.gs.dump(self.prepared / "intent.json", {**self.intent, "run_attempt": 1})
        with self.validators(), self.assertRaises(AssertionError):
            self.verify(input_bundle=self.prepared)
        acceptance.cli.gs.dump(self.proof / "verification.json", {**self.verification, "run_attempt": 1})
        with self.validators(), self.assertRaises(AssertionError):
            self.verify()
        acceptance.cli.gs.dump(self.proof / "verification.json", self.verification)
        self.entry["files_sha256"]["result.json"] = "f" * 64
        self.save_index()
        with self.validators(), self.assertRaisesRegex(AssertionError, "Public result differs"):
            self.verify()

    def test_restored_and_copied_json_and_actual_download_hashes(self):
        self.inputs()
        restored = self.root / "restored.json"
        copied = self.root / "clipboard.json"
        restored.write_text(json.dumps(self.request, indent=2), encoding="utf-8")
        copied.write_bytes(self.request_file.read_bytes())
        downloaded = self.root / "downloads"
        downloaded.mkdir()
        for name in ("report.pdf", "request.json"):
            shutil.copyfile(self.folder / name, downloaded / name)
        with self.validators():
            evidence = self.verify(restored=restored, clipboard=copied, downloads=downloaded)
            self.assertTrue(evidence["scope"]["restored_json"])
            self.assertFalse(evidence["scope"]["live_browser_interactions"])
            self.assertFalse(evidence["browser_captures"]["restored_json"]["exact_bytes_preserved"])
            self.assertTrue(evidence["browser_captures"]["clipboard_json"]["exact_bytes_preserved"])
            self.assertEqual(set(evidence["browser_captures"]["downloaded_files"]), {"report.pdf", "request.json"})
            (downloaded / "request.json").unlink()
            with self.assertRaisesRegex(AssertionError, "downloaded original"):
                self.verify(downloads=downloaded)
            shutil.copyfile(self.folder / "result.json", downloaded / "result.json")
            self.assertEqual(set(self.verify(downloads=downloaded)["browser_captures"]["downloaded_files"]),
                             {"report.pdf", "result.json"})
            altered = copy.deepcopy(self.request)
            altered["section_thermal"][1]["ambient_C"] += 1
            copied.write_text(json.dumps(altered))
            with self.assertRaisesRegex(AssertionError, "Restored/copied JSON"):
                self.verify(clipboard=copied)
            (downloaded / "report.pdf").write_bytes(b"a different PDF")
            with self.assertRaisesRegex(AssertionError, "Browser download differs"):
                self.verify(downloads=downloaded)
        self.assertTrue(acceptance.same_json(dict(x=[1.0]), dict(x=[1])))
        self.assertFalse(acceptance.same_json(dict(x=[True]), dict(x=[1])))

    def test_replay_must_leave_all_raw_evidence_unchanged(self):
        self.inputs()
        def mutation(_):
            (self.calc / "extra.txt").write_text("unexpected side effect")
            return self.verified
        with self.validators() as (replay, _, _):
            replay.side_effect = mutation
            with self.assertRaisesRegex(AssertionError, "Acceptance modified evidence"):
                self.verify()

    def test_rehashed_public_fields_cannot_replace_replayed_fields(self):
        for kind in acceptance.archive.KINDS:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                self.inputs(kind)
                name = "return-field.npz" if kind == acceptance.archive.RETURN_KIND else "thermal-field.npz"
                target = "001/" + name
                (self.folder / target).write_bytes(b"different field with a matching new index hash")
                self.entry["files_sha256"][target] = acceptance.cli.digest(self.folder / target)
                self.save_index()
                with self.validators(), self.assertRaisesRegex(AssertionError, "differs from replayed raw evidence"):
                    self.verify()

    def test_published_section_is_bound_to_the_replayed_final_iteration(self):
        self.inputs()
        source = self.calc / "payload/iterations/005/001/direct/ipb_result.json"
        source.write_bytes(b"different direct FEMM section")
        with self.validators(), self.assertRaisesRegex(AssertionError, "differs from replayed raw evidence"):
            self.verify()

    def zipped_artifacts(self):
        directory = self.root / "zips"
        directory.mkdir()
        records = []
        for ident, (kind, root) in enumerate((("raw", self.bundle), ("verified", self.proof), ("input", self.prepared)), 100):
            path = directory / f"{ident}.zip"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
                for name in acceptance.tree_files(root):
                    zipped.write(root / name, name)
            records.append(dict(id=ident, name=f"ipb-{kind}-2", expired=False,
                                size_in_bytes=path.stat().st_size, digest="sha256:" + acceptance.cli.digest(path),
                                created_at="2026-12-09T01:30:00Z", workflow_run=dict(id=42, head_sha=self.run["head_sha"],
                                head_branch="main", head_repository_id=314)))
        return records, directory

    def test_immutable_artifact_ids_digest_and_all_extracted_files_are_bound(self):
        self.inputs()
        records, zipped = self.zipped_artifacts()
        with self.validators():
            evidence = self.verify(input_bundle=self.prepared, artifact_records={"artifacts": records}, artifact_zips=zipped)
            self.assertTrue(evidence["scope"]["artifact_zip_integrity"])
            self.assertEqual([record["id"] for record in evidence["artifact_zips"]], [100, 101, 102])
            bad = copy.deepcopy(records)
            bad[0]["digest"] = "sha256:" + "f" * 64
            with self.assertRaisesRegex(AssertionError, "Artifact ZIP digest mismatch"):
                self.verify(artifact_records=bad, artifact_zips=zipped)
            (self.bundle / "extra.txt").write_text("not from the selected artifact")
            with self.assertRaisesRegex(AssertionError, "ZIP/extracted evidence mismatch"):
                self.verify(artifact_records=records, artifact_zips=zipped)

    @unittest.skipUnless(PDF_AVAILABLE, "Compact field and PDF runtime")
    def test_real_committed_return_archive_and_pdf_provenance(self):
        self.inputs(acceptance.archive.RETURN_KIND)
        source = ROOT / "studies/shell-network-thermal"
        entry = next(e for e in acceptance.cli.gs.read(source / "index.json")["entries"] if e["run_id"] == 48217775495)
        self.entry = copy.deepcopy(entry)
        shutil.rmtree(self.archive)
        shutil.copytree(source / entry["id"], self.archive / entry["id"])
        self.folder = self.archive / entry["id"]
        self.result = acceptance.cli.gs.read(self.folder / "result.json")
        self.copy_raw_fields()
        self.save_index()
        self.run.update(id=entry["run_id"], run_attempt=entry["run_attempt"], head_sha=entry["source_commit_sha"])
        identity = acceptance.unified.identity(self.run["id"], self.run["run_attempt"], self.run["head_sha"])
        self.intent.update(identity)
        acceptance.cli.gs.dump(self.bundle / "intent.json", self.intent)
        self.verified["result_sha256"] = entry["files_sha256"]["result.json"]
        # The committed compact fixture cannot stand in for the raw solver
        # artifact. Only this full-replay boundary is stubbed here; public
        # archive bytes, NPZ fields, PDF text/links and source provenance are real.
        with patch.object(acceptance.unified, "validate_proof", return_value=(self.intent, self.request, self.verified)):
            evidence = self.verify()
            self.assertEqual(evidence["public_pdf"]["pages"], 8)
            self.assertEqual(len(evidence["archive"]["files"]), 9)
            image = self.archive / entry["id"] / "001/temperature.png"
            original_image = image.read_bytes()
            image.write_bytes(original_image + b"tampered")
            with self.assertRaisesRegex(AssertionError, "Archive hash mismatch"):
                self.verify()
            image.write_bytes(original_image)
            # A plausible NPZ with a matching new index hash still has to equal
            # the independently replayed raw field, not just pass shape checks.
            import numpy as np
            field = self.folder / "001/thermal-field.npz"
            with np.load(field, allow_pickle=False) as data:
                changed = {key: data[key].copy() for key in data.files}
            changed["T_C"] += 11
            np.savez_compressed(field, **changed)
            self.entry["files_sha256"]["001/thermal-field.npz"] = acceptance.cli.digest(field)
            self.save_index()
            with self.assertRaisesRegex(AssertionError, "differs from replayed raw evidence"):
                self.verify()

if __name__ == "__main__":
    unittest.main()
