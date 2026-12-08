import json
from pathlib import Path
import sys
import tempfile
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
