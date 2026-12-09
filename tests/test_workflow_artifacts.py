import copy
import hashlib
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import workflow_artifacts as w
import prepare_smoke_replay as replay


class WorkflowArtifactTests(unittest.TestCase):
    def run_meta(self, attempt=1, name=w.UNIFIED):
        return dict(id=123, run_attempt=attempt, head_sha="a" * 40, name=name,
                    status="completed", conclusion="success", event="workflow_dispatch",
                    created_at="2026-12-09T00:50:00Z", run_started_at="2026-12-09T00:50:00Z",
                    updated_at="2026-12-09T01:10:00Z",
                    head_branch="main", head_repository=dict(id=9, full_name="owner/repo"))

    def artifact(self, name="ipb-raw-1", ident=100, digest=None):
        return dict(id=ident, name=name, expired=False,
                    digest=digest or "sha256:" + "b" * 64, created_at="2026-12-09T01:00:00Z",
                    workflow_run=dict(id=123, head_sha="a" * 40, head_branch="main", head_repository_id=9))

    def test_exact_attempt_name_selects_old_record_even_with_newer_attempt_present(self):
        old = self.artifact()
        new = self.artifact("ipb-raw-2", 101)
        selected = w.select_artifact(self.run_meta(), "owner/repo", [new, old], "ipb-raw-1")
        self.assertEqual(selected["id"], 100)

    def test_selection_rejects_ambiguous_missing_expired_or_mismatched_source(self):
        source = self.run_meta()
        cases = [[], [self.artifact(), self.artifact(ident=102)]]
        for key, value in (("expired", True), ("digest", ""), ("id", True)):
            bad = self.artifact()
            bad[key] = value
            cases.append([bad])
        for key, value in (("id", 124), ("head_sha", "c" * 40), ("head_branch", "feature"), ("head_repository_id", 10)):
            bad = self.artifact()
            bad["workflow_run"][key] = value
            cases.append([bad])
        for artifacts in cases:
            with self.subTest(artifacts=artifacts), self.assertRaises(AssertionError):
                w.select_artifact(source, "owner/repo", artifacts, "ipb-raw-1")

    def test_latest_only_publication_rejects_delayed_attempt_before_new_attempt_finishes(self):
        selected = self.run_meta()
        self.assertTrue(w.still_current(selected, copy.deepcopy(selected), "owner/repo"))
        for status in ("queued", "in_progress", "completed"):
            current = self.run_meta(2)
            current.update(status=status, conclusion=None if status != "completed" else "failure")
            self.assertFalse(w.still_current(selected, current, "owner/repo"))

    def test_latest_and_manual_sources_use_exact_attempt_interval_not_broad_listing_dates(self):
        for explicit in (False, True):
            listed = self.run_meta(2, "Study calculation")
            exact = {**listed, "run_started_at": "2026-12-09T02:00:00Z", "updated_at": "2026-12-09T02:20:00Z"}
            old_artifact = self.artifact("study-report")
            # This artifact is within the run listing's broad interval, but
            # was created before attempt 2. A partial rerun must not adopt it.
            with self.subTest(explicit=explicit), \
                    patch.object(w, "api_json", return_value={"workflow_runs": [listed]}), \
                    patch.object(w, "fetch_run", side_effect=lambda repo, ident, attempt=None: exact if attempt else listed) as fetch, \
                    patch.object(w, "list_artifacts", return_value=[old_artifact]):
                with self.assertRaises(w.ArtifactUnavailable):
                    w.select_source("owner/repo", {"study.yml": "Study calculation"},
                                    run_id=123 if explicit else None, required_artifacts=["study-report"])
                self.assertIn((("owner/repo", 123, 2), {}), [(call.args, call.kwargs) for call in fetch.call_args_list])

    def test_smoke_source_also_pins_the_exact_attempt_before_legacy_fallback(self):
        listed = self.run_meta(2, w.SMOKE)
        exact = {**listed, "run_started_at": "2026-12-09T02:00:00Z", "updated_at": "2026-12-09T02:20:00Z"}
        with patch.object(w, "api_json", return_value={"workflow_runs": [listed]}), \
                patch.object(w, "fetch_run", side_effect=lambda repo, ident, attempt=None: exact if attempt else listed) as fetch, \
                patch.object(w, "list_artifacts", return_value=[self.artifact("cli-harmonic")]):
            with self.assertRaisesRegex(AssertionError, "No successful smoke"):
                w.smoke_source("owner/repo", ["harmonic"])
        self.assertEqual(fetch.call_args_list[0].args, ("owner/repo", 123, 2))

    def test_exact_attempt_must_agree_with_candidate_identity(self):
        candidate = self.run_meta(2)
        for changed in ({"id": 124}, {"run_attempt": 3}, {"head_sha": "c" * 40}, {"event": "push"}):
            with self.subTest(changed=changed), patch.object(w, "fetch_run", return_value={**candidate, **changed}):
                with self.assertRaisesRegex(AssertionError, "disagrees"):
                    w.exact_attempt(candidate, "owner/repo")

    def test_current_guard_rejects_invalid_identity_and_unsuccessful_same_attempt(self):
        for change in ({"id": 124}, {"head_sha": "b" * 40}, {"head_branch": "feature"},
                       {"run_attempt": 0}, {"status": "in_progress"}, {"conclusion": "failure"},
                       {"event": "push"}):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                w.still_current(self.run_meta(), {**self.run_meta(), **change}, "owner/repo")
        with self.assertRaises(AssertionError):
            w.still_current(self.run_meta(2), self.run_meta(1), "owner/repo")

    def make_zip(self, root, rows):
        archive = root / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            for path, body in rows:
                zipped.writestr(path, body)
        return archive, "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()

    def test_exact_zip_digest_and_safe_extraction_preserve_payload_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive, digest = self.make_zip(root, [("calculation/manifest.json", b'{"status":"verified"}\n'),
                                                   ("input.json", b'{"x":1}\n')])
            w.extract_checked(archive, root / "out", digest)
            self.assertEqual((root / "out/input.json").read_bytes(), b'{"x":1}\n')
            with self.assertRaises(AssertionError):
                w.extract_checked(archive, root / "out", digest)
            archive.write_bytes(archive.read_bytes() + b"altered")
            with self.assertRaisesRegex(AssertionError, "digest mismatch"):
                w.extract_checked(archive, root / "other", digest)
            self.assertFalse((root / "other").exists())

    def test_zip_paths_links_and_duplicates_cannot_escape_or_alias_destination(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for rows in ([('../outside', 'bad')], [('/outside', 'bad')], [('x\\y', 'bad')],
                     [('x/../y', 'bad')], [(link, '../outside')], [('x', 'one'), ('x', 'two')]):
            with self.subTest(rows=rows), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                archive, digest = self.make_zip(root, rows)
                with self.assertRaises(AssertionError):
                    w.extract_checked(archive, root / "out", digest)
                self.assertFalse((root / "out").exists())

    def test_download_uses_selected_id_and_checks_server_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive, digest = self.make_zip(root, [('input.json', 'actual payload')])
            payload = archive.read_bytes()
            selected = self.artifact(digest=digest)
            calls = []
            def command(args, *, stdout, check):
                calls.append(args)
                self.assertTrue(check)
                stdout.write(payload)
            with patch.object(w.subprocess, 'run', side_effect=command):
                record = w.download_artifact(self.run_meta(), 'owner/repo',
                                             [self.artifact('ipb-raw-2', 101), selected], 'ipb-raw-1', root / 'out')
            self.assertEqual(calls, [['gh', 'api', 'repos/owner/repo/actions/artifacts/100/zip']])
            self.assertEqual(record['id'], 100)
            self.assertEqual((root / 'out/input.json').read_text(), 'actual payload')

    def test_superseded_unified_source_is_not_downloaded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(w, 'fetch_run', side_effect=[self.run_meta(1), self.run_meta(2)]), \
                    patch.object(w, 'list_artifacts') as listing, patch.object(w, 'download_artifact') as download:
                self.assertFalse(w.fetch_unified('owner/repo', 123, 1, root / 'run.json', root / 'bundle', root / 'proof'))
                listing.assert_not_called()
                download.assert_not_called()

    def test_smoke_selects_complete_source_instead_of_claiming_six_modes_are_eight(self):
        old = {**self.run_meta(name=w.SMOKE), 'id': 124}
        new = self.run_meta(name=w.SMOKE)
        old_artifacts = [self.artifact('cli-' + mode, 100 + i) for i, mode in enumerate(w.MODES[:6])]
        new_artifacts = [self.artifact('cli-' + mode, 200 + i) for i, mode in enumerate(w.MODES)]
        for item in old_artifacts:
            item['workflow_run']['id'] = 124
        with patch.object(w, 'api_json', return_value={'workflow_runs': [old, new]}), \
                patch.object(w, 'fetch_run', side_effect=lambda repo, ident, attempt=None: old if ident == 124 else new), \
                patch.object(w, 'list_artifacts', side_effect=[old_artifacts, new_artifacts]):
            run, selected = w.smoke_source('owner/repo', w.MODES)
        self.assertEqual(run['id'], 123)
        self.assertEqual(len(selected), 8)
        with patch.object(w, 'fetch_run', return_value=old), patch.object(w, 'list_artifacts', return_value=old_artifacts):
            with self.assertRaisesRegex(AssertionError, 'lacks required'):
                w.smoke_source('owner/repo', w.MODES, run_id=124)

    def test_workflow_run_source_pins_event_attempt_and_sha(self):
        event = {'workflow_run': self.run_meta(2, w.SMOKE)}
        available = [self.artifact('cli-' + mode, 200 + i) for i, mode in enumerate(w.MODES)]
        with patch.object(w, 'fetch_run', return_value=event['workflow_run']) as fetch, \
                patch.object(w, 'list_artifacts', return_value=available):
            selected, _ = w.smoke_source('owner/repo', w.MODES, event=event)
        self.assertEqual(fetch.call_args_list[0].args, ('owner/repo', 123, 2))
        self.assertEqual(fetch.call_args_list[1].args, ('owner/repo', 123))
        self.assertEqual(selected['run_attempt'], 2)
        bad = {**event['workflow_run'], 'head_sha': 'b' * 40}
        with patch.object(w, 'fetch_run', return_value=bad):
            with self.assertRaises(AssertionError):
                w.smoke_source('owner/repo', w.MODES, event=event)

    def test_replay_rejects_envelope_from_another_commit_before_building_archive(self):
        run = self.run_meta(name=w.SMOKE)
        def downloaded(run, repo, available, name, destination):
            destination.mkdir()
            manifest = dict(schema='ipb-calculation-envelope-v1', status='verified',
                            kind=replay.KINDS[name.removeprefix('cli-')],
                            source_version={'repository_commit_sha': 'b' * 40})
            (destination / 'manifest.json').write_text(json.dumps(manifest))
            return {'id': 1}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(w, 'smoke_source', return_value=(run, [])), \
                    patch.object(w, 'download_attempt_artifact', side_effect=downloaded):
                with self.assertRaises(AssertionError):
                    replay.prepare('owner/repo', root / 'cases', root / 'meta.json', thermal_only=True)

    def test_smoke_rerun_during_download_is_rejected_before_archive_generation(self):
        run = self.run_meta(name=w.SMOKE)
        newer = self.run_meta(2, w.SMOKE)
        newer.update(status='in_progress', conclusion=None)
        def downloaded(run, repo, available, name, destination):
            destination.mkdir()
            manifest = dict(schema='ipb-calculation-envelope-v1', status='verified',
                            kind=replay.KINDS[name.removeprefix('cli-')],
                            source_version={'repository_commit_sha': run['head_sha']})
            (destination / 'manifest.json').write_text(json.dumps(manifest))
            return {'id': 1}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(w, 'smoke_source', return_value=(run, [])), \
                    patch.object(w, 'download_attempt_artifact', side_effect=downloaded), \
                    patch.object(w, 'fetch_run', return_value=newer):
                with self.assertRaises(w.SupersededAttempt):
                    replay.prepare('owner/repo', root / 'cases', root / 'meta.json',
                                   thermal_only=True, archive=root / 'archive')
            self.assertFalse((root / 'archive').exists())
            self.assertFalse((root / 'meta.json').exists())

    def test_delayed_smoke_event_cannot_select_aliases_overwritten_by_new_attempt(self):
        event = {'workflow_run': self.run_meta(1, w.SMOKE)}
        with patch.object(w, 'fetch_run', side_effect=[event['workflow_run'], self.run_meta(2, w.SMOKE)]), \
                patch.object(w, 'list_artifacts') as listing:
            with self.assertRaises(w.SupersededAttempt):
                w.smoke_source('owner/repo', w.MODES, event=event)
            listing.assert_not_called()

    def test_generic_source_preserves_event_attempt_for_any_trusted_workflow(self):
        selected = self.run_meta(1, "Network calculation")
        workflows = {"network.yml": "Network calculation"}
        for status in ("queued", "in_progress", "completed"):
            current = {**selected, "run_attempt": 2, "status": status,
                       "conclusion": "failure" if status == "completed" else None}
            with self.subTest(status=status), \
                    patch.object(w, "fetch_run", side_effect=[selected, current]) as fetch, \
                    patch.object(w, "list_artifacts") as listing:
                with self.assertRaises(w.SupersededAttempt):
                    w.select_source("owner/repo", workflows, event={"workflow_run": selected},
                                    required_artifacts=("network-inputs",))
                self.assertEqual(fetch.call_args_list[0].args, ("owner/repo", 123, 1))
                listing.assert_not_called()

    def test_latest_source_searches_both_workflows_and_skips_expired_results(self):
        older = self.run_meta(1, "Shell network")
        newer = {**self.run_meta(1, "Return network"), "id": 124,
                 "created_at": "2026-12-09T00:55:00Z"}
        latest = {**newer, "id": 125, "created_at": "2026-12-09T01:00:00Z"}
        old_artifact = self.artifact("network-inputs-1")
        new_artifact = self.artifact("network-inputs-1", 101)
        new_artifact["workflow_run"]["id"] = 124
        new_artifact["expired"] = True
        latest_artifact = self.artifact("network-inputs-1", 102)
        latest_artifact["workflow_run"]["id"] = 125
        latest_artifact["expired"] = True
        runs = {123: older, 124: newer, 125: latest}
        with patch.object(w, "api_json", side_effect=[{"workflow_runs": [older]}, {"workflow_runs": [newer, latest]}]) as listing, \
                patch.object(w, "fetch_run", side_effect=lambda repo, ident, attempt=None: runs[ident]), \
                patch.object(w, "list_artifacts", side_effect=[[latest_artifact], [new_artifact], [old_artifact]]):
            selected = w.select_source("owner/repo", {"shell.yml": "Shell network", "return.yml": "Return network"},
                                       required_artifacts=("network-inputs",))
        self.assertEqual(selected["id"], 123)
        self.assertIn("actions/workflows/shell.yml/runs?branch=main&status=success", listing.call_args_list[0].args[1])
        self.assertIn("actions/workflows/return.yml/runs?branch=main&status=success", listing.call_args_list[1].args[1])

    def test_source_allowlist_rejects_wrong_workflow_file(self):
        run = {**self.run_meta(name="Network calculation"), "path": ".github/workflows/untrusted.yml"}
        with patch.object(w, "fetch_run", return_value=run):
            with self.assertRaisesRegex(AssertionError, "workflow file"):
                w.select_source("owner/repo", {"network.yml": "Network calculation"}, run_id=123)

    def test_new_attempt_name_wins_over_legacy_alias_and_other_generations(self):
        run = self.run_meta(2, w.SMOKE)
        artifacts = [self.artifact("cli-network-1", 100), self.artifact("cli-network", 101),
                     self.artifact("cli-network-2", 102), self.artifact("cli-network-3", 103)]
        self.assertEqual(w.select_attempt_artifact(run, "owner/repo", artifacts, "cli-network")["id"], 102)
        artifacts[2]["expired"] = True
        with self.assertRaisesRegex(w.ArtifactUnavailable, "expired"):
            w.select_attempt_artifact(run, "owner/repo", artifacts, "cli-network")

    def test_legacy_fallback_filters_duplicate_aliases_by_exact_attempt_interval(self):
        selected = {**self.run_meta(3), "run_started_at": "2026-12-09T02:53:40Z",
                    "updated_at": "2026-12-09T02:54:48Z"}
        previous = self.artifact("ipb-raw", 100)
        same = {**self.artifact("ipb-raw", 101), "created_at": "2026-12-09T02:54:44Z"}
        later = {**self.artifact("ipb-raw", 102), "created_at": "2026-12-09T03:54:44Z"}
        self.assertEqual(w.select_attempt_artifact(selected, "owner/repo", [later, previous, same], "ipb-raw")["id"], 101)
        self.assertEqual(w.select_attempt_artifact(self.run_meta(), "owner/repo", [later, previous], "ipb-raw")["id"], 100)
        with self.assertRaisesRegex(w.ArtifactUnavailable, "belongs to attempt"):
            w.select_attempt_artifact(selected, "owner/repo", [previous, later], "ipb-raw")

    def test_legacy_fallback_rejects_missing_times_boundary_ambiguity_and_duplicate_ids(self):
        run = self.run_meta(2)
        legacy = self.artifact("ipb-raw")
        for field in ("run_started_at", "updated_at"):
            incomplete = {key: value for key, value in run.items() if key != field}
            with self.subTest(field=field), self.assertRaisesRegex(AssertionError, "timestamp"):
                w.select_attempt_artifact(incomplete, "owner/repo", [legacy], "ipb-raw")
        boundary = {**legacy, "created_at": run["run_started_at"]}
        with self.assertRaisesRegex(w.ArtifactUnavailable, "belongs to attempt"):
            w.select_attempt_artifact(run, "owner/repo", [boundary], "ipb-raw")
        with self.assertRaisesRegex(AssertionError, "Ambiguous"):
            w.select_attempt_artifact(run, "owner/repo", [legacy, {**legacy, "id": 101}], "ipb-raw")

    def test_modern_partial_smoke_rerun_cannot_mix_older_modes(self):
        run = {**self.run_meta(2, w.SMOKE), "run_started_at": "2026-12-09T02:00:00Z",
               "updated_at": "2026-12-09T02:10:00Z"}
        artifacts = [self.artifact("cli-" + mode + "-1", 100 + i) for i, mode in enumerate(w.MODES)]
        artifacts += [self.artifact("cli-harmonic-2", 200), self.artifact("cli-fault", 201)]
        with patch.object(w, "fetch_run", return_value=run), patch.object(w, "list_artifacts", return_value=artifacts):
            with self.assertRaisesRegex(w.ArtifactUnavailable, "re-run all jobs"):
                w.smoke_source("owner/repo", w.MODES, run_id=123)

    def test_unified_legacy_artifacts_are_downloaded_by_id_and_guarded_after_download(self):
        run = self.run_meta()
        available = [self.artifact("ipb-raw", 100), self.artifact("ipb-verified", 101)]
        newer = {**self.run_meta(2), "status": "in_progress", "conclusion": None}
        for current, expected in ((run, True), (newer, False)):
            with self.subTest(current=current["run_attempt"]), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                def downloaded(run, repo, selected, name, dest):
                    self.assertEqual(len(selected), 1)
                    return {key: selected[0][key] for key in ("id", "name", "digest", "created_at")}
                with patch.object(w, "fetch_run", side_effect=[run, run, current]), \
                        patch.object(w, "list_artifacts", return_value=available), \
                        patch.object(w, "download_artifact", side_effect=downloaded) as downloaded_call:
                    self.assertEqual(w.fetch_unified("owner/repo", 123, 1, root / "meta.json", root / "bundle", root / "proof"), expected)
                self.assertEqual([call.args[2][0]["id"] for call in downloaded_call.call_args_list], [100, 101])
                selection = json.loads((root / "artifact-selection.json").read_text())
                self.assertEqual(selection["run_attempt"], 1)
                self.assertEqual([a["run_attempt"] for a in selection["artifacts"]], [1, 1])


if __name__ == '__main__':
    unittest.main()
