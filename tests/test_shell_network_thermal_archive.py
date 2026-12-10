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
    def test_reuse_rejects_invalid_version_and_cross_repository_or_changed_date(self):
        run=dict(id=12,run_attempt=1,head_repository={"full_name":"a/b"},created_at="2026-12-08T00:00:00Z")
        url="https://github.com/a/b/actions/runs/12/attempts/1"
        record=dict(entry("user",1),source_provenance_version=2,source_run_url=url,created_at=run["created_at"])
        p.entry_valid(record)
        stripped=record.copy();del stripped["source_provenance_version"]
        with self.assertRaises(AssertionError):p.entry_valid(stripped)
        with tempfile.TemporaryDirectory() as d,patch.object(p.cli,"verify") as verify:
            out=Path(d)
            for change in (dict(source_run_url=url.replace("/a/b/","/other/repo/")),
                           dict(run_url=url+"0"),dict(created_at="2026-12-08T01:00:00Z")):
                p.gs.dump(out/"index.json",dict(schema=p.INDEX,entries=[{**record,**change}]))
                with self.subTest(change=change),self.assertRaises(AssertionError):
                    p.publish_cases(run,[("user",Path("unused"))],out,"a/b")
            verify.assert_not_called()

    def test_adopted_pilot_requires_both_exact_coordinates_on_build_and_reuse(self):
        run=dict(id=12,run_attempt=1,head_repository={"full_name":"a/b"},head_sha="a"*40,
                 status="completed",conclusion="success",head_branch="main",created_at="2026-12-08T00:00:00Z")
        manifest=dict(source_version={"repository_commit_sha":run["head_sha"]})
        pair=dict(adopted_pilot_run_id=12,adopted_pilot_run_attempt=1)
        verified=dict(kind=p.KIND,request_sha256="b"*64,result_sha256="b"*64)
        with tempfile.TemporaryDirectory() as d,patch.object(p.cli,"verify",return_value=verified), \
             patch.object(p.cli,"source_version",return_value=manifest["source_version"]),patch.object(p,"read_publication") as read:
            calc=Path(d)/"calculation";calc.mkdir()
            out=Path(d)/"archive";out.mkdir()
            existing=entry("user",1)
            p.gs.dump(out/"index.json",dict(schema=p.INDEX,entries=[existing]))
            original=(out/"index.json").read_bytes()
            for tags in ({"adopted_pilot_run_id":12},{"adopted_pilot_run_attempt":1},
                         {**pair,"adopted_pilot_run_id":13},{**pair,"adopted_pilot_run_id":12.0},
                         {**pair,"adopted_pilot_run_attempt":2},{**pair,"adopted_pilot_run_attempt":True},
                         {**pair,"adopted_pilot_run_attempt":1.0}):
                with self.subTest(tags=tags):
                    p.gs.dump(calc/"manifest.json",{**manifest,**tags})
                    with self.assertRaisesRegex(AssertionError,"Adopted pilot"):
                        p.build_case(run,"user",calc,Path(d)/"stage")
                    with self.assertRaisesRegex(AssertionError,"Adopted pilot"):
                        p.publish_cases(run,[("user",calc)],out,"a/b")
                    self.assertEqual((out/"index.json").read_bytes(),original)
                    self.assertFalse((Path(d)/"stage").exists())
            read.assert_not_called()
            for tags in ({},pair):
                p.gs.dump(calc/"manifest.json",{**manifest,**tags})
                self.assertEqual(p.publish_cases(run,[("user",calc)],out,"a/b"),[existing])
            self.assertEqual(read.call_count,2)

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
