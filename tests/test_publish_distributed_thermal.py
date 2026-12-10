import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import publish_distributed_thermal as p

class PublishContract(unittest.TestCase):
    def setUp(self):
        self.run=dict(name=p.NAME,status="completed",conclusion="success",
                      head_branch="main",head_repository={"full_name":"owner/repo"},
                      event="push",head_sha="a"*40,id=42)
    def test_trusted_run(self):
        self.assertEqual(p.check_run(self.run,"owner/repo"),42)
        for changes in ({"event":"pull_request"},{"head_branch":"other"},{"conclusion":"failure"},
                        {"head_repository":{"full_name":"other/repo"}},{"head_sha":"bad"}):
            with self.subTest(changes=changes),self.assertRaises(AssertionError):
                p.check_run({**self.run,**changes},"owner/repo")
    def test_input_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inputs=root/"inputs";inputs.mkdir()
            for name in p.KNOWN:p.gs.dump(inputs/(name+".json"),{})
            self.assertEqual(p.expected_cases(self.run,root),sorted(p.KNOWN))
            for name in p.KNOWN-p.LEGACY:(inputs/(name+".json")).unlink()
            self.assertEqual(p.expected_cases(self.run,root),sorted(p.LEGACY))
            for name in p.LEGACY:(inputs/(name+".json")).unlink()
            p.gs.dump(inputs/"user.json",{})
            with self.assertRaises(AssertionError):p.expected_cases(self.run,root)
            self.assertEqual(p.expected_cases({**self.run,"event":"workflow_dispatch"},root),["user"])
    def test_compare(self):
        p.compare({"x":[1.,2.]},{"x":[1.+1e-8,2.]})
        for bad in ({"x":[1.01,2.]},{"x":[float("nan"),2.]},{"y":[1.,2.]},{"x":[True,2.]}):
            with self.subTest(bad=bad),self.assertRaises(AssertionError):p.compare({"x":[1.,2.]},bad)


class ImmutableReplay(unittest.TestCase):
    """Exercise publication identity around an explicitly mocked solver boundary."""
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name);self.out=self.root/"archive";self.final=self.root/"final";self.final.mkdir()
        self.field=b"source field fixture: numerical solver is mocked in this unit test"
        (self.final/"thermal-field.npz").write_bytes(self.field)
        original=Path(__file__).resolve().parents[1]/"studies/distributed-thermal"
        old=p.gs.read(original/"index.json")["entries"][0]
        self.result=p.gs.read(original/old["path"])["result"]
        self.request=self.result["requested_job"]
        self.run=dict(id=987705,run_attempt=1,head_sha=old["source_commit_sha"],name=p.NAME,
                      created_at="2026-12-09T03:04:05Z",head_repository={"full_name":"trashchenkov/ipb-studio"})
        self.cases=[("user",self.request,self.final,self.root/"raw")]
        def render(*args):
            for name in ("temperature.png","metal-detail.png"):
                shutil.copyfile(original/old["id"]/name,args[-1]/name)
        self.renderer=patch.object(p.tf,"render",side_effect=render).start()
        self.replay=patch.object(p,"verify_fields",return_value=(self.result,(None,)*5,3.751665644813329e-12)).start()
        self.addCleanup(patch.stopall)
        self.publish()
        self.entry=p.gs.read(self.out/"index.json")["entries"][0]
        self.folder=self.out/self.entry["id"]

    def publish(self):
        return p.publish_cases(self.run,self.cases,self.out,"trashchenkov/ipb-studio")

    def snapshot(self):
        return {f.relative_to(self.out).as_posix():f.read_bytes()for f in self.out.rglob("*")if f.is_file()}

    def rewrite_archive(self,entry,provenance):
        # Keep the public JSON, report, index and hashes in agreement.
        payload={"result.json":p.encoded_json(dict(schema=p.PUBLICATION_SCHEMA,provenance=provenance,result=self.result)),
                 "REPORT.md":p.report(self.result,provenance).encode("utf-8")}
        for name,data in payload.items():
            (self.out/entry["id"]/name).write_bytes(data)
            entry["files_sha256"][name]=p.digest(data)
        p.atomic_json(self.out/"index.json",dict(schema=p.INDEX_SCHEMA,entries=[entry]))

    def test_consistent_rewrites_cannot_forge_attempt_url_or_creation_timestamp(self):
        original=p.gs.read(self.folder/"result.json")["provenance"]
        url=original["run_url"]
        for changes in ({"run_url":url.split("/attempts/")[0]},
                        {"run_url":url.replace("/attempts/1","/attempts/2")},
                        {"run_url":url.replace("987705","987706")},
                        {"run_url":url.replace("trashchenkov","other")},
                        {"source_run_url":url+"?other"},
                        {"created_at":"2026-02-30T12:34:56Z"},
                        {"created_at":"2026-12-09T03:04:05"},
                        {"source_provenance_version":2.0}):
            with self.subTest(changes=changes):
                entry={**copy.deepcopy(self.entry),**changes}
                self.rewrite_archive(entry,{**original,**changes})
                before=self.snapshot()
                with self.assertRaises((AssertionError,ValueError)):p.read_publication(self.out,entry)
                # Even a new attempt must not publish a malformed index unchanged.
                with self.assertRaises((AssertionError,ValueError)):
                    p.publish_cases({**self.run,"run_attempt":2},self.cases,self.out,"trashchenkov/ipb-studio")
                self.assertEqual(self.snapshot(),before)

    def test_republish_compares_valid_timestamp_to_source_run(self):
        entry=copy.deepcopy(self.entry)
        provenance=p.gs.read(self.folder/"result.json")["provenance"]
        entry["created_at"]=provenance["created_at"]="2026-12-09T03:04:06Z"
        self.rewrite_archive(entry,provenance)
        before=self.snapshot()
        with self.assertRaisesRegex(AssertionError,"identity cannot change"):self.publish()
        with self.assertRaisesRegex(AssertionError,"source date"):
            p.publish_cases({**self.run,"run_attempt":2},self.cases,self.out,"trashchenkov/ipb-studio")
        self.assertEqual(self.snapshot(),before)

    def test_payload_only_conflicting_id_and_stripped_version_are_rejected(self):
        provenance=p.gs.read(self.folder/"result.json")["provenance"]
        entry=copy.deepcopy(self.entry)
        self.rewrite_archive(entry,{**provenance,"workflow_run_id":987706})
        with self.assertRaises((AssertionError,ValueError)):p.read_publication(self.out,entry)
        for record in (entry,provenance):record.pop("source_provenance_version")
        self.rewrite_archive(entry,provenance)
        with self.assertRaises(AssertionError):p.read_publication(self.out,entry)

    def test_legacy_path_and_base_run_link_remain_readable(self):
        provenance=p.gs.read(self.folder/"result.json")["provenance"]
        entry=copy.deepcopy(self.entry)
        for record in (entry,provenance):
            record.pop("source_provenance_version")
            record.pop("workflow_run_attempt")
            record.update(id="run-987705/user",path="run-987705/user/result.json")
        entry.pop("run_url")
        provenance["run_url"]=provenance["run_url"].split("/attempts/")[0]
        self.folder.rename(self.out/entry["id"])
        self.rewrite_archive(entry,provenance)
        self.assertEqual(p.read_publication(self.out,entry)["provenance"],provenance)

    def test_changed_replay_diagnostic_preserves_every_archived_byte_without_rendering(self):
        before=self.snapshot();self.renderer.reset_mock();self.replay.reset_mock()
        self.replay.return_value=(self.result,(None,)*5,0.0)
        self.publish()
        self.replay.assert_called_once();self.renderer.assert_not_called()
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(p.read_publication(self.out,self.entry)["provenance"]["final_field_replay_max_K"],3.751665644813329e-12)

    def test_every_published_file_is_checked_and_tampering_is_never_repaired(self):
        for name in sorted(p.PAYLOAD_FILES):
            with self.subTest(file=name):
                path=self.folder/name;original=path.read_bytes();path.write_bytes(original+b"tampered")
                before=self.snapshot()
                with self.assertRaisesRegex(AssertionError,"archive hash mismatch"):
                    self.publish()
                self.assertEqual(self.snapshot(),before)
                path.write_bytes(original)

    def test_changed_source_field_is_refused_after_independent_replay(self):
        before=self.snapshot();self.replay.reset_mock();self.renderer.reset_mock()
        (self.final/"thermal-field.npz").write_bytes(self.field+b"changed source bytes")
        with self.assertRaisesRegex(AssertionError,"different published evidence"):
            self.publish()
        self.replay.assert_called_once();self.renderer.assert_not_called()
        self.assertEqual(self.snapshot(),before)

    def test_absent_partial_and_wrong_manifests_fail_closed(self):
        original=(self.out/"index.json").read_bytes()
        for key in p.INTEGRITY_FIELDS:
            for replacement in (None,{}, {"result.json":"0"*64}):
                with self.subTest(key=key,replacement=replacement):
                    index=json.loads(original)
                    if replacement is None:index["entries"][0].pop(key)
                    else:index["entries"][0][key]=replacement
                    p.atomic_json(self.out/"index.json",index);before=self.snapshot()
                    with self.assertRaises(AssertionError):self.publish()
                    self.assertEqual(self.snapshot(),before)
        (self.out/"index.json").write_bytes(original)
