import copy
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import publish_distributed_thermal as p

class PublishContract(unittest.TestCase):
    def setUp(self):
        self.run=dict(name=p.NAME,status="completed",conclusion="success",
                      head_branch="main",head_repository={"full_name":"owner/repo"},
                      event="push",head_sha="a"*40,id=42)
    def test_trusted_run(self):
        self.assertEqual(p.check_run(self.run,"owner/repo"),42)
        for changes in ({"event":"pull_request"},{"head_branch":"other"},{"conclusion":"failure"},
                        {"head_repository":{"full_name":"other/repo"}},{"head_sha":"bad"}):
            with self.subTest(changes=changes),self.assertRaises(AssertionError):
                p.check_run({**self.run,**changes},"owner/repo")
    def test_input_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inputs=root/"inputs";inputs.mkdir()
            for name in p.KNOWN:p.gs.dump(inputs/(name+".json"),{})
            self.assertEqual(p.expected_cases(self.run,root),sorted(p.KNOWN))
            for name in p.KNOWN-p.LEGACY:(inputs/(name+".json")).unlink()
            self.assertEqual(p.expected_cases(self.run,root),sorted(p.LEGACY))
            for name in p.LEGACY:(inputs/(name+".json")).unlink()
            p.gs.dump(inputs/"user.json",{})
            with self.assertRaises(AssertionError):p.expected_cases(self.run,root)
            self.assertEqual(p.expected_cases({**self.run,"event":"workflow_dispatch"},root),["user"])
    def test_compare(self):
        p.compare({"x":[1.,2.]},{"x":[1.+1e-8,2.]})
        for bad in ({"x":[1.01,2.]},{"x":[float("nan"),2.]},{"y":[1.,2.]},{"x":[True,2.]}):
            with self.subTest(bad=bad),self.assertRaises(AssertionError):p.compare({"x":[1.,2.]},bad)
