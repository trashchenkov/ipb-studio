import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import publish_shell_network_thermal as p

def entry(case="circular-custom",attempt=None):
    ident="run-12/"+(f"attempt-{attempt}/" if attempt is not None else "")+case
    result=dict(id=ident,path=ident+"/result.json",run_id=12,case=case,
                kind=p.KIND,status="validated",source_commit_sha="a"*40,created_at="2026-12-08",
                section_count=2,length_m=100,iterations=5,total_losses_W=1200,contact_losses_W=100,
                max_conductor_C=52,max_shell_C=42,
                files_sha256={k:"b"*64 for k in p.expected_files(2)})
    if attempt is not None:result.update(run_attempt=attempt,workflow_run_attempt=attempt)
    return result

class CoupledArchiveTests(unittest.TestCase):
    def test_exact_manifest_and_safe_relative_paths(self):
        e=entry();self.assertEqual(p.entry_valid(e),e)
        for change in ({"case":"../escape"},{"path":"../result.json"},{"section_count":7},
                       {"total_losses_W":float("nan")},{"contact_losses_W":1201},
                       {"files_sha256":{"../outside":"b"*64}}):
            with self.subTest(change=change),self.assertRaises(AssertionError):
                p.entry_valid({**e,**change})
        with self.assertRaises(AssertionError):p.check_index(dict(schema=p.INDEX,entries=[e,e]))

    def test_failed_second_case_cannot_publish_first(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"archive"
            def build(run,name,calc,stage):
                if name=="bad":raise ValueError("unverified case")
                e=entry(name,run["run_attempt"]);folder=stage/e["id"];folder.mkdir(parents=True)
                (folder/"result.json").write_text("{}")
                return e
            run={"id":12,"run_attempt":1,"head_repository":{"full_name":"a/b"}}
            with patch.object(p,"build_case",side_effect=build),self.assertRaises(ValueError):
                p.publish_cases(run,[("good",Path("unused")),("bad",Path("unused"))],out,"a/b")
            self.assertFalse((out/"index.json").exists())
            self.assertFalse((out/"run-12/attempt-1/good").exists())

    def test_commit_index_preserves_previous_attempt_and_rejects_unindexed_destination(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"archive"
            def build(run,name,calc,stage):
                e=entry(name,run["run_attempt"]);folder=stage/e["id"];folder.mkdir(parents=True)
                (folder/"result.json").write_text("{}")
                return e
            run={"id":12,"run_attempt":1,"head_repository":{"full_name":"a/b"}}
            with patch.object(p,"build_case",side_effect=build):
                result=p.publish_cases(run,[("good",Path("unused"))],out,"a/b")
                ix=out/"index.json";old=ix.read_bytes()
                self.assertEqual(p.check_index(p.gs.read(ix)),result)
                previous=out/result[0]["path"];evidence=previous.read_bytes()
                run["run_attempt"]=2
                p.publish_cases(run,[("good",Path("unused"))],out,"a/b")
                self.assertEqual(previous.read_bytes(),evidence)
                self.assertEqual([e["run_attempt"] for e in p.check_index(p.gs.read(ix))],[2,1])
                old=ix.read_bytes();run["run_attempt"]=3
                (out/"run-12/attempt-3/blocked").mkdir(parents=True)
                with self.assertRaises(AssertionError):
                    p.publish_cases(run,[("new",Path("unused")),("blocked",Path("unused"))],out,"a/b")
                self.assertEqual(ix.read_bytes(),old)
                self.assertFalse((out/"run-12/attempt-3/new").exists())

    def test_mixed_index_requires_separate_return_fields(self):
        abc=entry();g=entry("with-g")
        g.update(kind=p.RETURN_KIND,max_return_C=51.,return_losses_W=230.,
                 files_sha256={k:"c"*64 for k in p.expected_files(2,p.RETURN_KIND)})
        self.assertEqual(p.check_index(dict(schema=p.INDEX,entries=[abc,g])),[abc,g])
        for change in ({"max_return_C":float("nan")},{"return_losses_W":1200},{"files_sha256":abc["files_sha256"]}):
            with self.subTest(change=change),self.assertRaises(AssertionError):p.entry_valid({**g,**change})
        with self.assertRaises(AssertionError):p.entry_valid({**abc,"max_return_C":42})
