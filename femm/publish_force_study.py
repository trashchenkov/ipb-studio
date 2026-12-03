"""Preserve actual, successfully checked FEMM force-study artifacts."""
import argparse
import json
from pathlib import Path
import re
import shutil

CASES=("circular-row-bonded-h4","four_angles-row-bonded-h4","four_angles-row-bonded-h2","four_angles-triangle-isolated-h4")
def main():
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args()
    r=json.loads(a.run.read_text(encoding="utf-8"))
    assert r["name"]=="IPB element-wise Lorentz force pilot" and r["status"]=="completed" and r["conclusion"]=="success"
    assert r["head_branch"]=="main" and r["head_repository"]["full_name"]==a.repo
    assert re.fullmatch(r"[0-9a-f]{40}",r["head_sha"])
    run=int(r["id"]);dest=a.out/f"run-{run}";dest.mkdir(parents=True,exist_ok=True)
    provenance={"workflow_run_id":run,"source_commit_sha":r["head_sha"],"workflow_run_attempt":r["run_attempt"],"status":"FEMM element and block integral checks passed"}
    def dump(path,value):
        path.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")
    for case in CASES:
        folder=a.source/("force-report-"+case)
        s=json.loads((folder/"force-study.json").read_text(encoding="utf-8"))
        job=s["job"];g=job["geometry"];solver=job["solver"]
        assert s["schema"]=="ipb-force-density-v1" and solver["force_density_export"] is True
        assert case==f"{g.get('conductor_shape','circular')}-{'triangle' if 'phase_centers_mm' in g else 'row'}-{job['electrical']['mode']}-h{solver['mesh_mm']}"
        assert len(s["regions"])==6 and all(len(v["sectors"])==72 for v in s["regions"])
        assert len(s["profiles"])==(12 if g.get("conductor_shape")=="four_angles" else 0)
        for item in s["regions"]+s["profiles"]:
            assert len(item["validation"])==6 and all(0<=v["absolute_error_N_per_m"]<=v["tolerance_N_per_m"] for v in item["validation"].values())
        target=dest/case;target.mkdir(exist_ok=True)
        s["provenance"]=provenance;dump(target/"force-study.json",s)
        for name in ("mean.png","instant_y.png","REPORT.md"):
            path=folder/name;assert path.is_file() and path.stat().st_size>0
            if name.endswith(".png"):assert path.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
            shutil.copy2(path,target/name)
    dump(a.out/"index.json",{"schema":"ipb-force-index-v1","run_id":run,"source_commit_sha":r["head_sha"],"cases":list(CASES)})
if __name__=="__main__":main()
