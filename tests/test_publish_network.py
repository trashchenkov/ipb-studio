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
