import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
from source_provenance import exact_provenance, parse_source_url, source_created_at, source_url
import publish_results
import publish_unified


class SourceProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.run=dict(id=42,run_attempt=3,head_repository=dict(full_name="owner/repo"),
                      head_sha="a"*40,created_at="2026-12-09T01:02:03Z")
        self.url="https://github.com/owner/repo/actions/runs/42/attempts/3"

    def test_api_and_stored_identities_share_exact_attempt_url(self):
        for record in (self.run,
                       dict(run_id=42,run_attempt=3,repository="owner/repo"),
                       dict(workflow_run_id=42,workflow_run_attempt=3,repo="owner/repo"),
                       dict(id="run-42/attempt-3/user",run_id=42,run_attempt=3,
                            workflow_run_attempt=3,repository="owner/repo")):
            with self.subTest(record=record):self.assertEqual(source_url(record),self.url)
        self.assertEqual(source_url(42,3,repo="owner/repo"),self.url)
        self.assertEqual(parse_source_url(self.url),("owner/repo",42,3))
        self.assertEqual(source_url(42,repo="owner/repo"),self.url.split("/attempts/")[0])
        self.assertEqual(parse_source_url(source_url(42,repo="owner/repo")),("owner/repo",42,None))

    def test_conflicting_or_malformed_source_identity_is_rejected(self):
        changes=({"run_id":41},{"run_id":42,"id":False},{"workflow_run_id":False},{"workflow_run_attempt":2},
                 {"run_attempt":"3"},{"run_attempt":True},{"run_attempt":0},
                 {"repo":"someone/else"},{"head_repository":{"full_name":"../repo"}})
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):source_url({**self.run,**change})
        for args in (dict(attempt=4),dict(repo="someone/else")):
            with self.subTest(args=args),self.assertRaises(ValueError):source_url(self.run,**args)
        for url in (self.url+"?attempt=3",self.url+"/",self.url.replace("https://","http://"),
                    self.url.replace("/42/","/042/"),self.url.replace("/attempts/3","/attempts/0")):
            with self.subTest(url=url),self.assertRaises(ValueError):parse_source_url(url)

    def test_source_timestamp_is_preserved_without_clock_fallback(self):
        self.assertEqual(source_created_at(self.run),self.run["created_at"])
        offset="2026-12-09T04:02:03+03:00"
        self.assertEqual(source_created_at(dict(created_at=offset)),offset)
        for value in ("2024-02-29T01:02:03.123Z","2026-12-09T01:02:03.000010-05:30"):
            self.assertEqual(source_created_at(dict(created_at=value)),value)
        for value in (None,True,"","2026-12-09","2026-12-09T01:02:03","not a date",
                      "2026-02-29T00:00:00Z","2026-12-09T01:02:03+00:60","20261209T010203Z",
                      "2026-12-09T01:02:03Z\n","2026-12-09T24:00:00Z"):
            with self.subTest(value=value),self.assertRaises(ValueError):source_created_at(dict(created_at=value))
        self.assertFalse(exact_provenance({}))
        self.assertTrue(exact_provenance(dict(source_provenance_version=2)))
        for version in (None,True,1,3,"2"):
            with self.subTest(version=version),self.assertRaises(ValueError):exact_provenance(dict(source_provenance_version=version))

    def record(self):
        return dict(schema="ipb-femm-result-v2",job=dict(electrical=dict(mode="bonded"),
                    solver=dict(mesh_mm=10)),result=dict(loss=123))

    def test_both_femm_publication_routes_save_api_date_and_exact_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for route in ("results","unified"):
                with self.subTest(route=route):
                    destination=root/route
                    record=self.record()
                    if route=="results":
                        publish_results.store_result(self.run,record,destination/"results")
                    else:
                        calc=destination/"calculation"
                        raw=calc/publish_unified.cli.RESULT_PATH["femm_harmonic"]
                        raw.parent.mkdir(parents=True)
                        publish_unified.cli.gs.dump(raw,record)
                        self.assertEqual(publish_unified.publish_verified(self.run,destination,calc,
                                         "femm_harmonic",record["job"],"owner/repo"),"femm")
                    saved=json.loads((destination/"results/run-42.json").read_text())
                    origin=saved["provenance"]
                    self.assertEqual(origin["source_run_url"],self.url)
                    self.assertEqual(origin["created_at"],self.run["created_at"])
                    self.assertEqual(origin["workflow_run_attempt"],3)
                    self.assertTrue(exact_provenance(origin))
                    self.assertEqual(source_url(origin),self.url)
                    self.assertEqual(saved["result"],record["result"])
                    entry=json.loads((destination/"results/index.json").read_text())["runs"][0]
                    self.assertEqual(entry["source_commit_sha"],self.run["head_sha"])
                    self.assertEqual(entry["source_provenance_version"],2)

    def test_legacy_femm_repeat_preserves_bytes_and_rejects_changed_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)
            record=self.record()
            old={**record,"provenance":dict(workflow_run_id=42,workflow_run_attempt=3,
                 source_commit_sha=self.run["head_sha"],source="GitHub Actions Windows FEMM 4.2",status="validated")}
            # Deliberately noncanonical formatting detects even a metadata-only rewrite.
            text=json.dumps(old,indent=3)+"\n"
            (out/"run-42.json").write_text(text)
            (out/"latest.json").write_text(text)
            publish_results.gs.dump(out/"index.json",dict(schema="ipb-results-index-v1",runs=[dict(
                run_id=42,run_attempt=3,path="results/run-42.json",mode="bonded",mesh_mm=10)]))
            before={path.name:path.read_bytes() for path in out.iterdir()}
            self.assertFalse(publish_results.store_result(self.run,record,out))
            self.assertEqual({path.name:path.read_bytes() for path in out.iterdir()},before)
            changed=copy.deepcopy(record);changed["result"]["loss"]+=1
            with self.assertRaisesRegex(AssertionError,"different result evidence"):
                publish_results.store_result(self.run,changed,out)
            self.assertEqual({path.name:path.read_bytes() for path in out.iterdir()},before)


    def test_femm_index_commit_is_independent_of_payload_and_cannot_be_downgraded(self):
        from source_provenance import check_femm_index_commit
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            publish_results.store_result(self.run,self.record(),out)
            p=json.loads((out/"run-42.json").read_text())["provenance"]
            e=json.loads((out/"index.json").read_text())["runs"][0]
            self.assertEqual(check_femm_index_commit(e,p),p)
            for mutation in ({"source_commit_sha":"b"*40},{"source_provenance_version":1},
                             {"workflow_run_attempt":2}):
                with self.assertRaises(ValueError):check_femm_index_commit(e,{**p,**mutation})
            for key in ("source_commit_sha","source_provenance_version"):
                changed=dict(e);del changed[key]
                with self.assertRaises(ValueError):check_femm_index_commit(changed,p)
            changed=dict(p);del changed["source_provenance_version"]
            with self.assertRaises(ValueError):check_femm_index_commit(e,changed)
            # A repeat may not silently accept altered indexed evidence.
            index=out/"index.json";bad={**e,"source_commit_sha":"b"*40}
            index.write_text(json.dumps({"schema":"ipb-results-index-v1","runs":[bad]}))
            before={f.name:f.read_bytes() for f in out.iterdir()}
            with self.assertRaises(ValueError):publish_results.store_result(self.run,self.record(),out)
            self.assertEqual({f.name:f.read_bytes() for f in out.iterdir()},before)


if __name__=="__main__":unittest.main()
