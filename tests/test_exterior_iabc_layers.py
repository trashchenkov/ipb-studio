import importlib.util
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))


@unittest.skipUnless(importlib.util.find_spec("numpy"),"Dedicated IABC layer workflow")
class IABCLayerTests(unittest.TestCase):
    def test_only_layer_order_changes_and_actual_generator(self):
        import exterior_iabc_layers as m
        self.assertEqual(len(m.NEW_CASES),4)
        for case,n in m.NEW_CASES.values():
            with self.subTest(case=case,n=n),tempfile.TemporaryDirectory() as d:
                j=m.job_for(case,n);base=m.matrix.job_for(case)
                base["solver"]["iabc_layers"]=n
                self.assertEqual(j,base)
                p=Path(d);m.gs.dump(p/"job.json",j)
                r=subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(p/"job.json"),"--outdir",str(p)],capture_output=True,text=True)
                self.assertEqual(r.returncode,0,r.stderr)
                s=(p/f"case_{j['electrical']['mode']}.lua").read_text()
                self.assertEqual(s.count(f"mi_makeABC({n},12000,0,0,0)"),1)
