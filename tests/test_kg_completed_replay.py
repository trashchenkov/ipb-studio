"""Exercise the completed-run verifier with local ZIPs and simulated field calculations."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_kg_directional_transfer as fixture


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),
                     "Dedicated KG dependencies")
class CompletedReplayTests(unittest.TestCase):
    def setUp(self):
        import kg_completed_replay as replay
        self.module = replay
        f = self.fixture = fixture.DirectionalTransferTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.run["event"] = "workflow_dispatch"
        self.env = dict(f.env, SOURCE_SHA=f.run["head_sha"])
        self.out = f.root.parent / "verified"
        f.summary.update(all_grids_confirmed=False, full_validation_passed=False, effects={})
        self.archives = {}
        for level in ("radial", "angular"):
            self.checkpoint(level)
        self.downloaded = []
        f.download_mock.side_effect = self.download
        self.compare = self.mock(replay.comparison, "compare", self.compute)
        self.summary = self.mock(replay.comparison, "verify_summary")
        self.restart = self.mock(replay.restart, "verify", self.diagnostics)
        self.fields = self.mock(replay.fields, "summarize", self.diagnostics)
        self.logs = self.mock(replay.logs, "summarize", self.diagnostics)

    def mock(self, module, method, effect=None):
        mock = patch.object(module, method, side_effect=effect, return_value=None)
        self.addCleanup(mock.stop)
        return mock.start()

    def checkpoint(self, level, unsafe=False):
        f = self.fixture
        row = f.summary["rows"][level]
        row.update(state="running", complete=False)
        payload = dict(level=level, **row)
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("checkpoint.json", json.dumps(dict(result=payload)))
            archive.writestr("../escape" if unsafe else "constant/private-field", level)
        raw = data.getvalue()
        item = f.inventory[3 if level == "radial" else 2]
        self.archives[item["id"]] = raw
        info = dict(digest="sha256:" + hashlib.sha256(raw).hexdigest(), size_in_bytes=len(raw))
        item.update(info)
        f.receipts[level]["artifact"].update(info)
        f.package()

    def download(self, command, *, stdout, check):
        identifier = int(command[-1].split("/")[-2])
        self.downloaded.append(identifier)
        if identifier == 5:
            return self.fixture.download(command, stdout=stdout, check=check)
        self.assertEqual(command, ["gh", "api", f"repos/trashchenkov/ipb-studio/actions/artifacts/{identifier}/zip"])
        self.assertTrue(check)
        stdout.write(self.archives[identifier])

    def compute(self, radial, angular, out):
        for case, level in ((radial, "radial"), (angular, "angular")):
            self.assertEqual((case / "constant/private-field").read_text(), level)
        result = copy.deepcopy(self.fixture.summary)
        out.mkdir(parents=True)
        (out / "REPORT.md").write_text("Replayed comparison")
        (out / "result.json").write_text(json.dumps(result))
        return result

    def diagnostics(self, case):
        check = json.loads((case / "checkpoint.json").read_bytes())["result"]
        end = check["end_freefall"]
        return dict(end_freefall=end, saved_times=end // 10, steps=end,
                    full_history={"samples": end}, snapshots=[dict(time_freefall=i) for i in range(10, end+1, 10)])

    def test_success_saves_only_recomputed_results_and_diagnostics(self):
        self.assertIs(self.module.replay(self.out, self.env), True)
        self.assertCountEqual(self.downloaded, [5, 4, 3])
        self.compare.assert_called_once()
        self.summary.assert_called()
        for check in (self.restart, self.fields, self.logs):
            self.assertCountEqual([call.args[0] for call in check.call_args_list], self.compare.call_args.args[:2])
        self.assertEqual(json.loads((self.out / "result.json").read_bytes()), self.fixture.summary)
        self.assertIn("Replayed comparison", (self.out / "REPORT.md").read_text())
        origin = json.loads((self.out / "provenance.json").read_bytes())
        self.assertTrue(origin["source_url"].endswith("/runs/64/attempts/2"))
        self.assertTrue(origin["replay_url"].endswith("/runs/88/attempts/3"))
        self.assertEqual(origin["comparison"]["digest"], self.fixture.comparison["digest"])
        self.assertIs(origin["zip_digests_verified"], True)
        self.assertIs(origin["solver_executed"], False)
        diagnostics = json.loads((self.out / "diagnostics.json").read_bytes())
        for level, receipt in self.fixture.receipts.items():
            self.assertEqual(origin["checkpoints"][level]["digest"], receipt["artifact"]["digest"])
            self.assertEqual(set(diagnostics[level]), {"restart", "fields", "logs"})
            for item in diagnostics[level].values():
                self.assertEqual(item["end_freefall"], receipt["end_freefall"])
        self.assertFalse(list(self.out.rglob("private-field")))
        self.assertFalse(list(self.out.rglob("checkpoint.json")))

    def test_stale_before_download_and_after_replay_leave_no_files(self):
        f = self.fixture
        for late in (False, True):
            def api(repo, path, *, paginate=False):
                if path == "actions/runs/64" and (not late or self.compare.called):
                    return dict(f.run, run_attempt=3, status="in_progress", conclusion=None)
                return f.api(repo, path, paginate=paginate)

            with self.subTest(late=late):
                f.api_mock.side_effect = api
                self.assertIs(self.module.replay(self.out, self.env), False)
                self.assertEqual(self.compare.called, late)
                self.assertEqual(bool(self.downloaded), late)
                self.assertEqual(list(self.out.parent.iterdir()), [])

    def test_wrong_source_commit_workflow_or_repository_rejected_before_download(self):
        for change in (dict(head_sha="d"*40), dict(path=".github/workflows/other.yml"), dict(event="push"),
                       dict(head_repository=dict(id=46, full_name="other/project")), dict(conclusion="failure")):
            with self.subTest(change=change), patch.dict(self.fixture.run, change), \
                    self.assertRaises((AssertionError, ValueError)):
                self.module.replay(self.out, self.env)
        self.assertFalse(self.downloaded)
        self.assertFalse(self.out.exists())

    def test_changed_replay_is_rejected_without_public_output(self):
        # Leave the saved ZIP intact. Only the result computed from both checkpoints changes.
        self.fixture.summary["effects"] = {"unexpected": 1}
        with self.assertRaises((AssertionError, ValueError)):
            self.module.replay(self.out, self.env)
        self.compare.assert_called_once()
        self.assertFalse(self.out.exists())

    def test_bad_checkpoint_digest_and_unsafe_members_abort_before_comparison(self):
        self.archives[4] += b"modified"
        with self.assertRaisesRegex(AssertionError, "digest mismatch"):
            self.module.replay(self.out, self.env)
        self.assertFalse(self.out.exists())
        self.checkpoint("radial", unsafe=True)
        with self.assertRaisesRegex(AssertionError, "Unsafe artifact path"):
            self.module.replay(self.out, self.env)
        self.compare.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_manual_source_without_sha_still_checks_fields_and_aborts_on_error(self):
        self.fields.side_effect = ValueError("invalid saved field")
        with self.assertRaisesRegex(ValueError, "invalid saved field"):
            self.module.replay(self.out, dict(self.env, SOURCE_SHA=""))
        self.assertFalse(self.out.exists())
