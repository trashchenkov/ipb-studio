#!/usr/bin/env python3
"""Pinned report-only summary of three successfully completed KG1978 producers.
The failed parent workflow is not reclassified as successful. The exception
is scoped to its two successful jobs and their exact immutable report ZIPs.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import subprocess
import tempfile
import geometry_study as gs
import workflow_artifacts as wa
import openfoam_kg1978_long_history as history

REPO="trashchenkov/ipb-studio"
ORIGINAL=(48753897695,"cf65162bfea8bcf0c3e1d39df64152b33a4a75fa",
          "IPB KG1978 extended history and time-step control",
          ".github/workflows/kg1978-long-history.yml","failure")
RETRY=(48754557515,"f897aa24d5f86ae03eb7c2b52c03dfe2b3564b91",
       "IPB KG1978 medium continuation retry",
       ".github/workflows/kg1978-medium-retry.yml","success")
PINS={
 "medium":(RETRY,149878776818,"kg1978-medium-retry-report-medium-1",16505451824,
           "cdc03c9ce391b2cf7a9423a16ce2b33923073bcce5999f70ac1889f732569764"),
 "fine":(ORIGINAL,149876492546,"kg1978-long-history-report-fine-1",16506788753,
         "caf0197ef4dde3636bec87819aa4b62525b1c5b9d7bb9b3ff77a2bbd00c41975"),
 "medium-half-step":(ORIGINAL,149876492515,"kg1978-long-history-report-medium-half-step-1",16503854010,
                     "1d21918531de78b9912108bd7f60e3d20368ade9d4fa367de78c6ab1cdd4a051"),
}
require=history.require

def check_source(run,repo,source):
    rid,sha,name,path,conclusion=source
    require(repo==REPO and run["id"]==rid and run["run_attempt"]==1
        and run["head_sha"]==sha and run["name"]==name and run["path"]==path
        and run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
        and run["event"]=="push" and run["status"]=="completed" and run["conclusion"]==conclusion,
        "Unexpected pinned workflow identity/outcome")

def check_producer(jobs,case,jid):
    found=[j for j in jobs if j["id"]==jid and j["name"]==f"solve ({case})"]
    require(len(found)==1,"Wrong producer job")
    j=found[0]
    require(j["status"]=="completed" and j["conclusion"]=="success","Unsuccessful producer")
    uploads=[s for s in j["steps"] if s["name"]=="Run actions/upload-artifact@v4"]
    require(len(uploads)==2 and all(s["conclusion"]=="success" for s in uploads),
            "Producer did not complete both uploads")

def check_artifact(artifacts,run,name,aid,digest):
    found=[a for a in artifacts if a["id"]==aid or a["name"]==name]
    require(len(found)==1,"Ambiguous pinned artifact")
    a=found[0];r=a["workflow_run"]
    require(a["id"]==aid and a["name"]==name and a["digest"]=="sha256:"+digest
        and a["expired"] is False and r["id"]==run["id"] and r["head_sha"]==run["head_sha"]
        and r["head_branch"]=="main" and r["head_repository_id"]==run["head_repository"]["id"],
        "Wrong immutable report")
    require(wa.timestamp(run["run_started_at"])<wa.timestamp(a["created_at"])<=wa.timestamp(run["updated_at"]),
        "Report outside pinned attempt")
    return a

def retrieve(repo,case,dest):
    source,jid,name,aid,digest=PINS[case];rid=source[0]
    run=wa.fetch_run(repo,rid,1)
    check_source(run,repo,source);check_source(wa.fetch_run(repo,rid),repo,source)
    jobs=wa.api_json(repo,f"actions/runs/{rid}/attempts/1/jobs?per_page=100")["jobs"]
    check_producer(jobs,case,jid)
    a=check_artifact(wa.list_artifacts(repo,rid),run,name,aid,digest)
    with tempfile.TemporaryDirectory() as d:
        zip_path=Path(d)/"artifact.zip"
        with zip_path.open("wb") as stream:
            subprocess.run(["gh","api",f"repos/{repo}/actions/artifacts/{aid}/zip"],stdout=stream,check=True)
        wa.extract_checked(zip_path,dest,a["digest"])
    check_source(wa.fetch_run(repo,rid),repo,source)
    result=gs.read(dest/"result.json")
    _,start,ends,factor=history.CASES[case]
    require(result["schema"]=="ipb-kg1978-long-history-v1" and result["case"]==case
        and result["source_end"]==start and result["step_factor"]==factor
        and tuple(s["end_freefall"] for s in result["stages"])==ends,
        "Unexpected completed trajectory")
    return dict(run_id=rid,run_attempt=1,source_commit_sha=source[1],source_conclusion=source[4],
        producer_job_id=jid,producer_conclusion="success",id=aid,name=name,digest=a["digest"],created_at=a["created_at"])

def run(repo,root,out):
    root.mkdir(parents=True,exist_ok=False)
    receipts={case:retrieve(repo,case,root/case) for case in PINS}
    history.summary(root,out)
    result=gs.read(out/"result.json")
    result["report_source_artifacts"]=receipts
    result["raw_replay_performed"]=False
    gs.dump(out/"result.json",result)
    with (out/"REPORT.md").open("a",encoding="utf-8") as stream:
        stream.write("\nReport-only aggregation of exact successful producers; original parent failed. No new solve or independent RAW replay.\n")
        for case,r in receipts.items():
            stream.write(f"- {case}: run {r['run_id']}/1, job {r['producer_job_id']}, artifact {r['id']}, {r['digest']}\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();run(a.repo,a.root,a.out)
