import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated recovery tests")
class RecoveryTests(unittest.TestCase):
    def test_complete_stage_excludes_partial_later_fields(self):
        import openfoam_kg1978_recovery as r
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for t in range(2,42,2):
                f=p/str(t);f.mkdir();(f/"uniform").mkdir()
                for n in ("T","U","p_rgh","uniform/time"):(f/n).write_text(n)
            (p/"42").mkdir();(p/"42/T").write_text("partial")
            self.assertEqual(len(r.complete_times(p,40)),20)
            (p/"40/U").unlink()
            with self.assertRaisesRegex(ValueError,"Incomplete saved field"):r.complete_times(p,40)

    def test_cancelled_checkpoint_exception_is_scoped(self):
        import openfoam_kg1978_recovery as r
        with self.assertRaisesRegex(ValueError,"Wrong research source"):r.exact_source("other/repo","fine")
        with self.assertRaisesRegex(ValueError,"Wrong research source"):r.exact_source(r.REPO,"other")
        self.assertEqual(r.CASES["fine"][0],40.)
        self.assertEqual(r.CASES["medium"][0],60.)
