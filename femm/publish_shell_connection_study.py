"""Archive the exact successful field/circuit study and its report."""
import argparse
from study_archive import publish_summary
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
    return publish_summary(run,data,(source/"REPORT.md").read_text(encoding="utf-8"),out,repo,
                           "ipb-shell-connection-index-v1","field/circuit closure checks passed")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
