"""Reuse complete, exact-job, raw-validated FEMM outputs from a previous run.
Incomplete or mismatched cases are never imported. The new study revalidates all 24.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import geometry_study as gs

def resume(previous,target,run_id):
    reused=[]
    expected={p.name:p for p in target.iterdir() if p.is_dir()}
    seen=set()
    for f in previous.rglob("ipb_result.json"):
        name=f.parent.name
        if name not in expected:continue
        if name in seen:raise ValueError("Duplicate previous case: "+name)
        seen.add(name)
        folder=expected[name]
        job=gs.read(folder/"job.json")
        if gs.read(f).get("job")!=job or gs.read(f.parent/"job.json")!=job:
            print("Reject changed job",name);continue
        try:
            subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(f.parent),"--check-only"],check=True)
            gs.raw_probes(f.parent,job)
        except (subprocess.CalledProcessError, OSError, ValueError, AssertionError, KeyError):
            print("Reject incomplete previous case",name);continue
        mode=job["electrical"]["mode"]
        required=["job.json","ipb_result.json","RESULTS.md",f"case_{mode}.fem",f"case_{mode}.lua",
                  *[f"{k}_{mode}.csv" for k in ("results","field","forces","circuits","external","mesh")]]
        if not all((f.parent/k).is_file() for k in required):
            print("Reject missing evidence",name);continue
        for k in required:shutil.copy2(f.parent/k,folder/k)
        gs.dump(folder/"resume_provenance.json",{"reused_from_workflow_run_id":run_id,"case":name})
        reused.append(name)
    print("Reused",len(reused),"of",len(expected),"cases:",", ".join(reused),flush=True)
    return reused

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--previous",type=Path,required=True)
    p.add_argument("--target",type=Path,required=True)
    p.add_argument("--run-id",type=int,required=True)
    a=p.parse_args();resume(a.previous,a.target,a.run_id)
