"""Archive a verified completed study report with explicit run provenance.
The original study's summarize job already checked every raw FEMM result.
Do not mark a numerical diagnostic REVIEW as PASS merely because CI succeeded.
"""
import argparse
import json
import re
from pathlib import Path

KINDS={
    "IPB nominal geometry and mesh study (24 FEMM solves)":("ipb-nominal-geometry-study-v1","ipb-geometry-study-report"),
    "IPB external field sensitivity (24 FEMM solves)":("ipb-external-field-sensitivity-v1","ipb-external-field-report"),
}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--repo",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run=json.loads(a.run.read_text(encoding="utf-8"))
    assert run["name"] in KINDS
    assert run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==a.repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    expected,_=KINDS[run["name"]]
    study=json.loads((a.source/"study.json").read_text(encoding="utf-8"))
    report=(a.source/"REPORT.md").read_text(encoding="utf-8")
    assert study["schema"]==expected and len(study["cases"])==24 and len(study["probes_mm"])==72
    assert len({c["case"] for c in study["cases"]})==24
    assert all(len(c["external_samples_mT"])==72 for c in study["cases"])
    run_id=int(run["id"])
    provenance={"workflow_run_id":run_id,"source_commit_sha":run["head_sha"],"workflow_run_attempt":run["run_attempt"],
                "source_workflow":run["name"],"status":"successful-study-raw-output-checks-passed"}
    assert "provenance" not in study
    study["provenance"]=provenance
    a.out.mkdir(parents=True,exist_ok=True)
    def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")
    dump(a.out/f"run-{run_id}.json",study)
    (a.out/f"run-{run_id}.md").write_text(report+f"\n\nSource: https://github.com/{a.repo}/actions/runs/{run_id}, commit {run['head_sha']}.\n",encoding="utf-8")
    path=a.out/"index.json"
    index=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema":"ipb-field-study-index-v1","runs":[]}
    assert index["schema"]=="ipb-field-study-index-v1"
    entry={"run_id":run_id,"path":f"run-{run_id}.json","schema":expected,"source_commit_sha":run["head_sha"]}
    index["runs"]=sorted([r for r in index["runs"] if r["run_id"]!=run_id]+[entry],key=lambda x:x["run_id"],reverse=True)
    dump(path,index)
if __name__=="__main__":main()
