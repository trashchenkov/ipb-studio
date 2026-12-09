import copy
import importlib.util
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import publish_unified as unified
import publish_network as network
import publish_distributed_thermal as distributed
import publish_shell_network_thermal as thermal

PDF_AVAILABLE=all(importlib.util.find_spec(m) for m in ("reportlab","matplotlib","numpy","scipy","PIL"))


def source_run(run_id=42,attempt=1):
    return dict(id=run_id,run_attempt=attempt,head_sha="a"*40,created_at="2026-12-09T00:00:00Z",
                head_branch="main",status="completed",conclusion="success",
                head_repository={"full_name":"trashchenkov/ipb-studio"})


def thermal_entry():
    return dict(id="run-42/user",path="run-42/user/result.json",run_id=42,run_attempt=1,case="user",
                kind=thermal.RETURN_KIND,status="validated",source_commit_sha="a"*40,
                created_at="2026-12-09T00:00:00Z",section_count=1,length_m=24,iterations=5,
                total_losses_W=1000,contact_losses_W=50,max_conductor_C=55,max_shell_C=45,
                max_return_C=50,return_losses_W=80,
                files_sha256={name:"b"*64 for name in thermal.expected_files(1,thermal.RETURN_KIND)})


class PublicationAttemptTests(unittest.TestCase):
    def test_femm_index_and_result_provenance_advance_together(self):
        entries=unified.cli.gs.read(ROOT/"results/index.json")["runs"]
        raw=next(obj for e in entries if not (obj:=unified.cli.gs.read(ROOT/e["path"])).get("requested_job"))
        request=raw["job"]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calc=root/"calculation";payload=calc/"payload";payload.mkdir(parents=True)
            unified.cli.gs.dump(payload/"ipb_result.json",raw)
            first=None
            for attempt in (1,1,2):
                run=source_run(attempt=attempt)
                unified.publish_verified(run,root,calc,"femm_harmonic",request,"trashchenkov/ipb-studio")
                index=root/"results/index.json";entry=unified.cli.gs.read(index)["runs"][0]
                published=unified.cli.gs.read(root/entry["path"])
                self.assertEqual(entry["run_attempt"],attempt)
                self.assertEqual(published["provenance"]["workflow_run_attempt"],attempt)
                self.assertEqual(published["result"],raw["result"])
                current=(index.read_bytes(),(root/entry["path"]).read_bytes())
                if attempt==1:
                    if first is not None:self.assertEqual(current,first)
                    first=current

    def test_distributed_attempt_is_saved_in_index_and_publication_provenance(self):
        base=ROOT/"studies/distributed-thermal"
        entry=unified.cli.gs.read(base/"index.json")["entries"][0]
        result=unified.cli.gs.read(base/entry["path"])["result"]
        request=result["requested_job"]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calc=root/"calculation"
            final=calc/"payload/final";final.mkdir(parents=True)
            (final/"thermal-field.npz").write_bytes(b"field fixture: physics replay mocked below")
            def render(*args):
                for name in ("temperature.png","metal-detail.png"):
                    shutil.copyfile(base/entry["id"]/name,args[-1]/name)
            with patch.object(distributed,"verify_fields",return_value=(result,(None,)*5,0.0)),patch.object(distributed.tf,"render",side_effect=render):
                for attempt in (1,1,2):
                    unified.publish_verified(source_run(attempt=attempt),root,calc,"femm_distributed_thermal",request,"trashchenkov/ipb-studio")
                    archive=root/"studies/distributed-thermal"
                    current=unified.cli.gs.read(archive/"index.json")["entries"][0]
                    published=unified.cli.gs.read(archive/current["path"])
                    self.assertEqual(current["run_attempt"],attempt)
                    self.assertEqual(published["provenance"]["run_attempt"],attempt)
                    self.assertEqual(published["result"],result)

    def test_network_duplicate_keeps_its_own_source_attempt(self):
        base=ROOT/"studies/networks"
        entry=next(e for e in network.gs.read(base/"index.json")["entries"] if e["kind"]=="shell")
        source=base/entry["path"];result=network.gs.read(source);request=result["requested_job"]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calc=root/"calculation";payload=calc/"payload";payload.mkdir(parents=True)
            shutil.copyfile(source,payload/"result.json")
            shutil.copyfile(source.parent/"REPORT.md",payload/"REPORT.md")
            network.gs.dump(payload/"requested-job.json",request)
            for k in range(1,len(result["sections"])+1):
                folder=payload/f"sections/{k:03d}";folder.mkdir(parents=True)
                shutil.copyfile(source.parent/f"section-{k:03d}.json",folder/"ipb_result.json")
            with patch.object(network.sn,"verify",return_value=result):
                for run in (source_run(42,1),source_run(42,2),source_run(43,2),source_run(43,2)):
                    unified.publish_verified(run,root,calc,"femm_shell_network",request,"trashchenkov/ipb-studio")
            archive=root/"studies/networks"
            records=network.check_index(network.gs.read(archive/"index.json"))
            by_run={e["run_id"]:e for e in records}
            self.assertEqual(len(records),3)
            by_id={e["id"]:e for e in records}
            self.assertEqual(by_id["run-42/attempt-1/user"]["run_attempt"],1)
            self.assertEqual(by_id["run-42/attempt-2/user"]["workflow_run_attempt"],2)
            self.assertEqual(by_run[43]["run_attempt"],2)
            self.assertEqual(by_run[43]["duplicate_of"],"run-42/attempt-1/user")
            self.assertEqual(by_id["run-42/attempt-2/user"]["duplicate_of"],"run-42/attempt-1/user")
            self.assertEqual((archive/by_run[43]["path"]).read_bytes(),source.read_bytes())
            before={str(p.relative_to(archive)):p.read_bytes() for p in archive.rglob("*") if p.is_file()}
            changed={**result,"test_changed_evidence":True};network.gs.dump(payload/"result.json",changed)
            with patch.object(network.sn,"verify",return_value=changed),self.assertRaisesRegex(AssertionError,"different evidence"):
                unified.publish_verified(source_run(43,2),root,calc,"femm_shell_network",request,"trashchenkov/ipb-studio")
            self.assertEqual({str(p.relative_to(archive)):p.read_bytes() for p in archive.rglob("*") if p.is_file()},before)

    def test_thermal_legacy_same_attempt_is_noop_and_new_attempt_preserves_it(self):
        request=unified.cli.gs.read(ROOT/"femm/acceptance_cases/return-thermal-custom.json")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calc=root/"calculation";calc.mkdir()
            unified.cli.gs.dump(calc/"request.json",request)
            unified.cli.gs.dump(calc/"manifest.json",{"source_version":{"repository_commit_sha":"a"*40}})
            source=calc/unified.cli.RESULT_PATH[thermal.RETURN_KIND];source.parent.mkdir(parents=True)
            source.write_bytes(b'{"test":"already verified calculation"}\n')
            base=root/"studies/shell-network-thermal";folder=base/"run-42/user";folder.mkdir(parents=True)
            entry=thermal_entry()
            for name in entry["files_sha256"]:
                target=folder/name;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(b"original archived evidence")
                entry["files_sha256"][name]=unified.cli.digest(target)
            for name,path in (("request.json",calc/"request.json"),("result.json",source)):
                shutil.copyfile(path,folder/name);entry["files_sha256"][name]=unified.cli.digest(path)
            index=base/"index.json";unified.cli.gs.dump(index,dict(schema=thermal.INDEX,entries=[entry]))
            before={str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob("*") if p.is_file()}
            verified=dict(kind=thermal.RETURN_KIND,request_sha256=unified.cli.digest(calc/"request.json"),
                          result_sha256=unified.cli.digest(source))
            def build(run,name,calc,stage):
                new=copy.deepcopy(entry);new.update(id=f"run-42/attempt-{run['run_attempt']}/user",
                    run_attempt=run["run_attempt"],workflow_run_attempt=run["run_attempt"])
                new["path"]=new["id"]+"/result.json"
                shutil.copytree(folder,stage/new["id"])
                return new
            with patch.object(thermal.cli,"verify",return_value=verified),patch.object(thermal,"read_publication",return_value={}) as read,patch.object(thermal,"build_case",side_effect=build) as build_mock:
                old=index.read_bytes()
                self.assertEqual(unified.publish_verified(source_run(),root,calc,thermal.RETURN_KIND,request,"trashchenkov/ipb-studio"),"network-thermal")
                read.assert_called_once();build_mock.assert_not_called()
                self.assertEqual(index.read_bytes(),old)
                unified.publish_verified(source_run(attempt=2),root,calc,thermal.RETURN_KIND,request,"trashchenkov/ipb-studio")
                build_mock.assert_called_once()
                self.assertEqual({str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob("*") if p.is_file()},before)
                records=thermal.check_index(thermal.gs.read(index))
                self.assertEqual([e["id"] for e in records],["run-42/attempt-2/user","run-42/user"])
                self.assertEqual(records[0]["workflow_run_attempt"],2)
                # Same-attempt re-publication reads and validates the existing
                # PDF/fields without rendering a new PDF or changing bytes.
                complete={str(p.relative_to(base)):p.read_bytes() for p in base.rglob("*") if p.is_file()}
                unified.publish_verified(source_run(attempt=2),root,calc,thermal.RETURN_KIND,request,"trashchenkov/ipb-studio")
                self.assertEqual({str(p.relative_to(base)):p.read_bytes() for p in base.rglob("*") if p.is_file()},complete)
                verified["result_sha256"]="c"*64
                with self.assertRaisesRegex(AssertionError,"different evidence"):
                    unified.publish_verified(source_run(attempt=2),root,calc,thermal.RETURN_KIND,request,"trashchenkov/ipb-studio")
                self.assertEqual({str(p.relative_to(base)):p.read_bytes() for p in base.rglob("*") if p.is_file()},complete)

    def test_unknown_legacy_attempt_is_preserved_without_being_relabelled(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"archive";out.mkdir();old=thermal_entry();del old["run_attempt"]
            folder=out/old["id"];folder.mkdir(parents=True);(folder/"report.pdf").write_bytes(b"legacy PDF")
            thermal.gs.dump(out/"index.json",dict(schema=thermal.INDEX,entries=[old]))
            def build(run,name,calc,stage):
                e=copy.deepcopy(old);e.update(id="run-42/attempt-1/user",path="run-42/attempt-1/user/result.json",
                                              run_attempt=1,workflow_run_attempt=1)
                target=stage/e["id"];target.mkdir(parents=True);(target/"report.pdf").write_bytes(b"attempt 1 PDF")
                return e
            with patch.object(thermal,"build_case",side_effect=build):
                thermal.publish_cases(source_run(),[("user",Path("unused"))],out,"trashchenkov/ipb-studio")
            records=thermal.check_index(thermal.gs.read(out/"index.json"))
            legacy=next(e for e in records if e["id"]==old["id"])
            self.assertNotIn("run_attempt",legacy);self.assertNotIn("workflow_run_attempt",legacy)
            self.assertEqual((folder/"report.pdf").read_bytes(),b"legacy PDF")

    def test_optional_attempt_is_a_positive_integer_and_legacy_entries_still_validate(self):
        n=dict(id="run-42/user",path="run-42/user/result.json",run_id=42,case="user",kind="shell",status="validated",
               source_commit_sha="a"*40,result_sha256="b"*64,section_count=1,length_m=24,total_losses_W=1000)
        t=thermal_entry();del t["run_attempt"]
        for validate,entry in ((network.entry_valid,n),(thermal.entry_valid,t)):
            self.assertEqual(validate(entry),entry)
            validate({**entry,"run_attempt":2})
            for invalid in (0,-1,True,1.5,"2"):
                with self.subTest(validate=validate.__module__,invalid=invalid),self.assertRaises(AssertionError):
                    validate({**entry,"run_attempt":invalid})

    @unittest.skipUnless(PDF_AVAILABLE,"PDF build workflow")
    def test_pdf_provenance_rejects_an_index_relabelled_to_another_attempt(self):
        import report_pdf as pdf
        e=copy.deepcopy(pdf.read(ROOT/"results/index.json")["runs"][0]);raw=pdf.read(ROOT/e["path"])
        e["run_attempt"]=1;raw["provenance"]["workflow_run_attempt"]=1;pdf.prepare_femm(raw,e)
        with self.assertRaisesRegex(ValueError,"attempt mismatch"):
            pdf.prepare_femm(raw,{**e,"run_attempt":2})
        base=ROOT/"studies/distributed-thermal"
        e=copy.deepcopy(pdf.read(base/"index.json")["entries"][0]);raw=pdf.read(base/e["path"])
        e["run_attempt"]=1;raw["provenance"]["run_attempt"]=1;pdf.prepare_distributed(raw,e)
        with self.assertRaisesRegex(ValueError,"attempt mismatch"):
            pdf.prepare_distributed(raw,{**e,"run_attempt":2})


if __name__=="__main__":
    unittest.main()
