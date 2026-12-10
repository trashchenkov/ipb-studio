import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import verify_calculation_acceptance as acceptance
import publish_results
import report_local

READERS_AVAILABLE = all(importlib.util.find_spec(name) for name in ("numpy", "scipy", "matplotlib", "reportlab", "PIL"))
PDF_AVAILABLE = READERS_AVAILABLE and importlib.util.find_spec("fitz") is not None


class CalculationAcceptanceCliTests(unittest.TestCase):
    def test_stdout_remains_json_when_python_and_child_replay_emit_diagnostics(self):
        # Exercise the real CLI entrypoint and OS pipes, not mocked print or
        # subprocess calls. Costly verification is irrelevant to this contract.
        runner = """
import subprocess, sys
sys.path.insert(0, sys.argv[1])
import verify_calculation_acceptance as acceptance
sys.argv = sys.argv[2:]
def checked(*args, **kwargs):
    print('Python replay diagnostic')
    subprocess.run([sys.executable, '-c', "print('Child replay diagnostic')"], check=True)
    if kwargs['case'] == 'fail':
        raise ValueError('Replay rejected fixture')
    return {'schema': acceptance.SCHEMA, 'checked': True}
acceptance.verify = checked
acceptance.main()
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / "run.json"
            run.write_text("{}")
            for case in ("user", "fail"):
                with self.subTest(case=case):
                    output = root / (case + ".json")
                    result = subprocess.run(
                        [sys.executable, "-c", runner, str(ROOT / "femm"), "verify_calculation_acceptance.py",
                         "--repo", "trashchenkov/ipb-studio", "--run", str(run),
                         "--request", str(root / "request.json"), "--bundle", str(root / "raw"),
                         "--proof", str(root / "verified"), "--archive", str(root / "archive"),
                         "--published-reports", str(root / "reports"), "--case", case, "--out", str(output)],
                        capture_output=True, text=True)
                    self.assertIn("Python replay diagnostic", result.stderr)
                    self.assertIn("Child replay diagnostic", result.stderr)
                    if case == "user":
                        self.assertEqual(result.returncode, 0, result.stderr)
                        value = json.loads(result.stdout)
                        self.assertEqual(value, {"schema": acceptance.SCHEMA, "checked": True})
                        self.assertEqual(json.loads(output.read_text()), value)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, "")
                        self.assertFalse(output.exists())
                        self.assertIn("Replay rejected fixture", result.stderr)


@unittest.skipUnless(READERS_AVAILABLE, "Scientific/public report reader runtime unavailable")
class CalculationAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = "trashchenkov/ipb-studio"
        self.generator = "b" * 40

    def inputs(self, kind="femm_harmonic"):
        """Use committed real physics with small synthetic workflow envelopes.

        Orchestration tests mock expensive RAW replay, whose invocation remains
        mandatory. Public archive readers and hashes are exercised unchanged.
        Separate tests exercise real PDF readers/renderers and iteration binding.
        """
        self.kind = kind
        self.run = dict(id=42, run_attempt=2, head_sha="a" * 40,
                        head_repository=dict(full_name=self.repo, id=314), head_branch="main",
                        name=acceptance.unified.NAME, path=".github/workflows/unified-calculation.yml",
                        event="workflow_dispatch", status="completed", conclusion="success",
                        created_at="2026-12-09T00:00:00Z", run_started_at="2026-12-09T01:00:00Z",
                        updated_at="2026-12-09T02:00:00Z")
        self.archive = self.root / "archive"
        self.reports = self.root / "reports"
        self.bundle = self.root / "raw"
        self.calc = self.bundle / "calculation"
        self.proof = self.root / "verified"
        self.prepared = self.root / "input"
        for folder in (self.archive, self.reports, self.calc, self.proof, self.prepared):
            folder.mkdir(parents=True, exist_ok=True)
        self.ident = "run-42/attempt-2/user"
        if kind in acceptance.FEMM_KINDS:
            index = acceptance.cli.gs.read(ROOT / "results/index.json")
            for entry in index["runs"]:
                original = acceptance.cli.gs.read(ROOT / entry["path"])
                request = original.get("requested_job", original["job"])
                if acceptance.cli.dispatch(request) == kind:
                    self.raw = {k: v for k, v in original.items() if k != "provenance"}
                    break
            else:
                self.fail("No committed " + kind + " fixture")
        elif kind == "femm_distributed_thermal":
            base = ROOT / "studies/distributed-thermal"
            original_entry = acceptance.cli.gs.read(base / "index.json")["entries"][0]
            original_folder = base / original_entry["id"]
            original = acceptance.cli.gs.read(base / original_entry["path"])
            self.raw = original["result"]
            request = self.raw["requested_job"]
        else:
            base = ROOT / "studies/networks"
            original_entry = next(e for e in acceptance.cli.gs.read(base / "index.json")["entries"]
                                  if e["kind"] == acceptance.NETWORK_KINDS[kind])
            original_folder = base / original_entry["id"]
            self.raw = acceptance.cli.gs.read(base / original_entry["path"])
            request = self.raw["requested_job"]
        self.request = copy.deepcopy(request)
        self.request_file = self.root / "request.json"
        acceptance.cli.gs.dump(self.request_file, self.request)
        self.raw_path = self.calc / acceptance.cli.RESULT_PATH[kind]
        self.raw_path.parent.mkdir(parents=True, exist_ok=True)
        acceptance.cli.gs.dump(self.raw_path, self.raw)
        identity = acceptance.unified.identity(42, 2, self.run["head_sha"])
        self.intent = dict(schema=acceptance.unified.SCHEMA, **identity, kind=kind,
                           event="workflow_dispatch", publish_result=True,
                           request_sha256=acceptance.cli.digest(self.request_file))
        acceptance.cli.gs.dump(self.bundle / "intent.json", self.intent)
        for path in (self.bundle / "input.json", self.calc / "request.json", self.prepared / "input.json"):
            shutil.copyfile(self.request_file, path)
        acceptance.cli.gs.dump(self.prepared / "intent.json", self.intent)
        acceptance.cli.gs.dump(self.calc / "manifest.json", dict(source_version=dict(repository_commit_sha=self.run["head_sha"])))
        self.verified = dict(kind=kind, request_sha256=self.intent["request_sha256"],
                             result_sha256=acceptance.cli.digest(self.raw_path), result_path=acceptance.cli.RESULT_PATH[kind])
        (self.proof / "report.pdf").write_bytes(b"Local PDF checked by the existing proof validator")
        self.verification = dict(schema=acceptance.unified.PROOF, **identity, kind=kind,
                                 event="workflow_dispatch", publish_result=True,
                                 request_sha256=self.verified["request_sha256"], result_sha256=self.verified["result_sha256"],
                                 report_sha256=acceptance.cli.digest(self.proof / "report.pdf"), report_pages=3)
        acceptance.cli.gs.dump(self.proof / "verification.json", self.verification)
        if kind in acceptance.FEMM_KINDS:
            publish_results.store_result(self.run, self.raw, self.archive / "results",
                                         source_name="GitHub Actions Windows FEMM 4.2 (unified)")
            self.index_path = self.archive / "results/index.json"
            self.entry = acceptance.cli.gs.read(self.index_path)["runs"][0]
        elif kind == "femm_distributed_thermal":
            self.base = self.archive / "studies/distributed-thermal"
            self.folder = self.base / self.ident
            self.folder.mkdir(parents=True)
            (self.raw_path.parent / "thermal-field.npz").write_bytes(b"Source NPZ fixture: replay is mocked, its exact digest is not")
            self.entry = acceptance.thermal.item(self.run, "user", self.raw)
            self.entry["run_url"] = acceptance.source_url(self.run)
            provenance = {**self.entry, **acceptance.thermal.source_provenance(self.run, self.repo),
                          "final_field_replay_max_K": 0.0,
                          "verification": "raw electromagnetic outputs, complete iteration history and final thermal field replay"}
            self.public = dict(schema=acceptance.thermal.PUBLICATION_SCHEMA, provenance=provenance, result=self.raw)
            acceptance.cli.gs.dump(self.folder / "result.json", self.public)
            (self.folder / "REPORT.md").write_text(acceptance.thermal.report(self.raw, provenance), encoding="utf-8")
            for name in ("temperature.png", "metal-detail.png"):
                shutil.copyfile(original_folder / name, self.folder / name)
            self.entry["source_sha256"] = acceptance.thermal.source_hashes(self.request, self.raw, self.raw_path.parent)
            self.entry["files_sha256"] = {name: acceptance.cli.digest(self.folder / name)
                                           for name in acceptance.thermal.PAYLOAD_FILES}
            self.index_path = self.base / "index.json"
            acceptance.cli.gs.dump(self.index_path, dict(schema=acceptance.thermal.INDEX_SCHEMA, entries=[self.entry]))
        else:
            self.base = self.archive / "studies/networks"
            self.folder = self.base / self.ident
            self.folder.mkdir(parents=True)
            shutil.copyfile(self.raw_path, self.folder / "result.json")
            for number in range(1, len(self.raw["sections"]) + 1):
                name = f"section-{number:03d}.json"
                shutil.copyfile(original_folder / name, self.folder / name)
                target = self.raw_path.parent / "sections" / f"{number:03d}" / "ipb_result.json"
                target.parent.mkdir(parents=True)
                shutil.copyfile(original_folder / name, target)
            for target in (self.folder / "REPORT.md", self.raw_path.parent / "REPORT.md"):
                shutil.copyfile(original_folder / "REPORT.md", target)
            self.entry = {k: v for k, v in original_entry.items() if k != "duplicate_of"}
            self.entry.update(id=self.ident, path=self.ident + "/result.json", run_id=42, run_attempt=2,
                              workflow_run_attempt=2, case="user", source_commit_sha=self.run["head_sha"],
                              source_provenance_version=2, repository=self.repo, source_run_url=acceptance.source_url(self.run),
                              created_at=self.run["created_at"], result_sha256=acceptance.cli.digest(self.raw_path))
            self.index_path = self.base / "index.json"
            acceptance.cli.gs.dump(self.index_path, dict(schema=acceptance.network.INDEX, entries=[self.entry]))
        self.layout = acceptance.select_publication(self.run, kind, self.archive, "user")
        self.source = self.archive / self.layout["source"]
        self.pdf = self.reports / self.layout["pdf"]
        self.pdf.parent.mkdir(parents=True)
        self.pdf.write_bytes(b"Actual public PDF bytes checked by a separate reader test")
        self.report_entry = dict(kind=self.layout["route"], run_id=42, source=self.layout["source"],
                                 path=self.layout["pdf"], source_sha256=acceptance.cli.digest(self.source),
                                 pdf_sha256=acceptance.cli.digest(self.pdf))
        if kind not in acceptance.FEMM_KINDS:
            self.report_entry["case"] = "user"
        self.save_reports()

    def save_reports(self):
        acceptance.cli.gs.dump(self.reports / "index.json", dict(schema="ipb-report-index-v1", generator_sha=self.generator,
                                                                entries=[self.report_entry]))

    def save_index(self):
        index = acceptance.cli.gs.read(self.index_path)
        index["runs" if self.kind in acceptance.FEMM_KINDS else "entries"] = [self.entry]
        acceptance.cli.gs.dump(self.index_path, index)

    @contextlib.contextmanager
    def validators(self, *, real_pdf=False):
        with contextlib.ExitStack() as stack:
            replay = stack.enter_context(patch.object(acceptance.cli, "verify", return_value=self.verified))
            stack.enter_context(patch.object(report_local, "check_pdf", return_value=3))
            iterations = stack.enter_context(patch.object(acceptance, "replay_iterations", return_value=[]))
            if not real_pdf:
                stack.enter_context(patch.object(acceptance, "check_public_pdf", return_value=dict(pages=3)))
            yield replay, iterations

    def verify(self, **kwargs):
        return acceptance.verify(self.run, self.repo, self.request_file, self.bundle, self.proof,
                                 self.archive, self.reports, **kwargs)

    def test_six_routes_bind_real_archive_payloads_and_proof_without_writes(self):
        for kind in sorted(acceptance.KINDS):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                self.inputs(kind)
                before = acceptance.tree_files(self.root)
                with self.validators() as (replay, iterations):
                    evidence = self.verify(input_bundle=self.prepared, expected_generator_sha=self.generator)
                self.assertEqual(acceptance.tree_files(self.root), before)
                replay.assert_called_once_with(self.calc)
                iterations.assert_called_once()
                self.assertEqual(evidence["kind"], kind)
                self.assertEqual(evidence["source_run"]["run_attempt"], 2)
                self.assertTrue(evidence["scope"]["full_raw_replay"])
                self.assertTrue(evidence["scope"]["input_artifact"])
                self.assertFalse(evidence["scope"]["live_browser_interactions"])
                self.assertFalse(evidence["scope"]["live_deployment_checked"])
                self.assertEqual(evidence["archive"]["attempt_qualified_path"], kind not in acceptance.FEMM_KINDS)

    def test_nonmanual_untrusted_failed_or_wrong_attempt_never_replays(self):
        self.inputs()
        for field, value in (("event", "push"), ("status", "in_progress"), ("conclusion", "failure"),
                             ("head_branch", "topic"), ("name", "Other workflow"), ("run_attempt", 3)):
            with self.subTest(field=field), self.validators() as (replay, _), self.assertRaises((AssertionError, ValueError)):
                acceptance.verify({**self.run, field: value}, self.repo, self.request_file, self.bundle,
                                  self.proof, self.archive, self.reports)
            replay.assert_not_called()

    def test_consent_exact_input_bytes_and_prepared_identity_required(self):
        self.inputs()
        acceptance.cli.gs.dump(self.bundle / "intent.json", {**self.intent, "publish_result": False})
        with self.validators() as (replay, _), self.assertRaisesRegex(AssertionError, "consent"):
            self.verify()
        replay.assert_not_called()
        acceptance.cli.gs.dump(self.bundle / "intent.json", self.intent)
        self.request_file.write_bytes(self.request_file.read_bytes() + b"\n")
        with self.validators(), self.assertRaisesRegex(AssertionError, "request bytes changed"):
            self.verify()
        shutil.copyfile(self.bundle / "input.json", self.request_file)
        acceptance.cli.gs.dump(self.prepared / "intent.json", {**self.intent, "run_attempt": 1})
        with self.validators(), self.assertRaises(AssertionError):
            self.verify(input_bundle=self.prepared)

    def test_femm_body_and_added_origin_are_independently_bound(self):
        self.inputs()
        original = acceptance.cli.gs.read(self.source)
        for change in (lambda obj: obj["result"]["regions"][0].update(P_W_per_m=0),
                       lambda obj: obj["provenance"].update(workflow_run_attempt=1),
                       lambda obj: obj["provenance"].update(created_at="2026-12-08T00:00:00Z"),
                       lambda obj: obj["provenance"].update(source_run_url=acceptance.source_url(42, repo=self.repo))):
            obj = copy.deepcopy(original)
            change(obj)
            acceptance.cli.gs.dump(self.source, obj)
            with self.validators(), self.assertRaisesRegex(AssertionError, "Public FEMM"):
                self.verify()

    def test_distributed_exact_npz_and_all_image_hashes_are_bound(self):
        self.inputs("femm_distributed_thermal")
        field = self.raw_path.parent / "thermal-field.npz"
        original = field.read_bytes()
        field.write_bytes(original + b"changed")
        with self.validators(), self.assertRaisesRegex(AssertionError, "NPZ digest mismatch"):
            self.verify()
        field.write_bytes(original)
        (self.folder / "temperature.png").write_bytes(b"changed image")
        with self.validators(), self.assertRaisesRegex(AssertionError, "hash mismatch"):
            self.verify()

    def test_network_rehashed_section_cannot_replace_the_replayed_raw(self):
        self.inputs("femm_return_network")
        section = self.raw_path.parent / "sections/001/ipb_result.json"
        section.write_bytes(section.read_bytes() + b"\n")
        with self.validators(), self.assertRaises(AssertionError):
            self.verify()

    def test_network_raw_result_and_report_bytes_are_required(self):
        self.inputs("femm_shell_network")
        report = self.raw_path.parent / "REPORT.md"
        report.write_bytes(report.read_bytes() + b"changed")
        with self.validators(), self.assertRaisesRegex(AssertionError, "network file differs"):
            self.verify()

    def test_exact_attempt_source_commit_and_creation_date_required(self):
        self.inputs("femm_shell_network")
        original = copy.deepcopy(self.entry)
        for change in ({"run_attempt": 1, "workflow_run_attempt": 1}, {"source_commit_sha": "c" * 40},
                       {"created_at": "2026-12-08T00:00:00Z"}, {"workflow_run_attempt": 3}):
            self.entry = {**original, **change}
            self.save_index()
            with self.subTest(change=change), self.validators(), self.assertRaises((AssertionError, ValueError)):
                self.verify()

    def test_network_source_must_match_api_even_if_repository_and_url_agree(self):
        self.inputs("femm_return_network")
        self.entry.update(repository="someone/else", source_run_url=acceptance.source_url(42, 2, repo="someone/else"))
        self.save_index()
        with self.assertRaisesRegex(AssertionError, "Network source differs from workflow API"):
            acceptance.select_publication(self.run, self.kind, self.archive, "user")
        for key in ("source_provenance_version", "repository", "source_run_url"):
            del self.entry[key]
        self.save_index()
        self.assertEqual(acceptance.select_publication(self.run, self.kind, self.archive, "user")["entry"], self.entry)

    def test_pdf_manifest_source_pdf_identity_and_generator_are_bound(self):
        self.inputs()
        original = copy.deepcopy(self.report_entry)
        for change in ({"source_sha256": "0" * 64}, {"pdf_sha256": "0" * 64},
                       {"source": "results/run-43.json"}, {"run_id": 43}, {"kind": "distributed"}):
            self.report_entry = {**original, **change}
            self.save_reports()
            with self.subTest(change=change), self.validators(), self.assertRaisesRegex(AssertionError, "PDF manifest"):
                self.verify()
        self.report_entry = original
        self.save_reports()
        with self.validators(), self.assertRaisesRegex(AssertionError, "generator commit mismatch"):
            self.verify(expected_generator_sha="c" * 40)

    def test_captured_restore_clipboard_and_downloads_do_not_claim_live_actions(self):
        self.inputs()
        restored, clipboard = self.root / "restored.json", self.root / "clipboard.json"
        restored.write_text(json.dumps(self.request, separators=(",", ":")), encoding="utf-8")
        shutil.copyfile(self.request_file, clipboard)
        downloads = self.root / "downloads"
        downloads.mkdir()
        shutil.copyfile(self.source, downloads / "result.json")
        shutil.copyfile(self.pdf, downloads / "report.pdf")
        with self.validators():
            evidence = self.verify(restored=restored, clipboard=clipboard, downloads=downloads)
            self.assertFalse(evidence["scope"]["live_browser_interactions"])
            self.assertTrue(evidence["browser_captures"]["restored_json"]["exact_json_preserved"])
            self.assertFalse(evidence["browser_captures"]["restored_json"]["exact_bytes_preserved"])
            altered = copy.deepcopy(self.request)
            altered["electrical"]["phase_current_rms_A"] += 1
            clipboard.write_text(json.dumps(altered))
            with self.assertRaisesRegex(AssertionError, "Restored/copied JSON"):
                self.verify(clipboard=clipboard)
            (downloads / "report.pdf").write_bytes(b"local or different public PDF")
            with self.assertRaisesRegex(AssertionError, "download differs"):
                self.verify(downloads=downloads)

    def test_every_evidence_tree_remains_unchanged(self):
        self.inputs()
        def mutate(_):
            (self.calc / "unexpected.txt").write_text("not read only")
            return self.verified
        with self.validators() as (replay, _), self.assertRaisesRegex(AssertionError, "modified evidence"):
            replay.side_effect = mutate
            self.verify()

    def test_artifact_ids_digests_sizes_and_entire_extracted_tree_are_bound(self):
        self.inputs()
        zipped = self.root / "zips"
        zipped.mkdir()
        records = []
        for ident, (kind, root) in enumerate((("raw", self.bundle), ("verified", self.proof), ("input", self.prepared)), 100):
            path = zipped / f"{ident}.zip"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as output:
                for name in acceptance.tree_files(root):
                    output.write(root / name, name)
            records.append(dict(id=ident, name=f"ipb-{kind}-2", expired=False,
                                size_in_bytes=path.stat().st_size, digest="sha256:" + acceptance.cli.digest(path),
                                created_at="2026-12-09T01:30:00Z", workflow_run=dict(id=42, head_sha=self.run["head_sha"],
                                head_branch="main", head_repository_id=314)))
        with self.validators():
            evidence = self.verify(input_bundle=self.prepared, artifact_records=records, artifact_zips=zipped)
            self.assertTrue(evidence["scope"]["artifact_zip_integrity"])
            self.assertEqual([e["id"] for e in evidence["artifact_zips"]], [100, 101, 102])
            records[0]["digest"] = "sha256:" + "0" * 64
            with self.assertRaises((AssertionError, ValueError)):
                self.verify(input_bundle=self.prepared, artifact_records=records, artifact_zips=zipped)

    def iteration_files(self):
        history = self.raw["result"]["thermal"]["history"] if self.kind == "femm_lumped_thermal" else self.raw["history"]
        for number, row in enumerate(history, 1):
            folder = self.calc / "payload/iterations" / f"{number:03d}"
            folder.mkdir(parents=True)
            if self.kind == "femm_lumped_thermal":
                job = copy.deepcopy(self.raw["job"])
                job["materials"]["phase_temperatures_C"] = row["input_temperatures_C"]
            else:
                base, settings, _ = acceptance.thermal.dt.validate(self.request)
                job = acceptance.thermal.dt.magnetic_job(base, settings, row["input_temperatures_C"])
            acceptance.cli.gs.dump(folder / "job.json", job)
            acceptance.cli.gs.dump(folder / "ipb_result.json", dict(job=job, result=dict(regions=row["regions"])))
        return history

    def test_lumped_replays_every_iteration_and_binds_its_own_losses(self):
        self.inputs("femm_lumped_thermal")
        history = self.iteration_files()
        with patch.object(acceptance.cli, "execute") as replay:
            checked = acceptance.replay_iterations(self.kind, self.request, self.bundle, self.raw)
            self.assertEqual(len(checked), len(history))
            self.assertEqual(replay.call_count, len(history))
            source = self.calc / "payload/iterations/001/ipb_result.json"
            original = acceptance.cli.gs.read(source)
            original["result"]["regions"][0]["P_W_per_m"] += 1
            acceptance.cli.gs.dump(source, original)
            with self.assertRaisesRegex(AssertionError, "history losses differ"):
                acceptance.replay_iterations(self.kind, self.request, self.bundle, self.raw)

    def test_distributed_replays_every_iteration_field_not_only_final(self):
        self.inputs("femm_distributed_thermal")
        history = self.iteration_files()
        def replay(folder, *args, **kwargs):
            row = history[int(folder.name) - 1]
            return {key: row[key] for key in ("mesh", "regions", "phase_heat_balance", "gap_k_W_mK_by_phase", "radiation")}, None
        with patch.object(acceptance.thermal.ct, "heat_step", side_effect=replay) as heat:
            checked = acceptance.replay_iterations(self.kind, self.request, self.bundle, self.raw)
            self.assertEqual(len(checked), len(history))
            self.assertEqual(heat.call_count, len(history))
            source = self.calc / "payload/iterations/001/job.json"
            original = acceptance.cli.gs.read(source)
            original["electrical"]["phase_current_rms_A"] += 1
            acceptance.cli.gs.dump(source, original)
            with self.assertRaisesRegex(AssertionError, "iteration job/history mismatch"):
                acceptance.replay_iterations(self.kind, self.request, self.bundle, self.raw)

    def test_paths_reject_escapes_and_linked_parents(self):
        self.inputs()
        for relative in ("../request.json", "/etc/passwd", "results/../results/index.json", "results\\index.json", "results//index.json"):
            with self.subTest(relative=relative), self.assertRaises(AssertionError):
                acceptance.safe_path(self.archive, relative)
        (self.archive / "linked").symlink_to(self.archive / "results", target_is_directory=True)
        with self.assertRaisesRegex(AssertionError, "symlinks"):
            acceptance.safe_path(self.archive, "linked/index.json")

    @unittest.skipUnless(PDF_AVAILABLE, "PDF/scientific dependencies unavailable")
    def test_real_reports_for_all_six_kinds_and_exact_provenance_reader(self):
        import report_pdf
        for kind in sorted(acceptance.KINDS):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                self.inputs(kind)
                if not (self.archive / "results/index.json").exists():
                    (self.archive / "results").mkdir()
                    acceptance.cli.gs.dump(self.archive / "results/index.json", dict(schema="ipb-results-index-v1", runs=[]))
                with contextlib.redirect_stdout(io.StringIO()):
                    report_pdf.build(self.archive, self.reports, self.generator, only={self.layout["pdf"]})
                with self.validators(real_pdf=True):
                    evidence = self.verify(expected_generator_sha=self.generator)
                self.assertGreaterEqual(evidence["public_pdf"]["pages"], 3)
                self.assertEqual(evidence["public_pdf"]["source_run_url"], acceptance.source_url(self.run))
                self.assertEqual(evidence["public_pdf"]["source_created_at"], self.run["created_at"])
                for bad_run in ({**self.run, "run_attempt": 3}, {**self.run, "created_at": "2026-12-08T00:00:00Z"}):
                    with self.assertRaisesRegex(AssertionError, "Public PDF source"):
                        acceptance.check_public_pdf(self.pdf, bad_run, self.repo, kind, self.layout["source"],
                                                    acceptance.cli.digest(self.source), self.generator)


if __name__ == "__main__":
    unittest.main()
