#!/usr/bin/env python3
"""Publish trusted main-branch distributed jobs only after replay of final FEMM/heat field.
The website archives compact JSON, regenerated PNGs and a report. Raw arrays
and all iteration CSVs remain in Actions artifacts, not in the Pages tree.
"""
import argparse
import math
from pathlib import Path
import re
import tempfile

import distributed_thermal as dt
import coupled_thermal_field_study as ct
import thermal_field_study as tf
import geometry_study as gs
import archive_attempts as aa
from study_archive import provenance as source_provenance, encoded_json, check_immutable, write_immutable, atomic_json

LEGACY={"circular-indoor","four-angles-triangle","circular-custom"}
KNOWN=LEGACY|{"circular-mixed","four-angles-mixed"}
NAME="IPB user-defined distributed thermal field"
INDEX_SCHEMA="ipb-distributed-thermal-index-v1"
PUBLICATION_SCHEMA="ipb-distributed-thermal-publication-v1"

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
    return r,fields,max_replay

def item(run,name,r):
    rid=run["id"];j=r["requested_job"]["electromagnetic_job"];g=j["geometry"];e=j["electrical"]
    attempt=aa.source_attempt(run,required=True)
    ident=aa.identity(rid,attempt,name)
    entry=dict(id=ident,path=ident+"/result.json",case=name,run_id=rid,source_commit_sha=run["head_sha"],
                created_at=run["created_at"],shape=g.get("conductor_shape","circular"),mode=e["mode"],
                current_rms_A=e["phase_current_rms_A"],frequency_hz=e["frequency_hz"],
                run_attempt=attempt,workflow_run_attempt=attempt,source_provenance_version=2)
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
    existing={aa.validate_entry_identity(e):e for e in old["entries"]};assert len(existing)==len(old["entries"])
    pending=[];seen=set()
    # Validate ALL cases before writing new publications or changing index.
    # Keep only metadata here, not all numerical fields from a batch.
    for name,request,final,raw in cases:
        assert re.fullmatch(r"[a-z0-9-]{1,80}",name)
        r,fields,max_replay=verify_fields(request,final,raw)
        e=item(run,name,r)
        assert e["id"] not in seen,"Repeated source case in one publication"
        seen.add(e["id"])
        provenance={**e,**source_meta,
            "final_field_replay_max_K":max_replay,
            "verification":"raw electromagnetic outputs, complete iteration history and final thermal field replay"}
        e["run_url"]=source_meta["run_url"]
        previous=existing.get(e["id"])
        assert previous is None or previous==e,"Published thermal identity cannot change"
        xy,tri,grp,T,q=fields
        # Regenerate images from the replayed field; never trust the uploaded PNG.
        with tempfile.TemporaryDirectory(prefix="ipb-publish-thermal-") as temporary:
            target=Path(temporary)
            tf.render(xy,tri,grp,T,r["history"][-1]["regions"],target)
            payload={p.name:p.read_bytes() for p in target.iterdir() if p.is_file()}
        payload["REPORT.md"]=report(r,provenance).encode("utf-8")
        payload["result.json"]=encoded_json({"schema":PUBLICATION_SCHEMA,"provenance":provenance,"result":r})
        check_immutable(out/e["id"],payload,archive_root=out)
        pending.append((e,payload))
        del fields,xy,tri,grp,T,q
    for e,payload in pending:write_immutable(out/e["id"],payload,archive_root=out)
    existing.update({e["id"]:e for e,payload in pending})
    entries=sorted(existing.values(),key=aa.newest_first)
    atomic_json(index,{"schema":INDEX_SCHEMA,"entries":entries})
    print(f"Verified {len(pending)} result(s) from run {rid}; {len(entries)} total archived.",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args()
    publish(gs.read(a.run),a.source,a.out,a.repo)
