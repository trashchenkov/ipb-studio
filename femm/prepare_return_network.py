"""Prepare return network jobs with the same validation for manual and regression runs."""
import json
import os
from pathlib import Path
import return_network as n

CASES=Path(__file__).resolve().parent/"return_network_cases"

def prepare(raw,out):
    inputs=[("user",json.loads(raw))] if raw.strip() else [(p.stem,json.loads(p.read_text(encoding="utf-8"))) for p in sorted(CASES.glob("*.json"))]
    if not inputs:raise ValueError("No return network cases")
    for _,job in inputs:n.preflight(job)
    out.mkdir(parents=True,exist_ok=False)
    for name,job in inputs:(out/(name+".json")).write_text(json.dumps(job,allow_nan=False),encoding="utf-8")
    return [name for name,_ in inputs]

if __name__=="__main__":
    cases=prepare(os.environ.get("IPB_JOB_JSON",""),Path("jobs"))
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:f.write("matrix="+json.dumps(cases)+"\n")
