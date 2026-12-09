import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import report_local as r

class LocalReportTests(unittest.TestCase):
    def test_existing_report_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"report.pdf").write_bytes(b"existing")
            with self.assertRaises(FileExistsError):r.build(p)
            self.assertEqual((p/"report.pdf").read_bytes(),b"existing")
    def test_failed_or_unverified_manifest_cannot_generate_report(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);r.cli.gs.dump(p/"manifest.json",{"schema":r.cli.ENVELOPE,"status":"failed"})
            with self.assertRaises(ValueError):r.build(p)
            self.assertFalse((p/"report.pdf").exists())
    def test_source_state(self):
        self.assertIn("чистое",r.tree_state({"working_tree_dirty":False}))
        self.assertIn("локальные",r.tree_state({"working_tree_dirty":True}))
        self.assertEqual(r.tree_state({}),"не установлено")

    def test_coupled_renderer_receives_both_verified_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);payload=root/"payload/final";payload.mkdir(parents=True)
            r.cli.gs.dump(root/"request.json",{"test":"request"})
            r.cli.gs.dump(payload/"result.json",{"test":"result"})
            r.cli.gs.dump(root/"manifest.json",{"source_version":{"repository_commit_sha":"a"*40}})
            a=r.cli.digest(root/"request.json");b=r.cli.digest(payload/"result.json")
            v=dict(kind="femm_shell_network_thermal",result_path="payload/final/result.json",request_sha256=a,result_sha256=b)
            generator=dict(repository_commit_sha="b"*40,working_tree_dirty=True)
            def render(meta,raw,source,relative,target,sha,payload,images):
                self.assertEqual(meta["request_sha256"],a)
                self.assertEqual(meta["result_sha256"],b)
                self.assertEqual(meta["source_commit_sha"],"a"*40)
                self.assertEqual(sha,generator["repository_commit_sha"])
                self.assertEqual(meta["generator_tree_state"],"имелись локальные изменения")
                target.write_bytes(b"mock report")
            renderer=types.SimpleNamespace(render=render)
            with patch.object(r.cli,"verify",return_value=v),patch.object(r.cli,"source_version",return_value=generator) as source_version,patch.object(r,"check_pdf",return_value=8),patch.dict(sys.modules,{"report_pdf":types.SimpleNamespace(),"report_shell_network_thermal":renderer}):
                m=r.build(root)
            self.assertEqual(m["result_sha256"],b)
            self.assertEqual(m["report_sha256"],r.cli.digest(root/"report.pdf"))
            self.assertEqual(m["source_version"],{"repository_commit_sha":"a"*40})
            self.assertEqual(m["generator_version"],generator)
            source_version.assert_called_once_with()
