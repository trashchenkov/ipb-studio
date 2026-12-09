"""Archive the exact successful field/circuit study and its report."""
import argparse
import json
from pathlib import Path
import re
import shell_connection_study as s
import geometry_study as gs
from numeric_validation import same_numeric

def publish(run,source,out,repo):
    assert run["name"]=="IPB finite end resistance study"
    assert run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    data=gs.read(source/"study.json")
    assert data["schema"]=="ipb-end-resistance-study-v1" and data["model"]["length_m"]==s.LENGTH_M
    assert [r["resistance_mohm_per_shell"] for r in data["cases"]]==list(s.RESISTANCES_MOHM)
    for r in data["cases"]:
        assert same_numeric(r["job"],s.model_job(data["model"],r["resistance_mohm_per_shell"])), "Unexpected direct FEMM job"
        assert r["loop_residual_relative"]<.001
        assert len(r["external_samples_mT"])==72
    assert data["model"]["bonded_current_relative_error"]<.005 and data["zero_R_field_relative_error"]<.02
    run_id=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    data["provenance"]={"workflow_run_id":run_id,"source_commit_sha":run["head_sha"],
        "workflow_run_attempt":run["run_attempt"],"status":"field/circuit closure checks passed"}
    gs.dump(out/f"run-{run_id}.json",data)
    (out/f"run-{run_id}.md").write_text((source/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{run_id}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-shell-connection-index-v1","run_id":run_id,
        "source_commit_sha":run["head_sha"],"path":f"run-{run_id}.json"})

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
