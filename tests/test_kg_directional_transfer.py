"""Offline coverage of the two CLI operations used by kg-directional.yml."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "femm"))
import openfoam_kg_directional_transfer as transfer


class DirectionalTransferTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        self.root, self.proof, self.output = base / "case", base / "receipt.json", base / "outputs"
        source = transfer.source
        self.env = dict(GITHUB_REPOSITORY=source.REPOSITORY, GITHUB_REPOSITORY_ID="46",
                        GITHUB_REF="refs/heads/main", GITHUB_SHA="b" * 40, LIMIT="180",
                        GITHUB_RUN_ID="88", GITHUB_RUN_ATTEMPT="3", GITHUB_OUTPUT=str(self.output),
                        SOURCE_RUN="64", SOURCE_ATTEMPT="2")
        self.run = dict(id=64, run_attempt=2, name=source.WORKFLOW, workflow_id=7,
                        path=source.WORKFLOW_PATH, head_branch="main", head_sha="a" * 40,
                        head_repository=dict(full_name=source.REPOSITORY, id=46), event="push",
                        status="completed", conclusion="success", created_at="2026-12-10T00:10:00Z",
                        run_started_at="2026-12-10T01:00:00Z", updated_at="2026-12-10T04:00:00Z")
        self.own = dict(self.run, id=88, run_attempt=3, event="workflow_dispatch",
                        head_sha="b" * 40, status="in_progress", conclusion=None)
        self.inventory = [self.item(1, "radial", 150, 1), self.item(2, "radial", 90),
                          self.item(3, "angular", 90), self.item(4, "radial", 120),
                          {"name": "kg-directional-report-angular-120-a2"}]
        mock = patch.object(transfer.artifacts, "api_json", side_effect=self.api)
        self.api_mock = mock.start()
        self.addCleanup(mock.stop)

    def item(self, identifier, level, end, attempt=2):
        return dict(id=identifier, name=f"kg-directional-checkpoint-{level}-{end}-a{attempt}",
                    created_at="2026-12-10T02:00:00Z", expired=False, size_in_bytes=20,
                    digest="sha256:" + str(identifier)*64,
                    workflow_run=dict(id=64, head_branch="main", head_sha="a" * 40,
                                      head_repository_id=46, repository_id=46))

    def api(self, repo, path, *, paginate=False):
        self.assertEqual(repo, transfer.source.REPOSITORY)
        if path == "actions/runs/64/artifacts?per_page=100":
            self.assertTrue(paginate)
            return [{"artifacts": self.inventory[:3]}, {"artifacts": self.inventory[3:]}]
        return {"actions/runs/64/attempts/2": self.run, "actions/runs/64": self.run,
                "actions/runs/88/attempts/3": self.own, "actions/runs/88": self.own}[path]

    def cli(self, env, *args):
        with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", ["transfer", *args]):
            transfer.main()

    def test_cli_appends_both_highest_exact_attempt_ids_across_pages(self):
        self.output.write_text("prior=ok\n")
        self.cli(self.env, "plan")
        original, radial, angular = self.output.read_text().splitlines()
        self.assertEqual(original, "prior=ok")
        for line, level, identifier, end in ((radial, "radial", 4, 120), (angular, "angular", 3, 90)):
            key, raw = line.split("=", 1)
            self.assertEqual(key, level)
            self.assertEqual(json.loads(raw), dict(level=level, end=end, id=identifier,
                             digest="sha256:" + str(identifier)*64, run=64, attempt=2, sha="a"*40))

    def test_cold_start_checks_own_identity_and_creates_no_case(self):
        env = dict(self.env, LIMIT="30", SOURCE_RUN="", SOURCE_ATTEMPT="")
        records = transfer.plan(env)
        self.assertEqual(records, transfer.plan(dict(env, LIMIT="510")))
        self.assertEqual(self.api_mock.call_count, 4)
        self.api_mock.reset_mock()
        for level in ("radial", "angular"):
            self.assertEqual(records[level], dict(level=level, end=0, id=None, digest=None,
                                                 run=None, attempt=None, sha=None))
            self.cli(dict(RECORD=json.dumps(records[level])), "fetch", "--level", level,
                     "--root", str(self.root), "--proof", str(self.proof))
        self.api_mock.assert_not_called()
        self.assertFalse(self.root.exists() or self.proof.exists())
        with self.assertRaises(AssertionError):
            transfer.fetch(dict(records["angular"], id=1), "angular", self.root, self.proof, {})

    def test_cold_start_rejects_dynamic_run_name_before_integration(self):
        workflow = Path(__file__).resolve().parents[1] / transfer.source.WORKFLOW_PATH
        self.assertNotIn("\nrun-name:", workflow.read_text())
        self.assertEqual(workflow.read_text().splitlines()[0], "name: " + transfer.source.WORKFLOW)
        with patch.dict(self.own, name="KG radial and angular, up to t*=180"), self.assertRaises(AssertionError):
            self.cli(dict(self.env, SOURCE_RUN="", SOURCE_ATTEMPT=""), "plan")
        self.assertFalse(self.output.exists())

    def test_invalid_limit_or_unpaired_identifiers_never_query_api(self):
        for changes in (dict(LIMIT="0"), dict(LIMIT="60.0"), dict(LIMIT="31"), dict(LIMIT="540"),
                        dict(SOURCE_RUN=""), dict(SOURCE_ATTEMPT=""), dict(SOURCE_ATTEMPT="0"),
                        dict(SOURCE_RUN="88"), dict(SOURCE_RUN="bad")):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                transfer.plan(dict(self.env, **changes))
        self.api_mock.assert_not_called()

    def test_incomplete_or_ambiguous_plan_does_not_emit_partial_outputs(self):
        for inventory in (self.inventory[:2], self.inventory + [self.item(6, "radial", 120)],
                          self.inventory + [self.item(7, "angular", 210)]):
            with self.subTest(count=len(inventory)), patch.object(self, "inventory", inventory), \
                    self.assertRaises(AssertionError):
                self.cli(self.env, "plan")
            self.assertFalse(self.output.exists())

    def test_latest_expired_or_corrupt_checkpoint_never_falls_back(self):
        for change in (dict(expired=True), dict(digest="bad"), dict(id=False),
                       dict(id=3), dict(created_at="2026-12-10T00:45:00Z")):
            with self.subTest(change=change), patch.dict(self.inventory[3], change), \
                    self.assertRaises(AssertionError):
                transfer.plan(self.env)
        self.inventory[1]["expired"] = True
        self.assertEqual(transfer.plan(self.env)["radial"]["end"], 120)

    def test_reject_failed_foreign_or_superseded_source(self):
        for change in (dict(conclusion="failure"), dict(path="different.yml"), dict(workflow_id=8),
                       dict(head_branch="topic"), dict(run_attempt=3)):
            with self.subTest(change=change), patch.dict(self.run, change), self.assertRaises(AssertionError):
                transfer.plan(self.env)
        with patch.object(transfer.artifacts, "fetch_run",
                          side_effect=[self.own, self.run, self.run, self.own, dict(self.run, run_attempt=3)]):
            with self.assertRaises(AssertionError):
                transfer.plan(self.env)

    def test_fetch_forwards_exact_coordinates_and_pins_only_external_source(self):
        record = dict(transfer.plan(self.env)["radial"], extra="ignored")
        with patch.object(transfer.source, "fetch_checkpoint") as download:
            self.cli(dict(self.env, RECORD=json.dumps(record)), "fetch", "--level", "radial",
                     "--root", str(self.root), "--proof", str(self.proof))
            self.assertEqual(download.call_args.args, (4, record["digest"], "radial", 120, self.root, self.proof))
            for key, value in (("source_run", 64), ("source_attempt", 2), ("source_sha", "a"*40)):
                self.assertEqual(download.call_args.kwargs[key], value)
            local = dict(record, run=88, attempt=3, sha="b"*40, digest="4"*64)
            transfer.fetch(local, "radial", self.root, self.proof, self.env)
            download.assert_called_with(4, record["digest"], "radial", 120, self.root, self.proof,
                                        environment=self.env)

    def test_reject_malformed_record_wrong_branch_or_sibling_attempt_before_transfer(self):
        base = dict(transfer.plan(self.env)["radial"], run=88, attempt=3, sha="b"*40)
        with patch.object(transfer.source, "fetch_checkpoint") as download:
            for change in (dict(level="angular"), dict(attempt=2), dict(attempt=True), dict(end=True),
                           dict(sha="d"*40), dict(end=45), dict(id="4"), dict(digest="bad")):
                with self.subTest(change=change), self.assertRaises(AssertionError):
                    transfer.fetch(dict(base, **change), "radial", self.root, self.proof, self.env)
            download.assert_not_called()


if __name__ == "__main__":
    unittest.main()
