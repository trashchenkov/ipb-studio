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

    def test_exact_resume_attempt_survives_in_each_reused_case(self):
        from test_study_publication import run_meta
        run=run_meta("external-resume",47115651386,3)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);prev=root/"previous";target=root/"target"
            ext.prepare(target,"row","isolated")
            name=ext.key("row","isolated","base");folder=prev/name;folder.mkdir(parents=True)
            job=gs.read(target/name/"job.json")
            gs.dump(folder/"job.json",job);gs.dump(folder/"ipb_result.json",{"job":job})
            for filename in ["RESULTS.md","case_isolated.fem","case_isolated.lua",*[f"{k}_isolated.csv" for k in ("results","field","forces","circuits","external","mesh")]]:
                (folder/filename).write_text("test")
            with patch.object(resume.subprocess,"run"),patch.object(gs,"raw_probes"):
                self.assertEqual(resume.resume(prev,target,run["id"],run=run,repo="owner/repo"),[name])
            record=gs.read(target/name/"resume_provenance.json")
            self.assertEqual(record["reused_from_workflow_run_attempt"],3)
            self.assertEqual(record["source_commit_sha"],run["head_sha"])
            self.assertEqual(record["source_provenance"]["run_url"],"https://github.com/owner/repo/actions/runs/47115651386/attempts/3")
