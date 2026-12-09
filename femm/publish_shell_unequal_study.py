"""Archive only a completed, independently verified unequal-link FEMM study."""
import argparse
import re
from pathlib import Path
import geometry_study as gs
import shell_unequal_study as u
import shell_length_study as sl
from numeric_validation import same_numeric

def publish(run,source,out,repo):
    assert run["name"]=="IPB unequal end-link resistance study"
    assert run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    data=gs.read(source/"study.json");base,response=u.load_sources()
    assert data["schema"]=="ipb-unequal-end-resistance-study-v1"
    assert data["response_run_id"]==u.LENGTH_RUN and data["response_commit_sha"]==u.LENGTH_SHA
    assert [r["case"] for r in data["cases"]]==list(u.CASES)
    for r in data["cases"]:
        v=u.CASES[r["case"]]
        assert same_numeric(r["actual"]["job"],u.job_for(base,r["case"])), "Unexpected direct FEMM job"
        sl.errors(u.predict(base,response,r["length_m"],v),r["actual"])
        assert r["loop_residual_relative"]<.001
    rid=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    data["provenance"]={"workflow_run_id":rid,"source_commit_sha":run["head_sha"],"status":"direct field/circuit checks passed"}
    gs.dump(out/f"run-{rid}.json",data)
    (out/f"run-{rid}.md").write_text((source/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{rid}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-unequal-end-index-v1","run_id":rid,"source_commit_sha":run["head_sha"],"path":f"run-{rid}.json"})

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
