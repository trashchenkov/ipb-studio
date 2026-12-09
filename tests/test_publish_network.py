import copy
import tempfile
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import publish_network as p

class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.run=dict(name="IPB arbitrary-geometry shell network",status="completed",conclusion="success",
                      head_branch="main",head_repository={"full_name":"owner/repo"},event="push",head_sha="a"*40,id=42)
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
            group=[e for e in marked if e["case"]==case]
            self.assertEqual(len(group),3)
            canonical=f"run-48099657187/{case}"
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
