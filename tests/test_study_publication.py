"""Attempt isolation for all study/report routes, without network or solvers."""
import copy
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import study_publication as studies
import workflow_artifacts as wa


def run_meta(key="shell-connection", ident=123, attempt=1):
    source = studies.SOURCES[key]
    return dict(id=ident, run_attempt=attempt, head_sha="a" * 40, name=source["name"],
                path=".github/workflows/" + source["filename"], head_branch="main",
                head_repository=dict(id=9, full_name="owner/repo"), event="workflow_dispatch",
                status="completed", conclusion="success", created_at="2026-12-09T00:00:00Z",
                run_started_at="2026-12-09T01:00:00Z", updated_at="2026-12-09T01:30:00Z")


class StudyPublicationTests(unittest.TestCase):
    def setUp(self):
        self.payloads = {}
        self.downloads = []

    def artifact(self, run, base, ident, files=None, *, legacy=False, expired=False, created_at=None):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as stream:
            for filename, body in (files or {"proof.txt": base}).items():
                stream.writestr(filename, body)
        payload = archive.getvalue()
        self.payloads[ident] = payload
        return dict(id=ident, name=base if legacy else f"{base}-{run['run_attempt']}", expired=expired,
                    digest="sha256:" + hashlib.sha256(payload).hexdigest(),
                    created_at=created_at or "2026-12-09T01:10:00Z",
                    workflow_run=dict(id=run["id"], head_sha=run["head_sha"], head_branch="main", head_repository_id=9))

    def download(self, args, *, stdout, check):
        self.assertTrue(check)
        self.assertEqual(args[:2], ["gh", "api"])
        ident = int(args[2].split("/")[-2])
        self.downloads.append(ident)
        stdout.write(self.payloads[ident])

    def test_windows_manifest_paths_are_portable_for_the_following_current_guard(self):
        expected = dict(key="thermal-raw", metadata="thermal-raw/run-meta.json", source="thermal-raw/source",
                        selection="thermal-raw/artifact-selection.json")
        for workspace in (Path("/tmp/inputs"), PureWindowsPath("D:/a/_temp/upstream-source")):
            self.assertEqual(studies.source_record("thermal-raw", workspace), expected)

    def test_browser_receives_selected_attempt_even_when_another_archive_is_latest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);run=run_meta("coupled-thermal-field",123,2)
            record=studies.source_record("coupled-thermal-field",root)
            studies.dump(root/record["metadata"],run)
            manifest=dict(route="coupled-thermal-field",sources=[record])
            with patch.object(studies,"check_current",return_value=manifest), patch.object(studies.subprocess,"run") as command:
                studies.build("owner/repo",root,browser=True)
            self.assertEqual(command.call_args_list[-1].args[0][-3:],[str(root/"browser"),"123","2"])

    def test_all_catalog_routes_download_ids_and_record_exact_metadata_and_digest(self):
        for key in studies.SOURCES:
            if studies.SOURCES[key]["inputs"]:
                continue
            with self.subTest(key=key), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                run = run_meta(key, attempt=2)
                artifacts = [self.artifact(run, base, 100 + index) for index, (base, _) in enumerate(studies.artifact_plan(key, run))]
                with patch.object(wa, "fetch_run", return_value=run) as fetch, \
                        patch.object(wa, "list_artifacts", return_value=artifacts), \
                        patch.object(wa.subprocess, "run", side_effect=self.download):
                    item = studies.fetch_one("owner/repo", [key], root, event={"workflow_run": run})
                self.assertEqual(fetch.call_args_list[0].args, ("owner/repo", 123, 2))
                metadata = studies.read(root / item["metadata"])
                self.assertEqual(metadata, run)
                selection = studies.read(root / item["selection"])
                self.assertEqual(selection["run_attempt"], 2)
                self.assertEqual([entry["id"] for entry in selection["artifacts"]], [a["id"] for a in artifacts])
                self.assertEqual([entry["digest"] for entry in selection["artifacts"]], [a["digest"] for a in artifacts])

    def test_delayed_study_and_agrawal_events_skip_before_artifact_listing(self):
        for key in ("shell-connection", "agrawal", "triangle"):
            selected = run_meta(key)
            current = {**selected, "run_attempt": 2, "status": "in_progress", "conclusion": None}
            with self.subTest(key=key), tempfile.TemporaryDirectory() as temporary:
                with patch.object(wa, "fetch_run", side_effect=[selected, current]), \
                        patch.object(wa, "list_artifacts") as listing, \
                        patch.object(wa, "download_artifact") as download:
                    with self.assertRaises(wa.SupersededAttempt):
                        studies.fetch_one("owner/repo", [key], Path(temporary), event={"workflow_run": selected})
                listing.assert_not_called()
                download.assert_not_called()

    def test_matrix_cases_accept_archive_names_through_eighty_characters(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            names = ["0", "a" * 80, "four-angles-2"]
            for name in names:
                (folder / (name + ".json")).write_text("{}")
            self.assertEqual(studies.matrix_cases(folder), names)

    def test_invalid_matrix_name_stops_selection_after_inputs(self):
        run = run_meta("distributed-thermal")
        for name in ("Upper", "under_score", "x" * 81, "nested.name"):
            with self.subTest(name=name), patch.object(wa.subprocess, "run", side_effect=self.download):
                self.downloads.clear()
                inputs = self.artifact(run, "distributed-inputs", 100, {"valid.json": "{}", name + ".json": "{}"})
                with self.assertRaisesRegex(AssertionError, "Invalid source case"):
                    studies.requirements("owner/repo", ["distributed-thermal"])(run, [inputs])
                self.assertEqual(self.downloads, [100])

    def test_return_pilot_uses_original_artifact_ids_but_only_canonical_archive_names(self):
        key = "return-network-thermal"
        run = run_meta(key, attempt=2)
        # Include every real input, including the historical capital G.
        files = {p.name: p.read_bytes() for p in (ROOT / "femm/return_thermal_cases").glob("*.json")}
        available = [self.artifact(run, "return-thermal-inputs", 100, files)]
        for filename in sorted(files):
            for kind in ("raw", "final"):
                name = f"return-thermal-{kind}-{Path(filename).stem}"
                available.append(self.artifact(run, name, 100 + len(available)))
        for case in ("circular-open-middle", "angles-one-attachment", "circular-loaded-g"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                with patch.object(wa, "fetch_run", return_value=run), patch.object(wa, "list_artifacts", return_value=available), \
                        patch.object(wa.subprocess, "run", side_effect=self.download):
                    item = studies.fetch_one("owner/repo", [key], root, run_id=123, case=case)
                source = root / item["source"]
                original = "circular-loaded-G" if case == "circular-loaded-g" else case
                self.assertEqual((source / "inputs" / (case + ".json")).read_bytes(), files[original + ".json"])
                selected = studies.read(root / item["selection"])["artifacts"]
                self.assertEqual([a["name"] for a in selected[1:]],
                                 [f"return-thermal-{kind}-{original}-2" for kind in ("raw", "final")])
                for kind in ("raw", "final"):
                    self.assertTrue((source / (kind + "-" + case) / "proof.txt").is_file())
        # The unrequested loaded-G case remains part of the completeness check.
        with patch.object(wa.subprocess, "run", side_effect=self.download):
            required = studies.requirements("owner/repo", [key], case="angles-one-attachment")(run, available)
            self.assertIn("return-thermal-final-circular-loaded-G", required)

    def test_pilot_alias_does_not_accept_other_capitals_or_colliding_names(self):
        for key, cases in (("distributed-thermal", ["circular-loaded-G"]),
                           ("return-network-thermal", ["another-G"]),
                           ("return-network-thermal", ["circular-loaded-G", "circular-loaded-g"])):
            with self.subTest(key=key, cases=cases), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                for case in cases:
                    (folder / (case + ".json")).write_text("{}")
                if len(list(folder.glob("*.json"))) != len(cases):
                    continue  # A case-insensitive filesystem cannot represent this collision.
                with self.assertRaises(AssertionError):
                    studies.matrix_inputs(key, folder)

    def test_latest_distributed_source_requires_every_request_raw_and_final(self):
        newer = {**run_meta("distributed-thermal", 124), "created_at": "2026-12-09T00:01:00Z"}
        older = run_meta("distributed-thermal")
        all_artifacts = {}
        for run, offset in ((older, 100), (newer, 200)):
            available = [self.artifact(run, "distributed-inputs", offset, {"alpha.json": "{}", "beta.json": "{}"})]
            available += [self.artifact(run, f"distributed-{kind}-{case}", offset + index + 1)
                          for index, (case, kind) in enumerate((case, kind) for case in ("alpha", "beta") for kind in ("raw", "final"))]
            all_artifacts[run["id"]] = available
        # A successful partial rerun may have a long-lived input and only one
        # case. Never combine it with the preceding attempt's case artifacts.
        all_artifacts[124][-1]["expired"] = True
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "evidence"
            with patch.object(wa, "source_candidates", return_value=[newer, older]), \
                    patch.object(wa, "fetch_run", side_effect=lambda repo, ident, attempt=None: newer if ident == 124 else older), \
                    patch.object(wa, "list_artifacts", side_effect=lambda repo, ident, attempt=None: all_artifacts[ident]), \
                    patch.object(wa.subprocess, "run", side_effect=self.download):
                manifest = studies.fetch("distributed-thermal", "owner/repo", root)
            self.assertEqual(studies.read(root / manifest["sources"][0]["metadata"])["id"], 123)
            proof = studies.read(root / manifest["sources"][0]["selection"])
            self.assertEqual([entry["id"] for entry in proof["artifacts"]], [100, 101, 102, 103, 104])
            self.assertEqual(self.downloads, [200, 100, 100, 101, 102, 103, 104])

    def test_report_input_source_is_complete_but_downloads_only_requested_case(self):
        run = run_meta("shell-network-thermal")
        available = [self.artifact(run, "network-thermal-inputs", 100, {"first.json": "{}", "second.json": "{}"})]
        available += [self.artifact(run, f"network-thermal-{kind}-{case}", 101 + index)
                      for index, (case, kind) in enumerate((case, kind) for case in ("first", "second") for kind in ("raw", "final"))]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "evidence"
            with patch.object(wa, "fetch_run", return_value=run), patch.object(wa, "list_artifacts", return_value=available), \
                    patch.object(wa.subprocess, "run", side_effect=self.download):
                studies.fetch("shell-network-thermal", "owner/repo", root, source_run="123", case="second")
            self.assertFalse((root / "shell-network-thermal/source/raw-first").exists())
            self.assertTrue((root / "shell-network-thermal/source/raw-second/proof.txt").exists())
            self.assertEqual(self.downloads, [100, 100, 103, 104])

    def test_report_search_skips_complete_run_without_the_requested_case(self):
        older = run_meta("return-network-thermal", 123)
        newer = {**run_meta("return-network-thermal", 124), "created_at": "2026-12-09T00:01:00Z"}
        all_artifacts = {}
        for run, case, offset in ((older, "baseline", 100), (newer, "user", 200)):
            all_artifacts[run["id"]] = [
                self.artifact(run, "return-thermal-inputs", offset, {case + ".json": "{}"}),
                self.artifact(run, "return-thermal-raw-" + case, offset + 1),
                self.artifact(run, "return-thermal-final-" + case, offset + 2)]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "evidence"
            with patch.object(wa, "source_candidates", return_value=[newer, older]), \
                    patch.object(wa, "fetch_run", side_effect=lambda repo, ident, attempt=None: newer if ident == 124 else older), \
                    patch.object(wa, "list_artifacts", side_effect=lambda repo, ident, attempt=None: all_artifacts[ident]), \
                    patch.object(wa.subprocess, "run", side_effect=self.download):
                manifest = studies.fetch("return-network-thermal", "owner/repo", root, case="baseline")
            self.assertEqual(studies.read(root / manifest["sources"][0]["metadata"])["id"], 123)
            self.assertEqual(self.downloads, [200, 100, 100, 101, 102])

    def test_matrix_pin_records_all_ids_without_claiming_to_verify_undownloaded_zips(self):
        run = run_meta("thermal-raw", attempt=2)
        available = [self.artifact(run, base, 100 + index) for index, (base, _) in enumerate(studies.artifact_plan("thermal-raw", run))]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "pin"
            with patch.object(wa, "fetch_run", return_value=run), patch.object(wa, "list_artifacts", return_value=available), \
                    patch.object(wa, "download_artifact") as download:
                studies.pin("thermal-raw", "owner/repo", root, source_run="123", source_attempt=2)
            download.assert_not_called()
            self.assertEqual(studies.read(root / "run-meta.json"), run)
            records = studies.read(root / "artifact-selection.json")["artifacts"]
            self.assertEqual(len(records), 5)
            self.assertTrue(all(record["zip_verified"] is False for record in records))
            self.assertFalse((root / "publication.json").exists())

    def test_chained_cooling_is_allowed_but_other_study_event_types_remain_restricted(self):
        for key in ("cooling", "shell-connection"):
            run = {**run_meta(key), "event": "workflow_run"}
            workflows = {studies.SOURCES[key]["filename"]: run["name"]}
            if key == "cooling":
                wa.check_source(run, "owner/repo", workflows)
                self.assertTrue(wa.latest_attempt(run, run, "owner/repo"))
            else:
                with self.assertRaises(AssertionError):
                    wa.check_source(run, "owner/repo", workflows)

    def test_thermal_comparison_pins_event_kind_and_checks_all_three_sources(self):
        runs = {key: run_meta(key, 123 + index, 2) for index, key in enumerate(("triangle", "cooling", "exterior"))}
        artifact_sets = {run["id"]: [self.artifact(run, base, run["id"] * 100 + index)
                                    for index, (base, _) in enumerate(studies.artifact_plan(key, run))]
                         for key, run in runs.items()}
        calls = []

        def candidates(repo, workflows, *, event=None, run_id=None, attempt=None):
            key = next(key for key in runs if studies.SOURCES[key]["filename"] in workflows)
            calls.append((key, event, run_id))
            return [runs[key]]

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "evidence"
            event = {"workflow_run": runs["cooling"]}
            with patch.object(wa, "source_candidates", side_effect=candidates), \
                    patch.object(wa, "fetch_run", side_effect=lambda repo, ident, attempt=None: next(run for run in runs.values() if run["id"] == ident)), \
                    patch.object(wa, "list_artifacts", side_effect=lambda repo, ident, attempt=None: artifact_sets[ident]), \
                    patch.object(wa.subprocess, "run", side_effect=self.download):
                studies.fetch("thermal-comparison", "owner/repo", root, event=event)
            self.assertEqual(calls, [("triangle", None, None), ("cooling", event, None), ("exterior", None, None)])
            self.assertTrue((root / "source/triangle-meta.json").is_file())
            self.assertTrue((root / "source/exterior-radiation-summary/proof.txt").is_file())
            with patch.object(wa, "require_current") as current:
                studies.check_current("owner/repo", root)
            self.assertEqual([call.args[0]["id"] for call in current.call_args_list], [123, 124, 125])

    def test_missing_digest_or_ambiguous_legacy_records_do_not_fall_back_to_older_source(self):
        run = run_meta()
        artifact = self.artifact(run, "shell-connection-report", 100, legacy=True)
        for rows in ([{**artifact, "digest": ""}], [artifact, {**artifact, "id": 101}]):
            with self.subTest(rows=rows), patch.object(wa, "source_candidates", return_value=[run]), \
                    patch.object(wa, "fetch_run", return_value=run), patch.object(wa, "list_artifacts", return_value=rows):
                with self.assertRaises(AssertionError):
                    studies.select("owner/repo", ["shell-connection"])

    def test_new_attempt_during_download_cannot_become_ready_or_build(self):
        run = run_meta()
        current = {**run, "run_attempt": 2, "status": "in_progress", "conclusion": None}
        artifact = self.artifact(run, "shell-connection-report", 100)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "evidence"
            with patch.object(wa, "fetch_run", side_effect=[run, run, run, current]), \
                    patch.object(wa, "list_artifacts", return_value=[artifact]), \
                    patch.object(wa.subprocess, "run", side_effect=self.download), patch.object(wa, "output") as output:
                with self.assertRaises(wa.SupersededAttempt):
                    studies.fetch("shell-connection", "owner/repo", root, source_run="123")
            self.assertFalse((root / "publication.json").exists())
            output.assert_not_called()

    def test_dynamic_upstream_metadata_keeps_committed_numeric_checks(self):
        import cooling_sensitivity_study as cooling
        import coupled_thermal_field_study as coupled
        import segmented_return_study as segmented
        run = run_meta("coupled-thermal-field", 999, 3)
        provenance = studies.upstream_provenance(run, "owner/repo", "coupled-thermal-field")
        row = studies.read(ROOT / "studies/coupled-thermal-field/run-47354845145.json")
        old = studies.read(ROOT / "studies/thermal-comparison/comparison.json")["cooling"]["cases"][0]
        current = copy.deepcopy(old)
        current.update(source_run_id=999, source_run_attempt=3, source_commit_sha=run["head_sha"],
                       source_provenance=provenance,
                       source_result=next(case for case in row["cases"] if case["case"] == old["base_case"]))
        self.assertEqual(cooling.verify(current), current)
        changed = copy.deepcopy(current)
        changed["source_provenance"]["run_url"] = "https://github.com/owner/repo/actions/runs/999/attempts/2"
        with self.assertRaises(AssertionError):
            cooling.verify(changed)
        changed = copy.deepcopy(current)
        changed["cases"][0]["regions"][0]["loss_W_per_m"] *= 2
        with self.assertRaises(AssertionError):
            cooling.verify(changed)
        # A fresh initial RAW field has its own source. The committed thermal
        # baseline is still retained and checked independently.
        result = copy.deepcopy(row["cases"][0])
        initial = run_meta("thermal-raw", 1000, 2)
        result.update(initial_source_provenance=studies.upstream_provenance(initial, "owner/repo", "thermal-raw"),
                      initial_source_result={"job": coupled.job_for(result["shape"], result["mode"])})
        self.assertEqual(coupled.verify_result(result), result)
        result["base_run_id"] += 1
        with self.assertRaises(AssertionError):
            coupled.verify_result(result)
        original = studies.read(segmented.BASE_PATH)
        model = original["model"]
        old_job = segmented.job_for(model, "ends_only", 0)
        new_job = segmented.job_for(model, "ends_only", 0, 1001, 4)
        expected = copy.deepcopy(old_job)
        expected["shell_connection"].update(source_run_id=1001, source_run_attempt=4)
        self.assertEqual(new_job, expected)


class StudyWorkflowStructureTests(unittest.TestCase):
    def test_manual_agrawal_replay_and_optional_resume_keep_source_attempt_guards(self):
        agrawal = (ROOT / ".github/workflows/publish-agrawal.yml").read_text()
        self.assertIn("  workflow_dispatch:\n", agrawal)
        self.assertIn("source_run: ${{ inputs.run_id || '' }}", agrawal)
        self.assertNotIn("  push:\n", agrawal)
        self.assertIn("github.event.workflow_run.event == 'workflow_dispatch'", agrawal)
        external = (ROOT / ".github/workflows/external-field-study.yml").read_text()
        self.assertIn("study_publication.py pin --route external-resume", external)
        self.assertIn("ready: ${{ !inputs.resume_run_id || steps.resume.outputs.ready == 'true' }}", external)
        self.assertIn("RESUME_ATTEMPT: ${{ needs.preflight.outputs.resume_attempt }}", external)
        self.assertIn('--source-attempt "$env:RESUME_ATTEMPT"', external)
        self.assertIn("name: resume-source-selection-${{ github.run_attempt }}", external)
        self.assertNotIn("name: external-resume-source-selection", external)

    def test_every_legacy_study_publisher_uses_shared_current_guard(self):
        wrappers = ["shell-connection-study", "shell-length-study", "shell-unequal-study", "shell-intermediate-study",
                    "metallic-return-study", "segmented-return-study", "distributed-thermal", "thermal-field-study",
                    "coupled-thermal-field-study", "field-studies", "force-study", "thermal-comparison", "agrawal"]
        for suffix in wrappers:
            text = (ROOT / ".github/workflows" / ("publish-" + suffix + ".yml")).read_text()
            with self.subTest(suffix=suffix):
                self.assertIn("uses: ./.github/workflows/publish-study-archive.yml", text)
                self.assertNotIn("gh run download", text)
                self.assertNotRegex(text, r"\b[0-9]{10,}\b")
        shared = (ROOT / ".github/workflows/publish-study-archive.yml").read_text()
        retry = shared[shared.index("for retry in"):shared.index("if git push")]
        self.assertIn("git reset --hard origin/main", retry)
        self.assertEqual(retry.count("study_publication.py check-current"), 2)
        self.assertIn("study_publication.py build --browser", retry)
        self.assertIn('if [ "$status" = 3 ]; then exit 0; fi', retry)
        self.assertIn("${{ runner.temp }}/study-source/**/artifact-selection.json", shared)

    def test_producer_uploads_and_same_run_downloads_include_attempt(self):
        filenames = {spec["filename"] for spec in studies.SOURCES.values()}
        for filename in filenames:
            text = (ROOT / ".github/workflows" / filename).read_text()
            for step in re.split(r"\n      - ", text):
                if "actions/upload-artifact@" not in step and "actions/download-artifact@" not in step:
                    continue
                matches = re.findall(r"^          (?:name|pattern): (.+)$", step, re.MULTILINE)
                with self.subTest(filename=filename, matches=matches):
                    self.assertTrue(matches)
                    self.assertTrue(all("github.run_attempt" in value for value in matches))


if __name__ == "__main__":
    unittest.main()
