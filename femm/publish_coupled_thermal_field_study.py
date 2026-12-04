"""Archive six completed coupled fields; independently check final NPZ and radiosity."""
import argparse
import math
from pathlib import Path
import re
import shutil
import geometry_study as gs
import thermal_field_study as tf
import coupled_thermal_field_study as c
import gap_radiation as rad
from publish_thermal_field_study import verify_case, close

def verify_final(r,folder,raw):
    import numpy as np
    h=r["history"][-1]
    d={"schema":"ipb-thermal-field-v1","settings":tf.SETTINGS,"regions":h["regions"],
       "mesh":h["mesh"],"phase_heat_balance":h["phase_heat_balance"]}
    verify_case(d,folder)
    if r["cooling"]=="surface":
        with np.load(folder/"thermal-field.npz",allow_pickle=False) as f:
            xy,tri,grp,T=[f[k] for k in ("xy_m","triangles","groups","T_C")]
        v=rad.build(xy,tri,grp,r["final_job"]["geometry"],tf.SETTINGS,raw)
        a=h["radiation"]
        assert a["labels"]==v["labels"]
        assert np.allclose(a["lengths_m"],v["lengths_m"],rtol=1e-10,atol=1e-10)
        assert np.allclose(a["view_factors_by_phase"],v["view_factors_by_phase"],rtol=1e-10,atol=1e-10)
        mean=v["surface_weights"]@T
        power=rad.SB*(v["radiation_matrix"]@((mean+rad.K0)**4-(tf.SETTINGS["ambient_C"]+rad.K0)**4))
        assert np.allclose(mean,a["surface_mean_C"],rtol=0,atol=1e-7)
        assert np.allclose(power,a["net_outgoing_W_per_m"],rtol=1e-8,atol=1e-6)
    assert r["final_job"]==c.job_for(r["shape"],r["mode"],h["input_temperatures_C"])

def publish(run,source,out,repo):
    assert run["name"]=="IPB coupled distributed thermal field" and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo and re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    s=gs.read(source/"coupled-thermal-field-summary"/"study.json")
    assert s["schema"]=="ipb-coupled-thermal-field-study-v1" and [a["case"] for a in s["cases"]]==[c.key(*k) for k in c.CASES]
    rid=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    rays={}
    for r in s["cases"]:
        c.verify_result(r)
        folder=source/("coupled-heat-final-"+r["case"])
        assert r==gs.read(folder/"result.json")
        raw=None
        if r["shape"]=="four_angles" and r["cooling"]=="surface":
            if r["shape"] not in rays:rays[r["shape"]]=rad.trace(r["final_job"]["geometry"])
            raw=rays[r["shape"]]
        verify_final(r,folder,raw)
        target=out/f"run-{rid}"/r["case"];target.mkdir(parents=True,exist_ok=True)
        for name in ("temperature.png","metal-detail.png","REPORT.md"):
            p=folder/name;assert p.is_file() and p.stat().st_size>0
            if p.suffix==".png":assert p.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
            shutil.copy2(p,target/name)
    s["provenance"]={"workflow_run_id":rid,"source_commit_sha":run["head_sha"],"status":"converged electrical/thermal histories and final heat and radiation balances verified"}
    gs.dump(out/f"run-{rid}.json",s)
    (out/f"run-{rid}.md").write_text((source/"coupled-thermal-field-summary"/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{rid}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-coupled-thermal-field-index-v1","run_id":rid,"source_commit_sha":run["head_sha"],"path":f"run-{rid}.json"})
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
