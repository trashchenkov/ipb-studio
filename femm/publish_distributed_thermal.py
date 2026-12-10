#!/usr/bin/env python3
"""Publish trusted main-branch distributed jobs only after replay of final FEMM/heat field.
The website archives compact JSON, regenerated PNGs and a report. Raw arrays
and all iteration CSVs remain in Actions artifacts, not in the Pages tree.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile

import distributed_thermal as dt
import coupled_thermal_field_study as ct
import thermal_field_study as tf
import geometry_study as gs
import archive_attempts as aa
from source_provenance import SOURCE_PROVENANCE_VERSION, exact_provenance, source_created_at, source_url
from study_archive import provenance as source_provenance, encoded_json, check_immutable, write_immutable, atomic_json, existing_payload

LEGACY={"circular-indoor","four-angles-triangle","circular-custom"}
KNOWN=LEGACY|{"circular-mixed","four-angles-mixed"}
NAME="IPB user-defined distributed thermal field"
INDEX_SCHEMA="ipb-distributed-thermal-index-v1"
PUBLICATION_SCHEMA="ipb-distributed-thermal-publication-v1"
PAYLOAD_FILES={"result.json","REPORT.md","temperature.png","metal-detail.png"}
SOURCE_FILES={"request.json","result.json","thermal-field.npz"}
INTEGRITY_FIELDS={"files_sha256","source_sha256"}

def digest(data):
    return hashlib.sha256(data).hexdigest()

def json_digest(value):
    return digest(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8"))

def source_hashes(request,result,final):
    return {"request.json":json_digest(request),"result.json":json_digest(result),
            "thermal-field.npz":digest((final/"thermal-field.npz").read_bytes())}

def hash_manifest(value,expected):
    assert isinstance(value,dict) and set(value)==expected,"Incomplete thermal integrity manifest"
    assert all(isinstance(v,str) and re.fullmatch(r"[0-9a-f]{64}",v) for v in value.values()),"Invalid thermal integrity digest"
    return value

def validate_source(record,repo):
    ident=aa.validate_entry_identity(record)
    if exact_provenance(record):
        aa.source_attempt(record,required=True)
        source_created_at(record)
        expected=source_url(record,repo=repo)
        assert record.get("run_url")==expected,"Thermal source attempt URL mismatch"
        assert record.get("source_run_url",expected)==expected,"Conflicting thermal source URLs"
    else:
        assert ident==f"run-{record['run_id']}/{record['case']}","Missing thermal provenance version"
        if "run_url" in record:
            assert record["run_url"]==source_url(record["run_id"],repo=repo),"Legacy thermal run URL mismatch"
    return ident

def read_publication(base,e,*,repo="trashchenkov/ipb-studio"):
    """Read the original immutable package, including every image byte.

    The source field itself remains in the workflow artifact. A republisher
    independently replays it, then compares its exact digest before reusing
    this package. The recorded replay diagnostic describes its first build.
    """
    validate_source(e,repo)
    files=hash_manifest(e.get("files_sha256"),PAYLOAD_FILES)
    sources=hash_manifest(e.get("source_sha256"),SOURCE_FILES)
    folder=base/e["id"]
    payload=existing_payload(folder)
    check_immutable(folder,payload,archive_root=base)
    assert set(payload)==PAYLOAD_FILES,"Unexpected thermal archive files"
    for name,data in payload.items():
        assert digest(data)==files[name],f"Thermal archive hash mismatch: {name}"
    obj=json.loads(payload["result.json"])
    assert obj["schema"]==PUBLICATION_SCHEMA
    provenance=obj["provenance"];result=obj["result"]
    validate_source(provenance,repo)
    assert exact_provenance(e)==exact_provenance(provenance),"Thermal provenance version mismatch"
    assert all(provenance.get(k)==v for k,v in e.items() if k not in INTEGRITY_FIELDS),"Thermal archive identity mismatch"
    replay=provenance["final_field_replay_max_K"]
    assert type(replay) in (int,float) and math.isfinite(replay) and 0<=replay<=1e-5
    dt.verify(result)
    assert sources["request.json"]==json_digest(result["requested_job"])
    assert sources["result.json"]==json_digest(result)
    assert payload["REPORT.md"]==report(result,provenance).encode("utf-8"),"Thermal archive report mismatch"
    return obj

def check_run(run,repo):
    assert run["name"]==NAME and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert run["event"] in ("push","workflow_dispatch")
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    assert type(run["id"]) is int and run["id"]>0
    return run["id"]

def expected_cases(run,source):
    folder=source/"inputs"
    names={p.stem for p in folder.glob("*.json")}
    assert names in (LEGACY,KNOWN) or names=={"user"} and run["event"]=="workflow_dispatch","Unexpected input artifact set"
    return sorted(names)

def compare(a,b):
    if isinstance(a,bool) or isinstance(b,bool):assert a==b and type(a)==type(b)
    elif isinstance(a,(int,float)) and isinstance(b,(int,float)):
        assert math.isfinite(a) and math.isfinite(b) and math.isclose(a,b,rel_tol=1e-7,abs_tol=1e-6),(a,b)
    elif isinstance(a,list) and isinstance(b,list):
        assert len(a)==len(b)
        for x,y in zip(a,b):compare(x,y)
    elif isinstance(a,dict) and isinstance(b,dict):
        assert set(a)==set(b)
        for k in a:compare(a[k],b[k])
    else:assert a==b,(a,b)

def verify_fields(request,final,raw):
    import numpy as np
    r=gs.read(final/"result.json")
    dt.verify(r)
    assert r["requested_job"]==request==gs.read(raw/"requested-job.json")
    history=gs.read(raw/"history.json")
    assert history["schema"]=="ipb-distributed-thermal-history-v1" and history["converged"] is True
    assert history["history"]==r["history"]
    assert gs.read(raw/"final"/"result.json")==r
    base,t,_=dt.validate(request)
    h=r["history"][-1]
    last=raw/"iterations"/f"{h['iteration']:03d}"
    job=r["final_job"]
    assert gs.read(last/"job.json")==job
    settings={**tf.SETTINGS,**t}
    ks=dt.gap_values(base["geometry"],t,h["input_temperatures_C"])
    # This calls process.py --check-only, checks mapped FEMM and J-formula
    # losses, rebuilds the actual radiosity matrix and solves the final
    # nonlinear heat equation on the raw FEMM mesh again on Linux.
    data,fields=ct.heat_step(last,job,h["input_temperatures_C"],"surface",
                             settings=settings,gap_override=ks)
    xy,tri,grp,T,q=fields
    with np.load(final/"thermal-field.npz",allow_pickle=False) as f:
        assert set(f.files)=={"xy_m","triangles","groups","T_C","q_W_m3"}
        for k,v in (("xy_m",xy),("triangles",tri),("groups",grp),("q_W_m3",q)):
            np.testing.assert_array_equal(f[k],v)
        stored=f["T_C"]
        assert stored.shape==T.shape and np.all(np.isfinite(stored))
        np.testing.assert_allclose(stored,T,rtol=0,atol=1e-5)
    for k in ("mesh","regions","phase_heat_balance","gap_k_W_mK_by_phase","radiation"):
        compare(data[k],h[k])
    max_replay=float(np.max(np.abs(stored-T)))
    # Render the verified source array, not the platform-dependent replay's
    # last floating-point bits. The independently measured error is retained.
    return r,(xy,tri,grp,stored,q),max_replay

def item(run,name,r):
    rid=run["id"];j=r["requested_job"]["electromagnetic_job"];g=j["geometry"];e=j["electrical"]
    attempt=aa.source_attempt(run,required=True)
    ident=aa.identity(rid,attempt,name)
    entry=dict(id=ident,path=ident+"/result.json",case=name,run_id=rid,source_commit_sha=run["head_sha"],
                created_at=run["created_at"],shape=g.get("conductor_shape","circular"),mode=e["mode"],
                current_rms_A=e["phase_current_rms_A"],frequency_hz=e["frequency_hz"],
                run_attempt=attempt,workflow_run_attempt=attempt,source_provenance_version=SOURCE_PROVENANCE_VERSION)
    return entry

def report(r,provenance):
    h=r["history"][-1];j=r["requested_job"]["electromagnetic_job"];e=j["electrical"];t=r["settings"]
    lines=["# Verified user-defined distributed electrothermal result","",
           f"Case: {provenance['case']}; run {provenance['run_id']}; attempt {provenance['run_attempt']}; source commit {provenance['source_commit_sha']}.",
           f"Source run created at: {provenance['created_at']}.",
           f"Current {e['phase_current_rms_A']} A RMS, frequency {e['frequency_hz']} Hz, ambient {t['ambient_C']} C.",
           f"Gap model: {t['gap_model']}; external convection {t['h_out_W_m2K']} W/(m² K).",
           f"FEMM iterations: {len(r['history'])}; temperature residual {h['temperature_residual_K']:.8g} K; regional loss change {h['loss_relative_change']:.8g}.",
           f"Replayed final thermal field maximum absolute difference: {provenance['final_field_replay_max_K']:.8g} K.",
           "","| Phase | Region | Mean C | Max C | Span K | Loss W/m |","|---|---|---:|---:|---:|---:|"]
    for a in h["regions"]:lines.append("| {phase} | {region} | {mean_C:.6f} | {max_C:.6f} | {span_K:.6f} | {mapped_loss_W_per_m:.8g} |".format(**a))
    lines+=["",*r["limitations"],"","Raw FEMM/NPZ artifacts: "+provenance["run_url"],
            "Numerical replay is not experimental or mesh-convergence validation."]
    return "\n".join(lines)+"\n"

def publish(run,source,out,repo):
    check_run(run,repo)
    cases=[]
    for name in expected_cases(run,source):
        final=source/("final-"+name);raw=source/("raw-"+name)
        if not (raw/"requested-job.json").is_file():raw=raw/"distributed"
        cases.append((name,gs.read(source/"inputs"/(name+".json")),final,raw))
    publish_cases(run,cases,out,repo)

def publish_cases(run,cases,out,repo):
    """Call only after validation of the workflow and the case input manifest."""
    rid=run["id"]
    source_meta=source_provenance(run,repo)
    index=out/"index.json"
    old=gs.read(index) if index.exists() else {"schema":INDEX_SCHEMA,"entries":[]}
    assert old["schema"]==INDEX_SCHEMA
    existing={validate_source(e,repo):e for e in old["entries"]};assert len(existing)==len(old["entries"])
    for previous in existing.values():
        if previous["run_id"]==rid and exact_provenance(previous):
            assert previous["created_at"]==source_meta["created_at"],"Published thermal identity cannot change: source date"
            assert previous["source_commit_sha"]==run["head_sha"],"Published thermal identity cannot change: source commit"
    pending=[];seen=set()
    # Validate ALL cases before writing new publications or changing index.
    # Keep only metadata here, not all numerical fields from a batch.
    for name,request,final,raw in cases:
        assert aa.CASE.fullmatch(name)
        r,fields,max_replay=verify_fields(request,final,raw)
        e=item(run,name,r)
        assert e["id"] not in seen,"Repeated source case in one publication"
        seen.add(e["id"])
        provenance={**e,**source_meta,
            "final_field_replay_max_K":max_replay,
            "verification":"raw electromagnetic outputs, complete iteration history and final thermal field replay"}
        e["run_url"]=source_meta["run_url"]
        previous=existing.get(e["id"])
        hashes=source_hashes(request,r,final)
        if previous is not None:
            assert {k:v for k,v in previous.items() if k not in INTEGRITY_FIELDS}==e,"Published thermal identity cannot change"
            assert previous.get("source_sha256")==hashes,"This source attempt already has different published evidence"
            archived=read_publication(out,previous,repo=repo)
            assert archived["result"]==r,"This source attempt already has different published evidence"
            recorded=archived["provenance"]["final_field_replay_max_K"]
            assert archived["provenance"]=={**provenance,"final_field_replay_max_K":recorded},"Published thermal provenance cannot change"
            pending.append((previous,None))
            del fields
            continue
        xy,tri,grp,T,q=fields
        # Regenerate images from the replayed field; never trust the uploaded PNG.
        with tempfile.TemporaryDirectory(prefix="ipb-publish-thermal-") as temporary:
            target=Path(temporary)
            tf.render(xy,tri,grp,T,r["history"][-1]["regions"],target)
            payload={p.name:p.read_bytes() for p in target.iterdir() if p.is_file()}
        payload["REPORT.md"]=report(r,provenance).encode("utf-8")
        payload["result.json"]=encoded_json({"schema":PUBLICATION_SCHEMA,"provenance":provenance,"result":r})
        assert set(payload)==PAYLOAD_FILES,"Incomplete regenerated thermal images"
        e["source_sha256"]=hashes
        e["files_sha256"]={name:digest(payload[name]) for name in sorted(payload)}
        check_immutable(out/e["id"],payload,archive_root=out)
        pending.append((e,payload))
        del fields,xy,tri,grp,T,q
    for e,payload in pending:
        if payload is not None:write_immutable(out/e["id"],payload,archive_root=out)
    existing.update({e["id"]:e for e,payload in pending})
    entries=sorted(existing.values(),key=aa.newest_first)
    atomic_json(index,{"schema":INDEX_SCHEMA,"entries":entries})
    print(f"Verified {len(pending)} result(s) from run {rid}; {len(entries)} total archived.",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args()
    publish(gs.read(a.run),a.source,a.out,a.repo)
