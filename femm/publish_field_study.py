"""Archive a verified completed study report with explicit run provenance.
The original study's summarize job already checked every raw FEMM result.
Do not mark a numerical diagnostic REVIEW as PASS merely because CI succeeded.
"""
import argparse
import json
import re
from pathlib import Path
from study_archive import publish_summary

KINDS={
    "IPB nominal geometry and mesh study (24 FEMM solves)":("ipb-nominal-geometry-study-v1","ipb-geometry-study-report"),
    "IPB external field sensitivity (24 FEMM solves)":("ipb-external-field-sensitivity-v1","ipb-external-field-report"),
}

def publish(run,source,out,repo):
    assert run["name"] in KINDS
    assert run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    expected,_=KINDS[run["name"]]
    study=json.loads((source/"study.json").read_text(encoding="utf-8"))
    report=(source/"REPORT.md").read_text(encoding="utf-8")
    assert study["schema"]==expected and len(study["cases"])==24 and len(study["probes_mm"])==72
    assert len({c["case"] for c in study["cases"]})==24
    assert all(len(c["external_samples_mT"])==72 for c in study["cases"])
    assert "provenance" not in study
    return publish_summary(run,study,report,out,repo,"ipb-field-study-index-v1",
                           "successful-study-raw-output-checks-passed",single=False,extra={"schema":expected})

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--repo",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    publish(json.loads(a.run.read_text(encoding="utf-8")),a.source,a.out,a.repo)
if __name__=="__main__":main()
