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
        old = self.run_meta(name=w.SMOKE)
        new = {**self.run_meta(name=w.SMOKE), 'id': 124}
        old_artifacts = [self.artifact('cli-' + mode, 100 + i) for i, mode in enumerate(w.MODES[:6])]
        new_artifacts = [self.artifact('cli-' + mode, 200 + i) for i, mode in enumerate(w.MODES)]
        for item in new_artifacts:
            item['workflow_run']['id'] = 124
        with patch.object(w, 'api_json', return_value={'workflow_runs': [old, new]}), \
                patch.object(w, 'fetch_run', side_effect=lambda repo, ident, attempt=None: old if ident == 123 else new), \
                patch.object(w, 'list_artifacts', side_effect=[old_artifacts, new_artifacts]):
            run, selected = w.smoke_source('owner/repo', w.MODES)
        self.assertEqual(run['id'], 124)
        self.assertEqual(len(selected), 8)
        with patch.object(w, 'fetch_run', return_value=old), patch.object(w, 'list_artifacts', return_value=old_artifacts):
            with self.assertRaisesRegex(AssertionError, 'lacks required'):
                w.smoke_source('owner/repo', w.MODES, run_id=123)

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
                    patch.object(w, 'download_artifact', side_effect=downloaded):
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
                    patch.object(w, 'download_artifact', side_effect=downloaded), \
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


if __name__ == '__main__':
    unittest.main()
