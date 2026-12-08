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

    def test_coupled_mode_manual_prepare_and_consent(self):
        raw=(ROOT/u.COUPLED_EXAMPLE).read_text(encoding="utf-8")
        for consent in ("true","false"):
            with tempfile.TemporaryDirectory() as d,patch.dict("os.environ",{"GITHUB_EVENT_NAME":"workflow_dispatch","IPB_JOB_JSON":raw,"IPB_PUBLISH":consent,"GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1","GITHUB_SHA":"a"*40}):
                out=Path(d)/"bundle";u.prepare(out)
                intent,request=u.validate_intent(out,u.identity(123,1,"a"*40))
                self.assertEqual(request,json.loads(raw))
                self.assertEqual(intent["kind"],"femm_shell_network_thermal")
                self.assertEqual(intent["publish_result"],consent=="true")

    def test_coupled_push_never_publishes(self):
        with tempfile.TemporaryDirectory() as d,patch.dict("os.environ",{"GITHUB_EVENT_NAME":"push","IPB_COUPLED_SMOKE":"true","IPB_RETURN_THERMAL_SMOKE":"false","IPB_JOB_JSON":"","IPB_PUBLISH":"true","GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1","GITHUB_SHA":"a"*40}):
            out=Path(d)/"bundle";u.prepare(out)
            intent,request=u.validate_intent(out,u.identity(123,1,"a"*40))
            self.assertEqual(intent["kind"],"femm_shell_network_thermal")
            self.assertFalse(intent["publish_result"])

    def test_coupled_archive_route(self):
        run=dict(id=123,head_sha="a"*40)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calc=root/"calculation";calc.mkdir()
            req=json.loads((ROOT/u.COUPLED_EXAMPLE).read_text())
            u.cli.gs.dump(calc/"request.json",req)
            with patch.object(p.pnt,"publish_cases") as publish:
                self.assertEqual(p.publish_verified(run,root,calc,p.pnt.KIND,req,"a/b"),"network-thermal")
                publish.assert_called_once_with(run,[("user",calc)],root/"studies/shell-network-thermal","a/b")

    def test_return_thermal_manual_and_push_consent(self):
        raw=(ROOT/u.RETURN_THERMAL_EXAMPLE).read_text(encoding="utf-8")
        for event,consent in (("workflow_dispatch","true"),("workflow_dispatch","false"),("push","true")):
            with tempfile.TemporaryDirectory() as d,patch.dict("os.environ",{"GITHUB_EVENT_NAME":event,"IPB_JOB_JSON":raw,"IPB_PUBLISH":consent,"IPB_RETURN_THERMAL_SMOKE":"true","GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1","GITHUB_SHA":"a"*40}):
                out=Path(d)/"bundle";u.prepare(out)
                intent,request=u.validate_intent(out,u.identity(123,1,"a"*40))
                self.assertEqual(request,json.loads(raw))
                self.assertEqual(intent["kind"],p.pnt.RETURN_KIND)
                self.assertEqual(intent["publish_result"],event=="workflow_dispatch" and consent=="true")

    def test_return_thermal_archive_route(self):
        run=dict(id=123,head_sha="a"*40)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calc=root/"calculation";calc.mkdir()
            req=json.loads((ROOT/u.RETURN_THERMAL_EXAMPLE).read_text())
            u.cli.gs.dump(calc/"request.json",req)
            with patch.object(p.pnt,"publish_cases") as publish:
                self.assertEqual(p.publish_verified(run,root,calc,p.pnt.RETURN_KIND,req,"a/b"),"network-thermal")
                publish.assert_called_once_with(run,[("user",calc)],root/"studies/shell-network-thermal","a/b")
