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
import ipb_cli as cli
import geometry_study as gs
import shell_network_thermal as nt

INDEX="ipb-shell-network-thermal-index-v1"
KIND="femm_shell_network_thermal"
SHA256=re.compile(r"[0-9a-f]{64}")
SHA=re.compile(r"[0-9a-f]{40}")
CASE=re.compile(r"[a-z0-9-]{1,80}")

def expected_files(n):
    assert type(n) is int and 1<=n<=6
    return {"request.json","result.json","report.pdf"} | {
        f"{i:03d}/{file}" for i in range(1,n+1)
        for file in ("section.json","thermal-field.npz","temperature.png","metal-detail.png")}

def entry_valid(e):
    rid=e["run_id"];name=e["case"];ident=f"run-{rid}/{name}"
    assert type(rid) is int and rid>0 and isinstance(name,str) and CASE.fullmatch(name)
    assert e["id"]==ident and e["path"]==ident+"/result.json"
    assert e["status"]=="validated" and e["kind"]==KIND and SHA.fullmatch(e["source_commit_sha"])
    assert isinstance(e["created_at"],str) and e["created_at"]
    n=e["section_count"];files=e["files_sha256"]
    assert isinstance(files,dict) and set(files)==expected_files(n)
    assert all(isinstance(v,str) and SHA256.fullmatch(v) for v in files.values())
    for key in ("length_m","total_losses_W","contact_losses_W","max_conductor_C","max_shell_C"):
        assert type(e[key]) in (int,float) and math.isfinite(e[key])
    assert 0<e["length_m"]<=10000 and 0<=e["contact_losses_W"]<=e["total_losses_W"]
    assert -273.15<min(e["max_conductor_C"],e["max_shell_C"]) and max(e["max_conductor_C"],e["max_shell_C"])<=200
    assert type(e["iterations"]) is int and e["iterations"]>=2
    return e

def check_index(index):
    assert index["schema"]==INDEX
    entries=[entry_valid(e) for e in index["entries"]]
    assert len({e["id"] for e in entries})==len(entries)
    return entries

def metrics(r):
    req=r["requested_job"];L=req["network"]["lengths_m"];h=r["history"][-1]
    return dict(section_count=len(L),length_m=sum(L),iterations=len(r["history"]),
        total_losses_W=h["checks"]["total_losses_W"],contact_losses_W=h["checks"]["link_losses_W"],
        max_conductor_C=max(v["max_C"] for s in h["sections"] for v in s["thermal"]["regions"] if v["region"]=="main"),
        max_shell_C=max(v["max_C"] for s in h["sections"] for v in s["thermal"]["regions"] if v["region"]=="shell"))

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
    assert r["schema"]==nt.RESULT and r["converged"] is True and r["requested_job"]==req
    _,L,_,settings,_=nt.validate(req)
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
        with np.load(p/"thermal-field.npz",allow_pickle=False) as f:
            assert set(f.files)=={"xy_m","triangles","groups","T_C","q_W_m3"}
            xy,tri,grp,T,q=(f[key] for key in ("xy_m","triangles","groups","T_C","q_W_m3"))
            assert xy.ndim==2 and xy.shape[1]==2 and T.shape==(len(xy),)
            assert tri.ndim==2 and tri.shape[1]==3 and grp.shape==(len(tri),)
            # Three nodal source densities per triangular element, not one cell average.
            assert q.shape==tri.shape
            assert np.issubdtype(tri.dtype,np.integer) and np.min(tri)>=0 and np.max(tri)<len(xy)
            assert all(np.all(np.isfinite(v)) for v in (xy,T,q))
    return r

def build_case(run,name,calc,stage):
    import report_local as rl
    from report_shell_network_thermal import render
    rid=run["id"];assert type(rid) is int and rid>0 and CASE.fullmatch(name)
    assert run["status"]=="completed" and run["conclusion"]=="success" and SHA.fullmatch(run["head_sha"])
    assert run["head_branch"]=="main"
    calc=calc.resolve();v=cli.verify(calc)
    assert v["kind"]==KIND
    manifest=gs.read(calc/"manifest.json");source=calc/v["result_path"];req=gs.read(calc/"request.json");r=gs.read(source)
    assert manifest["source_version"]["repository_commit_sha"]==run["head_sha"]
    assert r["requested_job"]==req
    # Adopted historical pilot envelopes carry the original workflow ID.
    if "adopted_pilot_run_id" in manifest:assert manifest["adopted_pilot_run_id"]==rid
    ident=f"run-{rid}/{name}";dest=stage/ident;dest.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(calc/"request.json",dest/"request.json")
    shutil.copyfile(source,dest/"result.json")
    request_sha=v["request_sha256"];result_sha=v["result_sha256"];local_id="local-"+request_sha[:16]
    payload=calc/"payload";h=r["history"][-1]
    meta=dict(local=True,local_id=local_id,request_sha256=request_sha,result_sha256=result_sha,
              source_commit_sha=run["head_sha"])
    with tempfile.TemporaryDirectory() as d:
        render(meta,r,source,v["result_path"],dest/"report.pdf",cli.source_version()["repository_commit_sha"],payload,Path(d))
        rl.check_pdf(dest/"report.pdf",request_sha,result_sha,local_id,KIND)
        # Renderer regenerates the PNGs from the verified NPZ, not uploaded PNGs.
        for k,s in enumerate(h["sections"],1):
            folder=dest/f"{k:03d}";folder.mkdir()
            path=payload/"iterations"/f"{h['iteration']:03d}"/f"{k:03d}"/"direct"/"ipb_result.json"
            assert cli.digest(path)==s["direct"]["source_sha256"]
            shutil.copyfile(path,folder/"section.json")
            shutil.copyfile(payload/"final"/f"{k:03d}"/"thermal-field.npz",folder/"thermal-field.npz")
            for image in ("temperature.png","metal-detail.png"):
                shutil.copyfile(Path(d)/f"{k:03d}"/image,folder/image)
    assert cli.digest(dest/"request.json")==request_sha and cli.digest(dest/"result.json")==result_sha
    e=dict(id=ident,path=ident+"/result.json",run_id=rid,case=name,kind=KIND,status="validated",
           source_commit_sha=run["head_sha"],created_at=run["created_at"],**metrics(r))
    e["files_sha256"]={rel:cli.digest(dest/rel) for rel in sorted(expected_files(e["section_count"]))}
    read_publication(stage,e)
    return e

def publish_cases(run,cases,out,repo):
    """Trusted caller must independently verify workflow identity and publication consent.
    All cases staged and checked before touching the archive index.
    """
    assert run["head_repository"]["full_name"]==repo
    cases=list(cases);assert cases and len({name for name,_ in cases})==len(cases)
    out=out.resolve();out.mkdir(parents=True,exist_ok=True);ix=out/"index.json"
    entries={e["id"]:e for e in check_index(gs.read(ix))} if ix.exists() else {}
    with tempfile.TemporaryDirectory(prefix=".ipb-coupled-archive-",dir=out.parent) as tmp:
        stage=Path(tmp);pending=[build_case(run,name,Path(calc),stage) for name,calc in cases]
        # Never overwrite existing archived evidence. Reject duplicates before moving any case.
        for e in pending:
            assert e["id"] not in entries and not (out/e["id"]).exists(),"Archived run/case already exists"
        moved=[]
        try:
            for e in pending:
                target=out/e["id"];target.parent.mkdir(parents=True,exist_ok=True)
                (stage/e["id"]).replace(target);moved.append(target)
            entries.update({e["id"]:e for e in pending})
            cli.write_atomic(ix,dict(schema=INDEX,entries=sorted(entries.values(),key=lambda e:(-e["run_id"],e["case"]))))
        except Exception:
            for target in moved:shutil.rmtree(target)
            raise
    return pending
