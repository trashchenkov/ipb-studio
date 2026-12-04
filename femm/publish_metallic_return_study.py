"""Publish a complete, validated metallic-return FEMM study."""
import argparse
from pathlib import Path
import re
import math
import geometry_study as gs
import shell_connection_study as sc
import metallic_return_study as m

def same_numeric(a,b):
    """Re-identification crosses Python/platform versions; compare roundoff only."""
    if isinstance(a,dict) and isinstance(b,dict):
        return a.keys()==b.keys() and all(same_numeric(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):
        return len(a)==len(b) and all(same_numeric(x,y) for x,y in zip(a,b))
    if type(a) in (int,float) and type(b) in (int,float):
        return math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-15)
    return a==b

def publish(run,source,out,repo):
    assert run["name"]=="IPB explicit metallic return study" and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    s=gs.read(source/"study.json");model=s["model"]
    assert s["schema"]=="ipb-metallic-return-study-v1" and s["length_m"]==m.LENGTH_M and s["return_path"]==m.RETURN
    assert list(model["basis_records"])==list(m.BASIS)
    for name in m.BASIS:assert model["basis_records"][name]["job"]==m.basis_job(name)
    recovered=m.identify(model["basis_records"])
    for k in ("source_loop_voltage_V_per_m","loop_impedance_ohm_per_m","reciprocity_residual"):
        assert same_numeric(recovered[k],model[k]), f"Reidentified {k} differs beyond rounding tolerance"
    for n in ("ideal","floating"):assert 0<=model[n+"_current_relative_error"]<.005
    assert [a["case"] for a in s["cases"]]==list(m.CASES)
    for a in s["cases"]:
        name=a["case"];c=m.CASES[name]
        assert all(a[k]==c[k] for k in c)
        assert a["actual"]["job"]==m.direct_job(model,name)
        I=m.solve(model,m.LENGTH_M,c["shell_links_microohm"],c["return_links_microohm"])
        B,P=m.prediction(model,I);r=a["actual"];target=r["external_samples_mT"]
        assert len(target)==72 and max(abs(x-y) for x,y in zip(B,target))/max(target)<.005
        assert abs(P/r["losses_W_per_m"]["total"]-1)<.005
        assert sc.vnorm(sc.subtract(I,sc.uv(r["currents_rms_A"])))/max(1,sc.vnorm(I))<.005
        assert 0<=a["loop_residual_relative"]<.001
    rid=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    s["provenance"]={"workflow_run_id":rid,"source_commit_sha":run["head_sha"],"status":"direct FEMM return closure checks passed"}
    gs.dump(out/f"run-{rid}.json",s)
    (out/f"run-{rid}.md").write_text((source/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{rid}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-metallic-return-index-v1","run_id":rid,"source_commit_sha":run["head_sha"],"path":f"run-{rid}.json"})

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
