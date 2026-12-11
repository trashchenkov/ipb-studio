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
        put("reports/index.json",json.dumps(dict(schema="ipb-report-index-v1",generator_sha="a"*40,
            entries=[dict(source="results/run-1.json",source_sha256=hashlib.sha256(obj).hexdigest())])).encode())
        put("studies/shell-network-thermal/index.json",b'{"schema":"ipb-shell-network-thermal-index-v1","entries":[]}')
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
