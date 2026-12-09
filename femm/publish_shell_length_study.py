"""Archive only the successful length-dependent study."""
import argparse
from pathlib import Path
import re
import geometry_study as gs
import shell_length_study as s
from numeric_validation import same_numeric

def publish(run,source,out,repo):
    assert run["name"]=="IPB physical length and end resistance study"
    assert run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    data=gs.read(source/"study.json");base=s.load_base()
    assert data["schema"]=="ipb-shell-length-study-v1" and data["base_run_id"]==s.BASE_RUN and data["base_commit_sha"]==s.BASE_SHA
    assert [(r["length_m"],r["resistance_mohm_per_shell"]) for r in data["cases"]]==list(s.CASES)
    for a in data["cases"]:
        L,R=a["length_m"],a["resistance_mohm_per_shell"]
        assert same_numeric(a["actual"]["job"],s.job_for(base,L,R)), "Unexpected direct FEMM job"
        s.errors(s.predict(base,data["response"],L,R),a["actual"])
        assert a["loop_residual_relative"]<.001
    run_id=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    data["provenance"]={"workflow_run_id":run_id,"source_commit_sha":run["head_sha"],"workflow_run_attempt":run["run_attempt"],"status":"complex response verified against direct FEMM"}
    gs.dump(out/f"run-{run_id}.json",data)
    (out/f"run-{run_id}.md").write_text((source/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{run_id}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-shell-length-index-v1","run_id":run_id,"source_commit_sha":run["head_sha"],"path":f"run-{run_id}.json"})

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
