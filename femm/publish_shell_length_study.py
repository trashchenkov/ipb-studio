"""Archive only the successful length-dependent study."""
import argparse
from study_archive import publish_summary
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
    if "initial_source_provenance" in data["response"]:
        from study_publication import check_upstream
        p=data["response"]["initial_source_provenance"]
        check_upstream(dict(source_provenance=p,source_run_id=p["workflow_run_id"],
                            source_run_attempt=p["workflow_run_attempt"],source_commit_sha=p["source_commit_sha"]),"shell-basis")
        assert p["repository"]==repo
        selection=data["response"]["initial_artifact_selection"]
        assert selection["schema"]=="ipb-workflow-artifact-selection-v1" and selection["run_id"]==p["workflow_run_id"]
        assert selection["run_attempt"]==p["workflow_run_attempt"] and selection["source_commit_sha"]==p["source_commit_sha"]
        assert selection["artifacts"] and all(type(a["id"]) is int and a["id"]>0 and re.fullmatch(r"sha256:[0-9a-f]{64}",a["digest"]) and a.get("run_attempt")==p["workflow_run_attempt"] for a in selection["artifacts"])
    assert [(r["length_m"],r["resistance_mohm_per_shell"]) for r in data["cases"]]==list(s.CASES)
    for a in data["cases"]:
        L,R=a["length_m"],a["resistance_mohm_per_shell"]
        assert same_numeric(a["actual"]["job"],s.job_for(base,L,R)), "Unexpected direct FEMM job"
        s.errors(s.predict(base,data["response"],L,R),a["actual"])
        assert a["loop_residual_relative"]<.001
    return publish_summary(run,data,(source/"REPORT.md").read_text(encoding="utf-8"),out,repo,
                           "ipb-shell-length-index-v1","complex response verified against direct FEMM")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
