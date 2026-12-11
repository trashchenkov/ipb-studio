import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import web_gateway as w
import cloud_launch as c

class GatewayTests(unittest.TestCase):
    def test_real_preflight_and_durable_dedup(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            def send(pre,payload):
                calls.append(payload)
                return c.receipt_from_response(pre,dict(workflow_run_id=123,html_url=c.URL+"123",run_url="https://api.github.com/repos/"+c.REPO+"/actions/runs/123"))
            db=Path(d)/"journal.db"
            raw=(Path(__file__).resolve().parents[1]/"femm/parameter_cases/small-bonded-mixed-shell.json").read_text()
            body=dict(id="a"*32,job_json=raw,publish_result=False,public_confirmed=True)
            g=w.Gateway(db,"s"*32,"http://127.0.0.1:8765",sender=send)
            receipt=g.launch(body)
            self.assertEqual(receipt["request_sha256"],hashlib.sha256(raw.encode()).hexdigest())
            self.assertEqual(g.launch(dict(body,id="b"*32)),receipt)
            g.db.close()
            g=w.Gateway(db,"s"*32,"http://127.0.0.1:8765",sender=send)
            self.assertEqual(g.launch(body),receipt)
            with self.assertRaises(w.Rejected):g.launch(dict(body,job_json=raw+" "))
            self.assertEqual(len(calls),1)
            g.db.close()
    def test_http_origin_auth_consent_and_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);site=root/"site";site.mkdir();(site/"index.html").write_text("IPB")
            calls=[]
            def fail(*a):calls.append(a);raise RuntimeError("unknown")
            g=w.Gateway(root/"db","s"*32,"http://127.0.0.1:0",sender=fail,prepare=lambda *a:({},{}))
            http=ThreadingHTTPServer(("127.0.0.1",0),w.handler(g,site))
            g.origin="http://127.0.0.1:"+str(http.server_port)
            th=threading.Thread(target=http.serve_forever,daemon=True);th.start()
            try:
                body=dict(id="a"*32,job_json="{}",publish_result=False,public_confirmed=True)
                def post(origin=g.origin,token="s"*32,value=body):
                    req=Request(g.origin+"/api/launch",data=json.dumps(value).encode(),headers={"Origin":origin,"Authorization":"Bearer "+token,"Content-Type":"application/json"})
                    try:
                        with urlopen(req,timeout=5) as r:return r.status
                    except HTTPError as e:return e.code
                self.assertEqual(post(origin="https://evil.invalid"),403)
                self.assertEqual(post(token="wrong"),401)
                self.assertEqual(post(value=dict(body,public_confirmed=False)),400)
                self.assertEqual(post(),502)
                self.assertEqual(post(value=dict(body,id="b"*32)),409)
                self.assertEqual(len(calls),1)
            finally:http.shutdown();http.server_close();th.join();g.db.close()

    def test_confirmed_receipt_survives_update_failure_and_retries_only_storage(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            raw='{"schema":"test"}'
            def prepare(raw,publish):
                return dict(kind="femm_harmonic",publish_result=publish,request_sha256=hashlib.sha256(raw).hexdigest(),request_bytes=len(raw)),{}
            def send(pre,payload):
                calls.append(payload)
                return c.receipt_from_response(pre,dict(workflow_run_id=123,html_url=c.URL+"123",run_url="https://api.github.com/repos/"+c.REPO+"/actions/runs/123"))
            db=Path(d)/"journal.db"
            body=dict(id="a"*32,job_json=raw,publish_result=False,public_confirmed=True)
            g=w.Gateway(db,"s"*32,"http://127.0.0.1:8765",sender=send,prepare=prepare)
            # Real SQLite trigger causes a write error, rather than a
            # mocked successful transaction or an artificial receipt.
            g.db.execute("CREATE TRIGGER fail_receipt BEFORE UPDATE ON dispatches BEGIN SELECT RAISE(ABORT,'write failed'); END")
            g.db.commit()
            receipt=g.launch(body)
            self.assertIsNone(g.db.execute("SELECT receipt FROM dispatches").fetchone()[0])
            self.assertEqual(g.launch(body),receipt)
            self.assertEqual(g.launch(dict(body,id="b"*32)),receipt)
            with self.assertRaises(w.Rejected):g.launch(dict(body,job_json=raw+" "))
            self.assertEqual(len(calls),1)
            g.db.execute("DROP TRIGGER fail_receipt");g.db.commit()
            self.assertEqual(g.launch(dict(body,id="b"*32)),receipt)
            self.assertFalse(g.confirmed_pending)
            self.assertEqual(json.loads(g.db.execute("SELECT receipt FROM dispatches").fetchone()[0]),receipt)
            g.db.close()
            g=w.Gateway(db,"s"*32,"http://127.0.0.1:8765",sender=send,prepare=prepare)
            self.assertEqual(g.launch(body),receipt)
            self.assertEqual(len(calls),1)
            g.db.close()

    def test_port_zero_uses_actual_bound_origin(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);site=root/"site";site.mkdir()
            (site/"index.html").write_text("IPB");(site/"site-release.json").write_text("{}")
            origins=[]
            original=w.handler
            def capture(gateway,site):
                cls=original(gateway,site)
                origins.append(gateway)
                return cls
            def check(http):
                origin="http://127.0.0.1:"+str(http.server_port)
                self.assertEqual(origins[0].origin,origin)
                self.assertGreater(http.server_port,0)
            with patch.object(w,"handler",side_effect=capture),patch.object(w.ThreadingHTTPServer,"serve_forever",autospec=True,side_effect=check),patch.object(sys,"argv",["gateway","--site",str(site),"--database",str(root/"db"),"--port","0"]),patch.dict(w.os.environ,{"IPB_OPERATOR_SECRET":"s"*32}),patch.object(w.os,"umask"):
                w.main()
            origins[0].db.close()
