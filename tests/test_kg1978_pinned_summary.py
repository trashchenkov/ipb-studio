import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),"Dedicated summary")
class PinnedSummaryTests(unittest.TestCase):
    def test_failed_parent_does_not_allow_failed_job(self):
        import openfoam_kg1978_pinned_summary as m
        source,jid,*_=m.PINS["fine"]
        rid,sha,name,path,conclusion=source
        run=dict(id=rid,run_attempt=1,head_sha=sha,name=name,path=path,head_branch="main",
                 head_repository=dict(full_name=m.REPO,id=42),event="push",status="completed",conclusion=conclusion)
        m.check_source(run,m.REPO,source)
        with self.assertRaises(ValueError):m.check_source(dict(run,run_attempt=2),m.REPO,source)
        steps=[dict(name="Run actions/upload-artifact@v4",conclusion="success") for _ in range(2)]
        job=dict(id=jid,name="solve (fine)",status="completed",conclusion="success",steps=steps)
        m.check_producer([job],"fine",jid)
        with self.assertRaises(ValueError):m.check_producer([dict(job,conclusion="failure")],"fine",jid)
        with self.assertRaises(ValueError):m.check_producer([dict(job,steps=steps[:1])],"fine",jid)
    def test_exact_artifact(self):
        import openfoam_kg1978_pinned_summary as m
        source,jid,name,aid,digest=m.PINS["fine"]
        run=dict(id=source[0],head_sha=source[1],head_repository=dict(id=42),
                 run_started_at="2026-12-11T08:00:00Z",updated_at="2026-12-11T10:00:00Z")
        a=dict(id=aid,name=name,digest="sha256:"+digest,expired=False,created_at="2026-12-11T09:00:00Z",
               workflow_run=dict(id=source[0],head_sha=source[1],head_branch="main",head_repository_id=42))
        self.assertEqual(m.check_artifact([a],run,name,aid,digest),a)
        for b in (dict(a,digest="sha256:"+"0"*64),dict(a,id=aid+1),dict(a,created_at=run["run_started_at"])):
            with self.assertRaises(ValueError):m.check_artifact([b],run,name,aid,digest)
