import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import geometry_study as gs
import external_field_study as ext
import resume_external_field as resume

class ResumeTest(unittest.TestCase):
    def test_exact_complete_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);prev=root/"previous";target=root/"target"
            ext.prepare(target,"row","isolated")
            for state in ("base","air125","air62"):
                name=ext.key("row","isolated",state)
                p=prev/name;p.mkdir(parents=True)
                job=gs.read(target/name/"job.json")
                if state=="air125":job["solver"]["mesh_mm"]=4
                gs.dump(p/"job.json",job);gs.dump(p/"ipb_result.json",{"job":job})
                for name2 in ["RESULTS.md","case_isolated.fem","case_isolated.lua",*[f"{k}_isolated.csv" for k in ("results","field","forces","circuits","external","mesh")]]:
                    if state=="air62" and name2=="mesh_isolated.csv":continue
                    (p/name2).write_text("test")
            with patch.object(resume.subprocess,"run"),patch.object(gs,"raw_probes"):
                reused=resume.resume(prev,target,47115651386)
            self.assertEqual(reused,[ext.key("row","isolated","base")])
            self.assertEqual(gs.read(target/reused[0]/"resume_provenance.json")["reused_from_workflow_run_id"],47115651386)
            self.assertFalse((target/ext.key("row","isolated","air125")/"ipb_result.json").exists())
