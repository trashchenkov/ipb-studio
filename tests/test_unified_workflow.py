import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import unified_workflow as u
import publish_unified as p

class UnifiedWorkflowTests(unittest.TestCase):
    def test_strict_json(self):
        for raw in (b"",b'{"x":1,"x":2}',b'{"x":NaN}',b'{"x":Infinity}',b" "*60001):
            with self.subTest(raw=raw[:50]),self.assertRaises(ValueError):u.parse_request(raw)
    def test_intent_hash_and_consent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);raw=(ROOT/u.EXAMPLE).read_bytes()
            (root/"input.json").write_bytes(raw)
            ident=u.identity(123,1,"a"*40)
            intent=dict(schema=u.SCHEMA,**ident,event="workflow_dispatch",publish_result=False,
                        kind="femm_harmonic",request_sha256=u.cli.digest(root/"input.json"))
            u.cli.gs.dump(root/"intent.json",intent)
            self.assertEqual(u.validate_intent(root,ident)[0],intent)
            for change in ({"publish_result":"true"},{"event":"push","publish_result":True},{"run_attempt":2},{"kind":"femm_return_network"}):
                u.cli.gs.dump(root/"intent.json",{**intent,**change})
                with self.subTest(change=change),self.assertRaises(AssertionError):u.validate_intent(root,ident)
            u.cli.gs.dump(root/"intent.json",intent);(root/"input.json").write_bytes(raw+b" ")
            with self.assertRaises(AssertionError):u.validate_intent(root,ident)
    def test_privileged_run_is_only_successful_manual_main(self):
        r=dict(name=u.NAME,status="completed",conclusion="success",event="workflow_dispatch",
               head_branch="main",head_repository={"full_name":"a/b"},id=123,run_attempt=2,head_sha="b"*40)
        self.assertEqual(p.check_run(r,"a/b"),u.identity(123,2,"b"*40))
        for c in ({"event":"push"},{"head_branch":"test"},{"conclusion":"failure"},{"head_repository":{"full_name":"c/d"}},{"name":"another workflow"}):
            with self.subTest(c=c),self.assertRaises(AssertionError):p.check_run({**r,**c},"a/b")
    def test_consent_false_never_routes_to_public_archive(self):
        run=dict(name=u.NAME,status="completed",conclusion="success",event="workflow_dispatch",
                 head_branch="main",head_repository={"full_name":"a/b"},id=123,run_attempt=2,head_sha="b"*40)
        with patch.object(u,"validate_proof",return_value=({"event":"workflow_dispatch","publish_result":False},{},{"kind":"femm_harmonic"})),patch.object(p,"publish_verified") as route:
            self.assertIsNone(p.publish(run,Path("unused"),Path("unused"),Path("unused"),"a/b"))
            route.assert_not_called()

    def test_local_pilot_cannot_enter_unified_cloud_workflow(self):
        import shell_network_thermal as nt
        raw=json.dumps({"schema":nt.SCHEMA})
        with tempfile.TemporaryDirectory() as d,patch.dict("os.environ",{"GITHUB_EVENT_NAME":"workflow_dispatch","IPB_JOB_JSON":raw,"IPB_PUBLISH":"true"}):
            out=Path(d)/"bundle"
            with self.assertRaisesRegex(ValueError,"local-only"):u.prepare(out)
            self.assertFalse(out.exists())
