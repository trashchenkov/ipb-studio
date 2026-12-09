import copy
import tempfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import publish_network as p

class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.run=dict(name="IPB arbitrary-geometry shell network",status="completed",conclusion="success",
                      head_branch="main",head_repository={"full_name":"owner/repo"},event="push",head_sha="a"*40,id=42,
                      run_attempt=1,created_at="2026-12-09T00:00:00Z")
    def test_trust_and_manifest(self):
        self.assertEqual(p.check_run(self.run,"owner/repo"),"shell")
        for change in ({"head_branch":"other"},{"conclusion":"failure"},{"event":"pull_request"},{"head_repository":{"full_name":"other/repo"}}):
            with self.subTest(change=change),self.assertRaises(AssertionError):p.check_run({**self.run,**change},"owner/repo")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inputs=root/"inputs";inputs.mkdir()
            for name in p.WORKFLOWS[self.run["name"]][1]:p.gs.dump(inputs/(name+".json"),{})
            self.assertEqual(len(p.expected_cases(self.run,root)),2)
            (inputs/"user.json").touch()
            with self.assertRaises(AssertionError):p.expected_cases(self.run,root)
    def test_path_and_hash_contract(self):
        e=dict(id="run-42/user",path="run-42/user/result.json",run_id=42,case="user",kind="shell",status="validated",
               source_commit_sha="a"*40,result_sha256="b"*64,section_count=2,length_m=100,total_losses_W=123)
        p.entry_valid(e)
        for x in ({"path":"../result.json"},{"result_sha256":"bad"},{"section_count":7},{"total_losses_W":-1}):
            with self.subTest(x=x),self.assertRaises(AssertionError):p.entry_valid({**e,**x})
        with self.assertRaises(AssertionError):p.check_index({"schema":p.INDEX,"entries":[e,e]})

    def test_attempt_identity_cannot_be_relabelled_or_omit_its_number(self):
        e=dict(id="run-42/attempt-2/user",path="run-42/attempt-2/user/result.json",run_id=42,
               run_attempt=2,workflow_run_attempt=2,case="user",kind="shell",status="validated",
               source_commit_sha="a"*40,result_sha256="b"*64,section_count=2,length_m=100,total_losses_W=123)
        p.entry_valid(e)
        for change in ({"run_attempt":1},{"workflow_run_attempt":3},{"run_attempt":True},
                       {"path":"run-42/attempt-1/user/result.json"}):
            with self.subTest(change=change),self.assertRaises(AssertionError):p.entry_valid({**e,**change})
        del e["run_attempt"];del e["workflow_run_attempt"]
        with self.assertRaises(AssertionError):p.entry_valid(e)

    def test_failed_later_case_does_not_write_an_earlier_case(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);raw=root/"raw";raw.mkdir();out=root/"archive"
            request={"lengths_m":[10]}
            p.gs.dump(raw/"requested-job.json",request);p.gs.dump(raw/"result.json",{})
            (raw/"REPORT.md").write_text("raw report")
            result=dict(requested_job=request,sections=[],checks={"total_losses_W":0})
            with patch.object(p.sn,"verify",return_value=result),patch.object(p,"read_publication"):
                with self.assertRaises(AssertionError):
                    p.publish_cases(self.run,[("good",request,raw),("bad",{"lengths_m":[20]},raw)],out,"shell")
            self.assertFalse((out/"index.json").exists())
            self.assertFalse((out/"run-42").exists())

    def test_exact_content_repeats_have_one_stable_representative_and_keep_history(self):
        base=Path(__file__).resolve().parents[1]/"studies/networks"
        entries=p.check_index(p.gs.read(base/"index.json"))
        marked=p.classify_duplicates(entries)
        self.assertEqual({e["id"] for e in marked},{e["id"] for e in entries})
        self.assertEqual(len({(e["kind"],e["result_sha256"]) for e in marked}),
                         sum("duplicate_of" not in e for e in marked))
        for e in marked:
            self.assertEqual(p.digest(base/e["path"]),e["result_sha256"])
        for case in ("circular-open-middle","angles-one-attachment","angles-all-stations"):
            canonical=f"run-48099657187/{case}"
            original=next(e for e in marked if e["id"]==canonical)
            group=[e for e in marked if (e["kind"],e["result_sha256"])==
                   (original["kind"],original["result_sha256"])]
            # New publications may add attempts or different results for the
            # same case. Keep the three historical sources and group by exact
            # content, without freezing the live archive's repeat count.
            historical={f"run-{run}/{case}" for run in (48099657187,48116569311,48116831967)}
            self.assertTrue(historical.issubset({e["id"] for e in group}))
            self.assertTrue(all(e.get("duplicate_of",e["id"])==canonical for e in group))
        self.assertEqual(marked,p.classify_duplicates(reversed(marked)))
        p.check_index({"schema":p.INDEX,"entries":marked})

    def test_same_hash_cannot_mask_conflicting_index_metadata(self):
        base=Path(__file__).resolve().parents[1]/"studies/networks"
        entries=p.check_index(p.gs.read(base/"index.json"))
        for field,value in (("section_count",6),("length_m",200),("total_losses_W",1)):
            changed=copy.deepcopy(entries)
            repeated=next(e for e in changed if e["run_id"]==48116831967)
            repeated[field]=value
            with self.subTest(field=field),self.assertRaisesRegex(AssertionError,"conflicting"):
                p.classify_duplicates(changed)

    def test_duplicate_reference_must_point_to_existing_equal_content(self):
        base=Path(__file__).resolve().parents[1]/"studies/networks"
        entries=p.classify_duplicates(p.check_index(p.gs.read(base/"index.json")))
        for target in ("run-1/missing",next(e["id"] for e in entries if e["kind"]=="shell")):
            changed=copy.deepcopy(entries)
            next(e for e in changed if "duplicate_of" in e)["duplicate_of"]=target
            with self.subTest(target=target),self.assertRaises(AssertionError):
                p.check_index({"schema":p.INDEX,"entries":changed})
