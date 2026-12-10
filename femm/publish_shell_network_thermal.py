#!/usr/bin/env python3
"""Stage a compact, separately indexed coupled-shell thermal archive.

The publisher accepts verified calculation envelopes, not arbitrary result
JSON. All raw FEMM/thermal iterations are replayed before rendering a new
PDF and copying the exact final fields. No GitHub write or implicit consent.
"""
import math
import re
import shutil
import tempfile
from pathlib import Path
import archive_attempts as aa
import ipb_cli as cli
import geometry_study as gs
import shell_network_thermal as nt
import return_network_thermal as rt
from source_provenance import SOURCE_PROVENANCE_VERSION, exact_provenance, parse_source_url, source_created_at, source_url

INDEX="ipb-shell-network-thermal-index-v1"
KIND="femm_shell_network_thermal"
RETURN_KIND="femm_return_network_thermal"
KINDS=(KIND,RETURN_KIND)
SHA256=re.compile(r"[0-9a-f]{64}")
SHA=re.compile(r"[0-9a-f]{40}")
CASE=aa.CASE

def expected_files(n,kind=KIND):
    assert kind in KINDS
    assert type(n) is int and 1<=n<=6
    return {"request.json","result.json","report.pdf"} | {
        f"{i:03d}/{file}" for i in range(1,n+1)
        for file in ("section.json","thermal-field.npz","temperature.png","metal-detail.png") + (("return-field.npz","return-temperature.png") if kind==RETURN_KIND else ())}

def entry_valid(e):
    aa.validate_entry_identity(e)
    assert e["status"]=="validated" and e["kind"] in KINDS and SHA.fullmatch(e["source_commit_sha"])
    assert isinstance(e["created_at"],str) and e["created_at"]
    if exact_provenance(e):
        aa.source_attempt(e,required=True)
        source_created_at(e)
        repo,_,_=parse_source_url(e.get("source_run_url"))
        assert e["source_run_url"]==source_url(e,repo=repo),"Archive source attempt URL mismatch"
        assert e.get("run_url",e["source_run_url"])==e["source_run_url"],"Conflicting archive source URLs"
    else:
        assert not {"repository","source_run_url","run_url"}.intersection(e),"Missing network provenance version"
    n=e["section_count"];files=e["files_sha256"]
    assert isinstance(files,dict) and set(files)==expected_files(n,e["kind"])
    assert all(isinstance(v,str) and SHA256.fullmatch(v) for v in files.values())
    for key in ("length_m","total_losses_W","contact_losses_W","max_conductor_C","max_shell_C"):
        assert type(e[key]) in (int,float) and math.isfinite(e[key])
    assert 0<e["length_m"]<=10000 and 0<=e["contact_losses_W"]<=e["total_losses_W"]
    assert -273.15<min(e["max_conductor_C"],e["max_shell_C"]) and max(e["max_conductor_C"],e["max_shell_C"])<=200
    if e["kind"]==RETURN_KIND:
        assert type(e["max_return_C"]) in (int,float) and math.isfinite(e["max_return_C"]) and -273.15<e["max_return_C"]<=200
        assert type(e["return_losses_W"]) in (int,float) and math.isfinite(e["return_losses_W"]) and 0<=e["return_losses_W"]<=e["total_losses_W"]-e["contact_losses_W"]+1e-6
    else:assert not ({"max_return_C","return_losses_W"} & set(e))
    assert type(e["iterations"]) is int and e["iterations"]>=2
    return e

def check_index(index):
    assert index["schema"]==INDEX
    entries=[entry_valid(e) for e in index["entries"]]
    assert len({e["id"] for e in entries})==len(entries)
    return entries

def metrics(r):
    req=r["requested_job"];L=req["network"]["lengths_m"];h=r["history"][-1]
    result=dict(section_count=len(L),length_m=sum(L),iterations=len(r["history"]),
        total_losses_W=h["checks"]["total_losses_W"],contact_losses_W=h["checks"]["link_losses_W"],
        max_conductor_C=max(v["max_C"] for s in h["sections"] for v in s["thermal"]["regions"] if v["region"]=="main"),
        max_shell_C=max(v["max_C"] for s in h["sections"] for v in s["thermal"]["regions"] if v["region"]=="shell"))
    if r["schema"]==rt.RESULT:
        result.update(max_return_C=max(s["return_thermal"]["max_C"] for s in h["sections"]),return_losses_W=sum(l*s["return_thermal"]["mapped_loss_W_per_m"] for l,s in zip(L,h["sections"])))
    return result

def read_publication(base,e):
    """Check compact archive integrity and its exact relation to the request.
    A full physics replay requires the original raw workflow artifact.
    """
    import numpy as np
    entry_valid(e);folder=base/e["id"]
    for rel,expected in e["files_sha256"].items():
        p=folder/rel
        assert p.is_file() and not p.is_symlink() and cli.digest(p)==expected,("Archive hash mismatch",rel)
    r=gs.read(folder/"result.json");req=gs.read(folder/"request.json")
    ret=e["kind"]==RETURN_KIND
    assert r["schema"]==(rt.RESULT if ret else nt.RESULT) and r["converged"] is True and r["requested_job"]==req
    if ret:
        _,_,L,_,_,settings,return_settings,_=rt.validate(req)
        assert r["return_settings"]==return_settings
    else:_,L,_,settings,_=nt.validate(req)
    assert r["settings"]==settings and len(L)==e["section_count"]
    assert metrics(r)=={k:e[k] for k in metrics(r)}
    h=r["history"][-1]
    assert h["converged"] is True and len(h["sections"])==len(L)
    for k,s in enumerate(h["sections"],1):
        p=folder/f"{k:03d}";direct=s["direct"]
        assert s["index"]==k and s["length_m"]==L[k-1]
        assert direct["source"]==f"{k:03d}/direct/ipb_result.json"
        assert cli.digest(p/"section.json")==direct["source_sha256"]
        assert gs.read(p/"section.json")["job"]==direct["job"]
        for name in ("thermal-field.npz","return-field.npz") if ret else ("thermal-field.npz",):
            with np.load(p/name,allow_pickle=False) as f:
                assert set(f.files)=={"xy_m","triangles","groups","T_C","q_W_m3"}
                xy,tri,grp,T,q=(f[key] for key in ("xy_m","triangles","groups","T_C","q_W_m3"))
                assert xy.ndim==2 and xy.shape[1]==2 and T.shape==(len(xy),)
                assert tri.ndim==2 and tri.shape[1]==3 and grp.shape==(len(tri),)
                assert q.shape==tri.shape and np.all(q>=0)
                assert np.issubdtype(tri.dtype,np.integer) and np.min(tri)>=0 and np.max(tri)<len(xy)
                assert all(np.all(np.isfinite(v)) for v in (xy,T,q))
                if name=="return-field.npz":
                    assert set(grp)=={20}
                    g=s["return_thermal"]
                    import thermal_field_study as tf
                    area,*_=tf.mesh_geometry(xy,tri)
                    stats=tf.group_stats(T,tri,area,grp==20)
                    for key,val in stats.items():assert math.isclose(val,g[key],rel_tol=1e-7,abs_tol=1e-6)
                    assert math.isclose(float(np.dot(area,q.mean(axis=1))),g["mapped_loss_W_per_m"],rel_tol=1e-7,abs_tol=1e-6)
                else:assert 20 not in grp
    return r

def check_manifest_source(run,manifest):
    assert manifest["source_version"]["repository_commit_sha"]==run["head_sha"]
    # Ordinary CLI calculations have neither field. An adopted pilot must
    # bind both coordinates, even when reusing an existing publication.
    if "adopted_pilot_run_id" in manifest or "adopted_pilot_run_attempt" in manifest:
        rid=manifest.get("adopted_pilot_run_id")
        attempt=manifest.get("adopted_pilot_run_attempt")
        assert type(rid) is int and rid==run["id"],"Adopted pilot run ID mismatch"
        assert type(attempt) is int and attempt==aa.source_attempt(run,required=True),"Adopted pilot attempt mismatch"

def build_case(run,name,calc,stage):
    rid=run["id"];assert type(rid) is int and rid>0 and CASE.fullmatch(name)
    attempt=run["run_attempt"]
    assert type(attempt) is int and attempt>0,"A published PDF needs the exact source run attempt"
    repo=run["head_repository"]["full_name"]
    assert re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo)
    assert run["status"]=="completed" and run["conclusion"]=="success" and SHA.fullmatch(run["head_sha"])
    assert run["head_branch"]=="main"
    created_at=source_created_at(run);run_url=source_url(run)
    generator=cli.source_version()
    calc=calc.resolve();v=cli.verify(calc)
    kind=v["kind"];assert kind in KINDS
    ret=kind==RETURN_KIND
    check_manifest_source(run,gs.read(calc/"manifest.json"))
    source=calc/v["result_path"];req=gs.read(calc/"request.json");r=gs.read(source)
    assert r["requested_job"]==req
    import report_local as rl
    from report_shell_network_thermal import render
    ident=aa.identity(rid,attempt,name);dest=stage/ident;dest.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(calc/"request.json",dest/"request.json")
    shutil.copyfile(source,dest/"result.json")
    request_sha=v["request_sha256"];result_sha=v["result_sha256"]
    report_id=f"run-{rid}/attempt-{attempt}"
    payload=calc/"payload";h=r["history"][-1]
    meta=dict(local=False,run_id=rid,run_attempt=attempt,
              source_run_url=run_url,created_at=created_at,source_provenance_version=SOURCE_PROVENANCE_VERSION,
              request_sha256=request_sha,result_sha256=result_sha,source_commit_sha=run["head_sha"])
    with tempfile.TemporaryDirectory() as d:
        render(meta,r,source,v["result_path"],dest/"report.pdf",generator["repository_commit_sha"],payload,Path(d))
        rl.check_pdf(dest/"report.pdf",request_sha,result_sha,report_id,kind,publication=meta)
        # Renderer regenerates the PNGs from the verified NPZ, not uploaded PNGs.
        for k,s in enumerate(h["sections"],1):
            folder=dest/f"{k:03d}";folder.mkdir()
            path=payload/"iterations"/f"{h['iteration']:03d}"/f"{k:03d}"/"direct"/"ipb_result.json"
            assert cli.digest(path)==s["direct"]["source_sha256"]
            shutil.copyfile(path,folder/"section.json")
            final=payload/"final"/f"{k:03d}"
            shutil.copyfile((final/"abc" if ret else final)/"thermal-field.npz",folder/"thermal-field.npz")
            if ret:
                shutil.copyfile(final/"return"/"thermal-field.npz",folder/"return-field.npz")
                shutil.copyfile(Path(d)/f"{k:03d}"/"return-temperature.png",folder/"return-temperature.png")
            for image in ("temperature.png","metal-detail.png"):
                shutil.copyfile(Path(d)/f"{k:03d}"/image,folder/image)
    assert cli.digest(dest/"request.json")==request_sha and cli.digest(dest/"result.json")==result_sha
    e=dict(id=ident,path=ident+"/result.json",run_id=rid,run_attempt=attempt,workflow_run_attempt=attempt,case=name,kind=kind,status="validated",
           source_commit_sha=run["head_sha"],created_at=created_at,source_run_url=run_url,
           source_provenance_version=SOURCE_PROVENANCE_VERSION,**metrics(r))
    e["files_sha256"]={rel:cli.digest(dest/rel) for rel in sorted(expected_files(e["section_count"],kind))}
    read_publication(stage,e)
    return e

def publish_cases(run,cases,out,repo):
    """Trusted caller must independently verify workflow identity and publication consent.
    All cases staged and checked before touching the archive index.
    """
    assert run["head_repository"]["full_name"]==repo
    attempt=aa.source_attempt(run,required=True);rid=run["id"]
    cases=list(cases);assert cases and len({name for name,_ in cases})==len(cases)
    out=out.resolve();out.mkdir(parents=True,exist_ok=True);ix=out/"index.json"
    entries={e["id"]:e for e in check_index(gs.read(ix))} if ix.exists() else {}
    for entry in entries.values():
        if exact_provenance(entry):
            assert entry["source_run_url"]==source_url(entry,repo=repo),"Archive source repository mismatch"
            if entry["run_id"]==rid:
                assert entry["created_at"]==source_created_at(run),"Archive source creation timestamp mismatch"
    with tempfile.TemporaryDirectory(prefix=".ipb-coupled-archive-",dir=out.parent) as tmp:
        stage=Path(tmp);pending=[];added=[]
        for name,calc in cases:
            previous=aa.existing_attempt(entries.values(),rid,attempt,name)
            if previous:
                calc=Path(calc);verified=cli.verify(calc)
                assert run["status"]=="completed" and run["conclusion"]=="success" and run["head_branch"]=="main"
                check_manifest_source(run,gs.read(calc/"manifest.json"))
                assert previous["source_commit_sha"]==run["head_sha"]
                assert previous["kind"]==verified["kind"]
                for filename,key in (("request.json","request_sha256"),("result.json","result_sha256")):
                    assert previous["files_sha256"][filename]==verified[key],"Archived source attempt has different evidence"
                read_publication(out,previous)
                pending.append(previous)
            else:
                e=build_case(run,name,Path(calc),stage);pending.append(e);added.append(e)
        # Never overwrite existing archived evidence. Reject duplicates before moving any case.
        for e in added:
            assert e["id"] not in entries and not (out/e["id"]).exists(),"Archived run/case already exists"
        moved=[]
        try:
            for e in added:
                target=out/e["id"];target.parent.mkdir(parents=True,exist_ok=True)
                (stage/e["id"]).replace(target);moved.append(target)
            entries.update({e["id"]:e for e in added})
            cli.write_atomic(ix,dict(schema=INDEX,entries=sorted(entries.values(),key=aa.newest_first)))
        except Exception:
            for target in moved:shutil.rmtree(target)
            raise
    return pending
