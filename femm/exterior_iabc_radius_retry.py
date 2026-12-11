#!/usr/bin/env python3
"""Reuse exactly three successful producer ZIPs; never adopt the timed-out fourth."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import workflow_artifacts as wa
import exterior_iabc_metal_radius as study
import openfoam_kg1978_pinned_summary as guard
import geometry_study as gs

SOURCE=(48773348683,"8a7848635a735edaff432249eafc20f33112b6d4","IPB IABC metal mesh and radius diagnostic",
        ".github/workflows/exterior-iabc-metal-radius.yml","failure")
PINS={
 "circle-metal":(149943076942,16518206962,"9bef61b9cc59a936a72b2842408fdcab5407af117efed02d63c37bfd6b24763d"),
 "circle-radius":(149943076997,16520018269,"ad553a9403badb481f930a715db03c77caec6672c29ea65b5496752568c6377a"),
 "angles-metal":(149943077021,16519980924,"d208867e0063279d793eee693fa0ae0d12e2b4ee5e689324935207a58f154831"),
}

def retrieve(repo,root):
    rid=SOURCE[0];run=wa.fetch_run(repo,rid,1)
    guard.check_source(run,repo,SOURCE);guard.check_source(wa.fetch_run(repo,rid),repo,SOURCE)
    jobs=wa.api_json(repo,f"actions/runs/{rid}/attempts/1/jobs?per_page=100")["jobs"]
    artifacts=wa.list_artifacts(repo,rid);receipts=[]
    for state,(jid,aid,digest) in PINS.items():
        found=[j for j in jobs if j["id"]==jid and j["name"]==f"solve ({state})"]
        assert len(found)==1 and found[0]["status"]=="completed" and found[0]["conclusion"]=="success"
        assert any(s["name"]=="Run actions/upload-artifact@v4" and s["conclusion"]=="success" for s in found[0]["steps"])
        name=f"iabc-metal-radius-raw-{state}-1"
        a=guard.check_artifact(artifacts,run,name,aid,digest)
        with tempfile.TemporaryDirectory() as d:
            z=Path(d)/"raw.zip"
            with z.open("wb") as f:subprocess.run(["gh","api",f"repos/{repo}/actions/artifacts/{aid}/zip"],stdout=f,check=True)
            wa.extract_checked(z,root/state,a["digest"])
        receipts.append(dict(state=state,run_id=rid,run_attempt=1,source_commit_sha=SOURCE[1],
            producer_job_id=jid,source_conclusion="failure",producer_conclusion="success",id=aid,digest=a["digest"]))
    guard.check_source(wa.fetch_run(repo,rid),repo,SOURCE)
    return receipts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True);p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();receipts=retrieve(a.repo,a.root)
    study.summary(a.repo,a.root,a.out)
    result=gs.read(a.out/"result.json");result["reused_successful_producers"]=receipts
    result["new_real_solves"]=1;gs.dump(a.out/"result.json",result)
