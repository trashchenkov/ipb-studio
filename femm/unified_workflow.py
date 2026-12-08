#!/usr/bin/env python3
"""Immutable single-entry workflow contract; no commands from JSON.

The calculation job uses read-only repository permissions. Publication
consent and the exact input are carried alongside the raw calculation,
then checked independently by the verification and publication jobs.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import sys

import ipb_cli as cli

NAME="IPB unified user calculation"
SCHEMA="ipb-unified-workflow-intent-v1"
PROOF="ipb-unified-workflow-verification-v1"
EXAMPLE="femm/parameter_cases/custom-centers.json"
COUPLED_EXAMPLE="femm/network_thermal_cases/circular-custom.json"
RETURN_THERMAL_EXAMPLE="femm/return_thermal_cases/circular-loaded-G.json"

def identity(run,attempt,sha):
    run=int(run);attempt=int(attempt)
    if run<=0 or attempt<=0 or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("Invalid workflow identity")
    return dict(run_id=run,run_attempt=attempt,source_commit_sha=sha)

def parse_request(raw):
    if not raw or len(raw)>60000:
        raise ValueError("Supply a nonempty JSON request no larger than 60000 bytes")
    def unique(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError("Duplicate JSON key: "+k)
            d[k]=v
        return d
    def bad_constant(value):raise ValueError("Nonfinite JSON constant: "+value)
    def finite_float(value):
        x=float(value)
        if not math.isfinite(x):raise ValueError("Nonfinite JSON number")
        return x
    return json.loads(raw,object_pairs_hook=unique,parse_constant=bad_constant,parse_float=finite_float)

def prepare(out):
    event=os.environ["GITHUB_EVENT_NAME"]
    supplied=os.environ.get("IPB_JOB_JSON","")
    consent=os.environ.get("IPB_PUBLISH","").lower()
    if event=="workflow_dispatch":
        if consent not in ("true","false"):raise ValueError("Explicit publication option required")
        raw=supplied.encode("utf-8")
        publish=consent=="true"
    elif event=="push":
        raw=(cli.REPO/(RETURN_THERMAL_EXAMPLE if os.environ.get("IPB_RETURN_THERMAL_SMOKE")=="true" else COUPLED_EXAMPLE if os.environ.get("IPB_COUPLED_SMOKE")=="true" else EXAMPLE)).read_bytes();publish=False
    else:raise ValueError("Unexpected event")
    request=parse_request(raw)
    if cli.dispatch(request) in cli.LOCAL_ONLY:raise ValueError("This mode is local-only until cloud publication is verified")
    pre=cli.preflight(request)
    out.mkdir(parents=True,exist_ok=False)
    (out/"input.json").write_bytes(raw)
    intent=dict(schema=SCHEMA,**identity(os.environ["GITHUB_RUN_ID"],os.environ["GITHUB_RUN_ATTEMPT"],os.environ["GITHUB_SHA"]),
                event=event,publish_result=publish,kind=pre["kind"],request_sha256=cli.digest(out/"input.json"))
    cli.gs.dump(out/"intent.json",intent)
    print("Prepared",intent["kind"],"publication opt-in",publish,flush=True)

def validate_intent(bundle,expected):
    intent=cli.gs.read(bundle/"intent.json")
    assert set(intent)=={"schema","run_id","run_attempt","source_commit_sha","event","publish_result","kind","request_sha256"}
    assert intent["schema"]==SCHEMA and all(intent[k]==v for k,v in expected.items())
    assert intent["event"] in ("push","workflow_dispatch") and type(intent["publish_result"]) is bool
    assert intent["event"]!="push" or not intent["publish_result"]
    source=bundle/"input.json"
    assert re.fullmatch(r"[a-f0-9]{64}",intent["request_sha256"])
    assert cli.digest(source)==intent["request_sha256"]
    request=parse_request(source.read_bytes())
    assert cli.dispatch(request)==intent["kind"] and intent["kind"] not in cli.LOCAL_ONLY
    return intent,request

def verify_bundle(bundle,expected):
    intent,request=validate_intent(bundle,expected)
    calc=bundle/"calculation";manifest=cli.gs.read(calc/"manifest.json")
    assert manifest["source_version"]["repository_commit_sha"]==intent["source_commit_sha"]
    assert (calc/"request.json").read_bytes()==(bundle/"input.json").read_bytes()
    verified=cli.verify(calc)
    assert verified["kind"]==intent["kind"] and verified["request_sha256"]==intent["request_sha256"]
    return intent,request,verified

def make_proof(bundle,out,expected):
    intent,request,v=verify_bundle(bundle,expected)
    from report_local import build
    report=build(bundle/"calculation")
    assert report["kind"]==intent["kind"] and report["request_sha256"]==v["request_sha256"] and report["result_sha256"]==v["result_sha256"]
    proof=dict(schema=PROOF,**expected,event=intent["event"],publish_result=intent["publish_result"],
               kind=intent["kind"],request_sha256=v["request_sha256"],result_sha256=v["result_sha256"],
               report_sha256=report["report_sha256"],report_pages=report["pages"])
    out.mkdir(parents=True,exist_ok=False)
    import shutil
    shutil.copyfile(bundle/"calculation"/"report.pdf",out/"report.pdf")
    cli.gs.dump(out/"verification.json",proof)
    print(json.dumps(proof,ensure_ascii=False),flush=True)

def validate_proof(bundle,proof_dir,expected):
    intent,request,v=verify_bundle(bundle,expected)
    proof=cli.gs.read(proof_dir/"verification.json")
    assert set(proof)=={"schema","run_id","run_attempt","source_commit_sha","event","publish_result","kind",
                       "request_sha256","result_sha256","report_sha256","report_pages"}
    assert proof["schema"]==PROOF and all(proof[k]==x for k,x in expected.items())
    for k in ("kind","event","publish_result","request_sha256"):assert proof[k]==intent[k]
    assert proof["result_sha256"]==v["result_sha256"] and cli.digest(proof_dir/"report.pdf")==proof["report_sha256"]
    from report_local import check_pdf
    pages=check_pdf(proof_dir/"report.pdf",v["request_sha256"],v["result_sha256"],"local-"+v["request_sha256"][:16],v["kind"])
    assert pages==proof["report_pages"]
    return intent,request,v

def env_identity():
    return identity(os.environ["GITHUB_RUN_ID"],os.environ["GITHUB_RUN_ATTEMPT"],os.environ["GITHUB_SHA"])

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("task",choices=["prepare","verify"])
    p.add_argument("--bundle",type=Path,required=True);p.add_argument("--proof",type=Path)
    a=p.parse_args()
    if a.task=="prepare":prepare(a.bundle)
    else:make_proof(a.bundle,a.proof,env_identity())
