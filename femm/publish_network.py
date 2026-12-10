#!/usr/bin/env python3
"""Publish verified arbitrary-geometry networks, not imported untrusted files."""
import argparse
import hashlib
import math
from pathlib import Path
import re
import shutil
import tempfile

import archive_attempts as aa
import geometry_study as gs
import shell_network as sn
import return_network as rn
import shell_connection_study as sc
import shell_intermediate_study as si
import segmented_return_study as sr
from publish_distributed_thermal import compare
from source_provenance import SOURCE_PROVENANCE_VERSION, exact_provenance, source_created_at, source_url

INDEX="ipb-network-index-v1"
WORKFLOWS={
    "IPB arbitrary-geometry shell network":("shell",{"circular-custom","angles-triangle-mixed"}),
    "IPB arbitrary-geometry metallic return network":("return",{"circular-open-middle","angles-one-attachment","angles-all-stations"}),
}

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def check_run(run,repo):
    assert run["name"] in WORKFLOWS and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert run["event"] in ("push","workflow_dispatch")
    assert type(run["id"]) is int and run["id"]>0 and re.fullmatch(r"[a-f0-9]{40}",run["head_sha"])
    aa.source_attempt(run,required=True)
    return WORKFLOWS[run["name"]][0]

def expected_cases(run,source):
    known=WORKFLOWS[run["name"]][1]
    names={p.stem for p in (source/"inputs").glob("*.json")}
    assert names==known or names=={"user"} and run["event"]=="workflow_dispatch"
    return sorted(names)

def entry_valid(e):
    ident=aa.validate_entry_identity(e)
    if exact_provenance(e):
        attempt=aa.source_attempt(e,required=True)
        assert ident==aa.identity(e["run_id"],attempt,e["case"]), "Network attempt path mismatch"
        assert "run_attempt" in e and "workflow_run_attempt" in e, "Missing network attempt"
        assert isinstance(e.get("repository"),str), "Missing network source repository"
        source_created_at(e)
        expected=source_url(e)
        assert e.get("source_run_url")==expected and e.get("run_url",expected)==expected, "Network source attempt URL mismatch"
    else:
        # The legacy index has no stored repository or source URL. Do not
        # silently downgrade a partially stripped attempt-specific record.
        assert not {"repository","source_run_url","run_url"}.intersection(e), "Missing network provenance version"
        if "created_at" in e:source_created_at(e)
    assert e["kind"] in ("shell","return") and e["status"]=="validated"
    assert re.fullmatch(r"[a-f0-9]{40}",e["source_commit_sha"]) and re.fullmatch(r"[a-f0-9]{64}",e["result_sha256"])
    assert type(e["section_count"]) is int and 1<=e["section_count"]<=6
    assert type(e["length_m"]) in (int,float) and math.isfinite(e["length_m"]) and 0<e["length_m"]<=10000
    assert type(e["total_losses_W"]) in (int,float) and math.isfinite(e["total_losses_W"]) and e["total_losses_W"]>=0
    if "duplicate_of" in e:
        assert isinstance(e["duplicate_of"],str) and e["duplicate_of"]!=ident
        assert aa.IDENTITY.fullmatch(e["duplicate_of"])
    return e

def check_index(index):
    assert index["schema"]==INDEX
    entries=[entry_valid(e) for e in index["entries"]]
    assert len({e["id"] for e in entries})==len(entries)
    by_id={e["id"]:e for e in entries}
    for e in entries:
        if "duplicate_of" in e:
            assert e["duplicate_of"] in by_id, "Missing original publication"
            original=by_id[e["duplicate_of"]]
            assert "duplicate_of" not in original
            assert (e["kind"],e["result_sha256"])==(original["kind"],original["result_sha256"])
    return entries

def classify_duplicates(entries):
    """One visible result per content hash, with all run IDs still addressable.

    Preserve historical files/entries for existing JSON, restore and PDF links.
    The earliest publication is the stable representative of an exact repeat.
    """
    originals={};marked=[]
    for item in sorted(entries,key=aa.order):
        e=dict(entry_valid(item));e.pop("duplicate_of",None)
        key=(e["kind"],e["result_sha256"])
        if key in originals:
            original=originals[key]
            for field in ("section_count","length_m","total_losses_W"):
                assert e[field]==original[field], "Duplicate content has conflicting index metadata"
            e["duplicate_of"]=original["id"]
        else:originals[key]=e
        marked.append(e)
    return sorted(marked,key=aa.newest_first)

def read_publication(base,e):
    """Check all published section files, link to original result, and replay network closure.

    The original raw CSV/basis recheck occurs at publication, before the
    compact result and exact section JSON files are copied to the archive.
    """
    entry_valid(e);source=base/e["path"]
    assert digest(source)==e["result_sha256"],"Network result hash mismatch"
    r=gs.read(source);req=r["requested_job"];kind=e["kind"]
    if kind=="return":
        assert r["schema"]==rn.RESULT
        j,ret,L,R,G=rn.validate(req);model=rn.identify(r["basis"],L)
        compare(r["model"],model);predicted=sr.solve(model,L,R,G)
    else:
        assert r["schema"]==sn.RESULT
        j,L,R=sn.validate(req);model=sn.identify(r["basis"],L)["model"]
        compare(r["model"],model);predicted=si.solve({"model":model},L,R)
    assert len(L)==len(r["sections"])==e["section_count"]
    assert math.isclose(sum(L),e["length_m"],rel_tol=1e-12)
    I=[];V=[];raws=[];metal=0.;main=0.
    for k,(section,l,cur) in enumerate(zip(r["sections"],L,predicted),1):
        assert section["index"]==k and section["length_m"]==l
        assert section["source"]==f"sections/{k:03d}/ipb_result.json"
        path=source.parent/f"section-{k:03d}.json"
        assert digest(path)==section["source_sha256"]
        raw=gs.read(path);raws.append(raw)
        assert raw["job"]==section["job"]
        expected=(rn.job_for(j,ret,"prescribed_return",cur[:3]) if kind=="return" else sn.prescribed_job(j,"prescribed_shells",cur))
        compare(raw["job"],expected)
        assert raw["schema"]==("ipb-return-section-result-v1" if kind=="return" else "ipb-femm-result-v2")
        rows=raw["result"]["regions"]
        keys={(p,s) for p in "ABC" for s in ("main","shell")}
        if kind=="return":keys.add(("G","return"))
        assert len(rows)==len(keys) and {(v["phase"],v["region"]) for v in rows}==keys
        for v in rows:
            assert all(math.isfinite(v[t]) for t in ("I_re_peak_A","I_im_peak_A","P_W_per_m","area_mm2"))
            assert v["P_W_per_m"]>=0 and v["area_mm2"]>0
        by={(v["phase"],v["region"]):v for v in rows}
        def current(v):return complex(v["I_re_peak_A"],v["I_im_peak_A"])/math.sqrt(2)
        currents=[current(by[p,"shell"]) for p in "ABC"]
        kinds=["main","shell"]
        if kind=="return":currents.append(current(by["G","return"]));kinds.append("return")
        compare(sc.cv(currents),section["currents_rms_A" if kind=="return" else "shell_current_rms_A"])
        assert sc.vnorm(sc.subtract(currents,cur))<max(.2,1e-5*sc.vnorm(cur))
        P={s:sum(v["P_W_per_m"] for v in rows if v["region"]==s) for s in kinds};P["total"]=sum(P.values())
        compare(P,section["losses_W_per_m"]);compare(l*P["total"],section["section_metal_loss_W"])
        circuits={v["circuit"]:v for v in raw["result"]["circuits"]}
        names=[f"prescribed_shell_{i}" for i in range(1,4)]+(["return_wire"] if kind=="return" else [])
        def voltage(v):return complex(v["V_re_V"],v["V_im_V"])/math.sqrt(2)
        volts=[voltage(circuits[n]) for n in names]
        compare(sc.cv(volts),section["loop_conductor_voltage_rms_V_per_m" if kind=="return" else "shell_voltage_rms_V_per_m"])
        main_names=[f"phase_{i}" for i in range(1,4)]
        main_p=sum((voltage(circuits[n])*current(circuits[n]).conjugate()).real for n in main_names)
        compare(main_p,section["main_terminal_power_W_per_m"])
        f=raw["field"];assert f["schema"]=="ipb-field-grid-v1" and f["unit"]=="T"
        assert f["metadata"]["quantity"]=="RMS vector magnitude of magnetic induction"
        assert (f["nx"],f["ny"])==(121,61) and len(f["values"])==121*61
        assert all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in f["values"])
        compare(max(f["values"]),section["field_grid_peak_T"])
        compare(raw["result"]["forces"],section["forces"])
        metal+=l*P["total"];main+=l*main_p;I.append(currents);V.append(volts)
    checks=sr.closure(model,L,R,G,I,V,metal) if kind=="return" else si.closure({"model":model},L,R,I,V,metal)
    checks.update(main_source_power_W=main,complete_power_residual_W=main-checks["total_losses_W"])
    assert abs(checks["complete_power_residual_W"])<.005*max(1,checks["total_losses_W"])
    compare(r["checks"],checks);compare(e["total_losses_W"],checks["total_losses_W"])
    return r,raws

def publish(run,source,out,repo):
    kind=check_run(run,repo);names=expected_cases(run,source)
    cases=[]
    for name in names:
        raw=source/("network-"+name)
        if not (raw/"requested-job.json").is_file():raw=raw/"network"
        cases.append((name,gs.read(source/"inputs"/(name+".json")),raw))
    publish_cases(run,cases,out,kind)

def publish_cases(run,cases,out,kind):
    """Call only after validation of the workflow and the case input manifest."""
    assert kind in ("shell","return")
    attempt=aa.source_attempt(run,required=True);rid=run["id"]
    repo=run["head_repository"]["full_name"]
    url=source_url(run,repo=repo);created=source_created_at(run)
    cases=list(cases);assert cases and len({name for name,_,_ in cases})==len(cases)
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=True);ix=out/"index.json"
    entries={e["id"]:e for e in check_index(gs.read(ix))} if ix.exists() else {}
    # Compare the actual committed bytes before classifying an existing record
    # as equivalent. An index hash alone is not evidence of unchanged content.
    for e in entries.values():
        if exact_provenance(e):
            assert e["repository"]==repo, "Different network source repository"
            if e["run_id"]==rid:
                assert (e["source_commit_sha"],e["created_at"])==(run["head_sha"],created), "Network source metadata changed"
        assert digest(out/e["path"])==e["result_sha256"], "Archived network content changed"
    with tempfile.TemporaryDirectory(prefix=".ipb-network-archive-",dir=out.parent) as tmp:
        stage=Path(tmp);pending=[];added=[]
        for name,req,raw in cases:
            assert aa.CASE.fullmatch(name)
            r=(rn.verify(raw) if kind=="return" else sn.verify(raw))
            assert req==r["requested_job"]==gs.read(raw/"requested-job.json")
            previous=aa.existing_attempt(entries.values(),rid,attempt,name)
            ident=aa.identity(rid,attempt,name)
            target=stage/ident;target.mkdir(parents=True,exist_ok=False)
            shutil.copyfile(raw/"result.json",target/"result.json")
            for k,s in enumerate(r["sections"],1):
                p=raw/f"sections/{k:03d}/ipb_result.json"
                assert digest(p)==s["source_sha256"]
                shutil.copyfile(p,target/f"section-{k:03d}.json")
            shutil.copyfile(raw/"REPORT.md",target/"REPORT.md")
            e=dict(id=ident,path=ident+"/result.json",run_id=rid,run_attempt=attempt,
                   workflow_run_attempt=attempt,case=name,kind=kind,status="validated",
                   source_commit_sha=run["head_sha"],created_at=created,repository=repo,
                   source_run_url=url,source_provenance_version=SOURCE_PROVENANCE_VERSION,
                   result_sha256=digest(target/"result.json"),section_count=len(req["lengths_m"]),
                   length_m=sum(req["lengths_m"]),total_losses_W=r["checks"]["total_losses_W"])
            read_publication(stage,e)
            if previous:
                for key in ("kind","source_commit_sha","result_sha256","section_count","length_m","total_losses_W"):
                    assert previous[key]==e[key],"Archived source attempt has different evidence"
                read_publication(out,previous)
                for p in target.iterdir():
                    archived=out/previous["id"]/p.name
                    assert archived.is_file() and not archived.is_symlink() and digest(archived)==digest(p),"Archived source attempt has different evidence"
                pending.append(previous)
            else:
                assert not (out/ident).exists(),"Unindexed archive destination already exists"
                pending.append(e);added.append(e)
        updated={**entries,**{e["id"]:e for e in added}}
        marked=classify_duplicates(updated.values());moved=[]
        try:
            for e in added:
                target=out/e["id"];target.parent.mkdir(parents=True,exist_ok=True)
                (stage/e["id"]).replace(target);moved.append(target)
            if added:
                gs.dump(stage/"index.json",dict(schema=INDEX,entries=marked))
                (stage/"index.json").replace(ix)
        except Exception:
            for target in moved:shutil.rmtree(target)
            raise
    unique=sum("duplicate_of" not in e for e in marked)
    print(f"Published {len(pending)} verified networks; {unique} distinct results, {len(marked)} run records.",flush=True)
    return pending

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args()
    publish(gs.read(a.run),a.source,a.out,a.repo)
