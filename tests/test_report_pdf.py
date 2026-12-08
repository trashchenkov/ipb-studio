import importlib.util
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("reportlab","matplotlib","numpy","scipy","PIL")),"PDF build workflow")
class ReportTests(unittest.TestCase):
    def test_published_femm_contract_and_field_orientation(self):
        import report_pdf as p
        for e in json.loads((ROOT/"results/index.json").read_text())["runs"]:
            r=p.prepare_femm(p.read(ROOT/e["path"]),e)
            self.assertEqual(len(r["rows"]),6)
            self.assertGreater(sum(x[r["loss_key"]] for x in r["rows"]),0)
            p.geometry_data(r["job"]["geometry"])
        f=dict(schema="ipb-field-grid-v1",unit="T",metadata={"quantity":"RMS vector magnitude of magnetic induction"},
               nx=3,ny=2,bounds_m=[-2,-1,2,1],values=[0,1,2,3,7,5])
        self.assertEqual(p.check_field(f),dict(B_T=7,x_m=0,y_m=1))
        f["values"][0]=-1
        with self.assertRaises(ValueError):p.check_field(f)
    def test_reject_wrong_provenance(self):
        import report_pdf as p
        e=json.loads((ROOT/"results/index.json").read_text())["runs"][0]
        r=p.read(ROOT/e["path"]);r["provenance"]["workflow_run_id"]=0
        with self.assertRaises(ValueError):p.prepare_femm(r,e)
    def test_distributed_real_publications(self):
        import report_pdf as p
        base=ROOT/"studies/distributed-thermal"
        for e in p.read(base/"index.json")["entries"]:
            d=p.prepare_distributed(p.read(base/e["path"]),e)
            self.assertEqual(len(d["rows"]),6)
            self.assertTrue(d["thermal"]["converged"])
            p.geometry_data(d["job"]["geometry"])
