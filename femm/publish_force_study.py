"""Archive only completed verified real force-study runs, retaining all series."""
import argparse
import itertools
import json
from pathlib import Path
import re
import shutil
import force_study as nominal
import fault_force_study as scaling
import agrawal_force_study as agrawal
from study_archive import entry, provenance, encoded_json, write_immutable, atomic_json, order
from archive_attempts import source_attempt

def specs(name):
    if name=="IPB element-wise Lorentz force pilot":
        return "nominal", "force-report-", {f"{s}-{l}-{m}-h{h}":nominal.job_for(s,l,m,h) for s,l,m,h in nominal.CASES}
    if name=="IPB AB harmonic distributed force study":
        return "scaling","ab-report-", {scaling.key(m,ka,h):scaling.job_for(m,ka,h) for m in scaling.MODES for ka,h in scaling.STATES}
    if name=="IPB Agrawal rated harmonic force study":
        return "agrawal","agrawal-force-report-", {agrawal.key(*k):agrawal.job_for(*k) for k in itertools.product(agrawal.SHAPES,agrawal.MODES,agrawal.REGIMES)}
    raise ValueError("Unsupported workflow")

def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")

def publish(run,source,out,repo):
    assert run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    kind,prefix,cases=specs(run["name"])
    run_id=int(run["id"])
    source_provenance=provenance(run,repo,"FEMM element and block integral checks passed")
    payload={}
    for case,expected in cases.items():
        suffix=case.removeprefix("ab-") if kind=="scaling" else case
        folder=source/(prefix+suffix)
        s=json.loads((folder/"force-study.json").read_text(encoding="utf-8"))
        assert s["schema"]=="ipb-force-density-v1" and s["job"]==expected, f"Unexpected job: {case}"
        assert len(s["regions"])==6 and all(len(r["sectors"])==72 for r in s["regions"])
        assert len(s["profiles"])==(12 if expected["geometry"].get("conductor_shape")=="four_angles" else 0)
        for item in s["regions"]+s["profiles"]:
            assert set(item["validation"])==set(nominal.COMPONENTS)
            assert all(0<=v["absolute_error_N_per_m"]<=v["tolerance_N_per_m"] for v in item["validation"].values())
        s["provenance"]=source_provenance
        payload[case+"/force-study.json"]=encoded_json(s)
        for name in ("mean.png","instant_y.png","REPORT.md"):
            p=folder/name;assert p.is_file() and p.stat().st_size>0
            if name.endswith(".png"):assert p.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
            payload[case+"/"+name]=p.read_bytes()
    path=out/"index.json"
    index=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema":"ipb-force-index-v2","runs":[]}
    assert index["schema"] in ("ipb-force-index-v1","ipb-force-index-v2")
    runs=[{**{k:index[k] for k in ("run_id","source_commit_sha","cases")},"kind":"nominal"}] if index["schema"]=="ipb-force-index-v1" else index["runs"]
    record=entry(run,repo,kind=kind,cases=list(cases))
    record.pop("path");record.pop("report_path")
    key=lambda r:(r["kind"],r["run_id"],source_attempt(r))
    previous=[r for r in runs if key(r)==key(record)]
    assert len(previous)<=1 and (not previous or previous[0]==record),"Published force study identity cannot change"
    runs=sorted([r for r in runs if key(r)!=key(record)]+[record],key=order,reverse=True)
    write_immutable(out/record["id"],payload,archive_root=out)
    atomic_json(path,{"schema":"ipb-force-index-v2","runs":runs})
    return record

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args()
    publish(json.loads(a.run.read_text(encoding="utf-8")),a.source,a.out,a.repo)
