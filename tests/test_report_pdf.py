import importlib.util
import copy
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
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
            d=p.read_distributed(base,e)
            self.assertEqual(len(d["rows"]),6)
            self.assertTrue(d["thermal"]["converged"])
            p.geometry_data(d["job"]["geometry"])

    @unittest.skipUnless(importlib.util.find_spec("fitz"),"PDF inspection runtime")
    def test_manual_publications_keep_notes_and_coordinates_together(self):
        import fitz
        import report_pdf as p
        # Reproduce the page breaks observed in the six-mode review, regardless of archive order.
        fault="femm/run-48292305025.pdf"
        coupled="femm/run-48292434151.pdf"
        network="network/run-48292778863/attempt-1/user.pdf"
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)
            p.build(ROOT,out,"b"*40,only=[fault,coupled,network])
            for target in (fault,coupled):
                with self.subTest(target=target),fitz.open(out/target) as document:
                    pages=[" ".join(page.get_text().split()) for page in document]
                    forces,=[page for page in pages if "Электромагнитные силы" in page]
                    for text in ("C / оболочка","Все значения в Н/м","пиковое усилие переходного КЗ.",
                                 "Распределённые эпюры","именно этому расчёту."):
                        self.assertIn(text,forces)
                    for text in ("Заключение и воспроизводимость","Источники методик",
                                 "Ссылки приведены","артефактах запуска."):
                        self.assertIn(text,pages[-1])
            with fitz.open(out/network) as document:
                coordinates,=[page.get_text() for page in document if "x центра, мм" in page.get_text()]
                for phase in "ABC":
                    self.assertIn(phase,coordinates.splitlines())

    @unittest.skipUnless(importlib.util.find_spec("fitz"),"PDF inspection runtime")
    def test_complete_femm_origin_requires_matching_attempt_url_and_date(self):
        import report_pdf as p
        import fitz
        e=json.loads((ROOT/"results/index.json").read_text())["runs"][0]
        obj=p.read(ROOT/e["path"])
        e={**e,"run_attempt":3}
        origin={**obj["provenance"],"workflow_run_attempt":3,"source_provenance_version":2,
                "created_at":"2026-12-09T01:02:03Z",
                "source_run_url":p.REPO+f"/actions/runs/{e['run_id']}/attempts/3"}
        obj["provenance"]=origin
        data=p.prepare_femm(obj,e)
        self.assertEqual(data["provenance"],origin)
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/"source.json";pdf=Path(directory)/"report.pdf"
            source.write_text(json.dumps(obj))
            p.render_report(data,source,e["path"],pdf,e["run_id"],None,"b"*40)
            with fitz.open(pdf) as document:
                text=re.sub(r"\s+","","\n".join(page.get_text() for page in document))
                links=[link["uri"] for page in document for link in page.get_links()
                       if "/actions/runs/" in link.get("uri","")]
            self.assertIn("Времяисходногозапуска:"+origin["created_at"],text)
            self.assertTrue(links)
            self.assertEqual(set(links),{origin["source_run_url"]})
        for change in ({"source_run_url":origin["source_run_url"].split("/attempts/")[0]},
                       {"source_run_url":origin["source_run_url"][:-1]+"2"},
                       {"source_run_url":origin["source_run_url"].replace("trashchenkov/ipb-studio","someone/else")},
                       {"created_at":None},
                       {"source_commit_sha":"c"*40}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                p.prepare_femm({**obj,"provenance":{**origin,**change}},e)

    def test_report_builder_preserves_legacy_and_attempt_qualified_distributed_paths(self):
        import report_pdf as p
        # The live archive gains newer attempt-qualified entries at the front.
        # Use a retained historical record as this test's legacy fixture.
        legacy=next(e for e in p.read(ROOT/"studies/distributed-thermal/index.json")["entries"]
                    if e["id"]==f"run-{e['run_id']}/{e['case']}"
                    and "source_provenance_version" not in e)
        original=p.read(ROOT/"studies/distributed-thermal"/legacy["path"])
        ident=f"run-{legacy['run_id']}/attempt-3/{legacy['case']}"
        entry={**legacy,"id":ident,"path":ident+"/result.json","run_attempt":3,
               "workflow_run_attempt":3,"source_provenance_version":2,
               "run_url":p.REPO+f"/actions/runs/{legacy['run_id']}/attempts/3"}
        current=copy.deepcopy(original)
        current["provenance"].update(entry)
        p.prepare_distributed(current,entry)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"site";out=Path(directory)/"reports"
            (root/"results").mkdir(parents=True)
            (root/"results/index.json").write_text(json.dumps(dict(schema="ipb-results-index-v1",runs=[])))
            base=root/"studies/distributed-thermal";base.mkdir(parents=True)
            for item,record in ((entry,current),(legacy,original)):
                path=base/item["path"];path.parent.mkdir(parents=True);path.write_text(json.dumps(record))
            self.add_distributed_manifest(base,entry,current,legacy)
            (base/"index.json").write_text(json.dumps(dict(schema="ipb-distributed-thermal-index-v1",entries=[entry,legacy])))
            def rendered(data,source,relative,target,*args):
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(b"report path test; renderer is tested separately")
            with patch.object(p,"render_report",side_effect=rendered) as render:
                manifest=p.build(root,out)
            self.assertEqual(render.call_count,2)
            self.assertEqual({e["path"] for e in manifest["entries"]},
                             {"thermal/"+item["id"]+".pdf" for item in (entry,legacy)})
            self.assertEqual(p.publication_url(render.call_args_list[0].args[0]["provenance"]),
                             current["provenance"]["run_url"])

    def add_distributed_manifest(self,base,entry,record,legacy):
        """Install a compact report fixture; raw-field replay has its own tests."""
        import publish_distributed_thermal as pub
        folder=base/entry["id"];folder.mkdir(parents=True,exist_ok=True)
        original=ROOT/"studies/distributed-thermal"/legacy["id"]
        payload={"result.json":json.dumps(record).encode("utf-8"),
                 "REPORT.md":pub.report(record["result"],record["provenance"]).encode("utf-8"),
                 **{name:(original/name).read_bytes() for name in ("temperature.png","metal-detail.png")}}
        for name,data in payload.items():(folder/name).write_bytes(data)
        entry["files_sha256"]={name:pub.digest(data) for name,data in payload.items()}
        entry["source_sha256"]={"request.json":pub.json_digest(record["result"]["requested_job"]),
                                "result.json":pub.json_digest(record["result"]),
                                "thermal-field.npz":pub.digest(b"raw-field digest fixture")}

    def test_distributed_renderer_rejects_missing_manifests_and_modified_image(self):
        import report_pdf as p
        legacy=next(e for e in p.read(ROOT/"studies/distributed-thermal/index.json")["entries"]
                    if e["id"]==f"run-{e['run_id']}/{e['case']}"
                    and "source_provenance_version" not in e)
        record=copy.deepcopy(p.read(ROOT/"studies/distributed-thermal"/legacy["path"]))
        ident=f"run-{legacy['run_id']}/attempt-3/{legacy['case']}"
        entry={**legacy,"id":ident,"path":ident+"/result.json","run_attempt":3,
               "workflow_run_attempt":3,"source_provenance_version":2,
               "run_url":p.REPO+f"/actions/runs/{legacy['run_id']}/attempts/3"}
        record["provenance"].update(entry)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);base=root/"studies/distributed-thermal"
            (root/"results").mkdir()
            (root/"results/index.json").write_text(json.dumps(dict(schema="ipb-results-index-v1",runs=[])))
            self.add_distributed_manifest(base,entry,record,legacy)
            self.assertEqual(p.read_distributed(base,entry)["kind"],"distributed")
            invalid=[]
            for removed in (("files_sha256",),("source_sha256",),("files_sha256","source_sha256"),
                            ("files_sha256","source_sha256","source_provenance_version")):
                invalid.append(("missing "+str(removed),{k:v for k,v in entry.items() if k not in removed}))
            for field in ("files_sha256","source_sha256"):
                broken=copy.deepcopy(entry);broken[field].pop(next(iter(broken[field])))
                invalid.append(("incomplete "+field,broken))
                broken=copy.deepcopy(entry);broken[field]["result.json"]="0"*64
                invalid.append(("mismatched "+field,broken))
            for label,broken in invalid:
                (base/"index.json").write_text(json.dumps(dict(schema="ipb-distributed-thermal-index-v1",entries=[broken])))
                with self.subTest(label=label),patch.object(p,"render_report") as render,self.assertRaises(AssertionError):
                    p.build(root,root/"reports")
                render.assert_not_called()
            (base/"index.json").write_text(json.dumps(dict(schema="ipb-distributed-thermal-index-v1",entries=[entry])))
            image=base/entry["id"]/"temperature.png";image.write_bytes(image.read_bytes()+b"changed")
            with patch.object(p,"render_report") as render,self.assertRaisesRegex(AssertionError,"hash mismatch"):
                p.build(root,root/"reports")
            render.assert_not_called()
