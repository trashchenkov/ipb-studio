import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import site_release as r


class SiteReleaseTests(unittest.TestCase):
    def make_site(self,root):
        def put(name,data):
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        js=b"globalThis.ready=true;\n";short=hashlib.sha256(js).hexdigest()[:16]
        put("core.js",js)
        for page in r.PAGES:put(page,f'<script src="./core.js?v={short}"></script>'.encode())
        for name in r.INDEXES:put(name,b"{}")
        obj=b'{"schema":"test"}\n';put("results/run-1.json",obj)
        pdf=b"%PDF-test";put("reports/femm/run-1.pdf",pdf)
        put("reports/index.json",json.dumps(dict(schema="ipb-report-index-v1",generator_sha="a"*40,
            entries=[dict(source="results/run-1.json",source_sha256=hashlib.sha256(obj).hexdigest(),
                          path="femm/run-1.pdf",pdf_sha256=hashlib.sha256(pdf).hexdigest())])).encode())
        thermal={"result.json":obj,"request.json":obj,"report.pdf":pdf,"001/temperature.png":b"PNG-test"}
        for name,data in thermal.items():put("studies/shell-network-thermal/run-2/user/"+name,data)
        put("studies/shell-network-thermal/index.json",json.dumps(dict(
            schema="ipb-shell-network-thermal-index-v1",entries=[dict(id="run-2/user",
            files_sha256={name:hashlib.sha256(data).hexdigest() for name,data in thermal.items()})])).encode())
        maps={"temperature.png":b"temperature","metal-detail.png":b"metal"}
        for case in ("run-3/attempt-1/user","run-4/user"):
            for name,data in maps.items():put("studies/distributed-thermal/"+case+"/"+name,data)
        put("studies/distributed-thermal/index.json",json.dumps(dict(
            schema="ipb-distributed-thermal-index-v1",entries=[
                dict(id="run-3/attempt-1/user",source_provenance_version=2,
                     files_sha256={name:hashlib.sha256(data).hexdigest() for name,data in maps.items()}),
                dict(id="run-4/user")])).encode())
        return short

    def test_inventory_pins_actual_pages_scripts_indices_and_results(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);short=self.make_site(root)
            m=r.build(root,"a"*40)
            self.assertEqual(m["page_scripts"]["index.html"],["core.js?v="+short])
            self.assertEqual(m["files_sha256"]["results/run-1.json"],r.digest(root/"results/run-1.json"))
            self.assertEqual(m["files_sha256"]["reports/index.json"],r.digest(root/"reports/index.json"))
            self.assertEqual(json.loads((root/"site-release.json").read_text()),m)

    def test_build_rejects_mixed_generator_unversioned_asset_and_changed_result(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.make_site(root)
            with self.assertRaisesRegex(ValueError,"generator"):r.build(root,"b"*40)
            page=root/"distributed-thermal.html";old=page.read_bytes()
            page.write_text('<script src="./core.js"></script>')
            with self.assertRaisesRegex(ValueError,"Unversioned"):r.build(root,"a"*40)
            page.write_bytes(old)
            (root/"core.js").write_bytes(b"stale")
            with self.assertRaisesRegex(ValueError,"Script version"):r.build(root,"a"*40)
            self.make_site(root)
            (root/"results/run-1.json").write_text("corrupt")
            with self.assertRaisesRegex(ValueError,"byte mismatch"):r.build(root,"a"*40)

    def test_binary_artifacts_are_pinned_and_corruption_or_absence_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ("reports/femm/run-1.pdf",
                         "studies/shell-network-thermal/run-2/user/report.pdf",
                         "studies/shell-network-thermal/run-2/user/001/temperature.png",
                         "studies/distributed-thermal/run-3/attempt-1/user/temperature.png",
                         "studies/distributed-thermal/run-3/attempt-1/user/metal-detail.png"):
                with self.subTest(name=name):
                    self.make_site(root)
                    self.assertEqual(r.build(root,"a"*40)["files_sha256"][name],r.digest(root/name))
                    (root/name).write_bytes(b"stale")
                    with self.assertRaisesRegex(ValueError,"byte mismatch"):r.build(root,"a"*40)
                    (root/name).unlink()
                    with self.assertRaisesRegex(ValueError,"Missing release file"):r.build(root,"a"*40)

    def test_distributed_legacy_maps_are_pinned_and_modern_manifest_cannot_disappear(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.make_site(root)
            legacy="studies/distributed-thermal/run-4/user/temperature.png"
            self.assertEqual(r.build(root,"a"*40)["files_sha256"][legacy],r.digest(root/legacy))
            (root/legacy).unlink()
            with self.assertRaisesRegex(ValueError,"Missing release file"):r.build(root,"a"*40)
            self.make_site(root)
            idx=root/"studies/distributed-thermal/index.json"
            obj=json.loads(idx.read_text())
            del obj["entries"][0]["files_sha256"]
            idx.write_text(json.dumps(obj))
            with self.assertRaisesRegex(ValueError,"Missing distributed file manifest"):r.build(root,"a"*40)
            self.make_site(root)
            obj=json.loads(idx.read_text())
            del obj["entries"][0]["files_sha256"]["metal-detail.png"]
            idx.write_text(json.dumps(obj))
            with self.assertRaisesRegex(ValueError,"Incomplete distributed file manifest"):r.build(root,"a"*40)
