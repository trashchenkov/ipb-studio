#!/usr/bin/env python3
"""Route one trusted, verified unified run to its existing scientific archive."""
import argparse
from pathlib import Path

import ipb_cli as cli
import unified_workflow as u
import publish_distributed_thermal as pt
import publish_network as pn
import publish_shell_network_thermal as pnt
from publish_results import store_result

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
        # The archive preserves each source attempt and treats an exact repeat
        # as a no-op after checking both the incoming and archived evidence.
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
    store_result(run,raw,root/"results",source_name="GitHub Actions Windows FEMM 4.2 (unified)")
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
