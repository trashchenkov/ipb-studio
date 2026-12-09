#!/usr/bin/env python3
"""Route one trusted, verified unified run to its existing scientific archive."""
import argparse
import json
from pathlib import Path
import re

import ipb_cli as cli
import unified_workflow as u
import publish_distributed_thermal as pt
import publish_network as pn
import publish_shell_network_thermal as pnt

def check_run(run,repo):
    assert run["name"]==u.NAME and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["event"]=="workflow_dispatch" and run["head_branch"]=="main"
    assert run["head_repository"]["full_name"]==repo
    return u.identity(run["id"],run["run_attempt"],run["head_sha"])

def publish_verified(run,root,calc,kind,request,repo):
    """The caller must validate trust, consent, request hash and real raw results."""
    rid=run["id"]
    if "run_attempt" in run and (type(run["run_attempt"]) is not int or run["run_attempt"]<=0):
        raise ValueError("Invalid publication attempt: expected a positive integer")
    if kind in pnt.KINDS:
        assert cli.gs.read(calc/"request.json")==request
        base=root/"studies/shell-network-thermal"
        ix=base/"index.json"
        # Rerunning publication of the exact same evidence is a no-op; never
        # replace another attempt or altered result under the same run ID.
        if ix.exists():
            for entry in pnt.check_index(cli.gs.read(ix)):
                if entry["id"]==f"run-{rid}/user":
                    if entry.get("run_attempt")!=run.get("run_attempt"):
                        archived=entry.get("run_attempt","unknown")
                        requested=run.get("run_attempt","unknown")
                        raise ValueError(f"Thermal archive run {rid}/user belongs to attempt {archived}, "
                                         f"not attempt {requested}. Existing PDF and evidence are immutable; "
                                         "start a new workflow run to publish a new attempt.")
                    assert entry["source_commit_sha"]==run["head_sha"] and entry["kind"]==kind
                    assert entry["files_sha256"]["request.json"]==cli.digest(calc/"request.json")
                    assert entry["files_sha256"]["result.json"]==cli.digest(calc/cli.RESULT_PATH[kind])
                    pnt.read_publication(base,entry)
                    return "network-thermal"
        pnt.publish_cases(run,[("user",calc)],base,repo)
        return "network-thermal"
    if kind=="femm_distributed_thermal":
        raw=calc/"payload"
        pt.publish_cases(run,[("user",request,raw/"final",raw)],root/"studies/distributed-thermal",repo)
        return "distributed"
    if kind in ("femm_shell_network","femm_return_network"):
        pn.publish_cases(run,[("user",request,calc/"payload")],root/"studies/networks","return" if kind=="femm_return_network" else "shell")
        return "network"
    assert kind in ("femm_harmonic","femm_harmonic_fault","femm_lumped_thermal")
    raw=cli.gs.read(calc/cli.RESULT_PATH[kind]);assert raw["schema"]=="ipb-femm-result-v2"
    assert (raw.get("requested_job") if kind=="femm_lumped_thermal" else raw["job"])==request
    raw["provenance"]=dict(workflow_run_id=rid,workflow_run_attempt=run["run_attempt"],
                           source_commit_sha=run["head_sha"],source="GitHub Actions Windows FEMM 4.2 (unified)",status="validated")
    dest=root/"results";dest.mkdir(parents=True,exist_ok=True)
    entry=dict(run_id=rid,path=f"results/run-{rid}.json",mode=raw["job"]["electrical"]["mode"],mesh_mm=raw["job"]["solver"]["mesh_mm"])
    if "run_attempt" in run:
        entry["run_attempt"]=run["run_attempt"]
    ix=dest/"index.json"
    manifest=cli.gs.read(ix) if ix.exists() else dict(schema="ipb-results-index-v1",runs=[])
    assert manifest["schema"]=="ipb-results-index-v1"
    result=json.dumps(raw,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n"
    (dest/f"run-{rid}.json").write_text(result,encoding="utf-8")
    manifest["runs"]=sorted([x for x in manifest["runs"] if x["run_id"]!=rid]+[entry],key=lambda e:-e["run_id"])
    # Preserve latest semantics without replacing a newer result.
    if manifest["runs"][0]["run_id"]==rid:(dest/"latest.json").write_text(result,encoding="utf-8")
    cli.gs.dump(ix,manifest)
    return "femm"

def publish(run,bundle,proof,root,repo):
    expected=check_run(run,repo)
    intent,request,v=u.validate_proof(bundle,proof,expected)
    assert intent["event"]=="workflow_dispatch"
    if not intent["publish_result"]:
        print("No public archive publication requested; verified result remains in Actions artifacts.",flush=True)
        return None
    kind=publish_verified(run,root,bundle/"calculation",v["kind"],request,repo)
    print("Published unified calculation",run["id"],kind,flush=True)
    return kind

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--bundle",type=Path,required=True)
    p.add_argument("--proof",type=Path,required=True);p.add_argument("--root",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(cli.gs.read(a.run),a.bundle,a.proof,a.root,a.repo)
