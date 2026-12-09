"""Archive only a completed verified intermediate-bond study."""
import argparse
from pathlib import Path
import re
import geometry_study as gs
import shell_intermediate_study as m
import shell_length_study as sl
from numeric_validation import same_numeric

def publish(run,source,out,repo):
    assert run["name"]=="IPB intermediate floating bonding study" and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    s=gs.read(source/"study.json");base,response,_=m.load_sources()
    assert s["schema"]=="ipb-intermediate-bonds-study-v1" and s["base_run_id"]==sl.BASE_RUN
    assert [r["case"] for r in s["cases"]]==list(m.CASES)
    for r in s["cases"]:
        name=r["case"];c=m.CASES[name]
        assert r["lengths_m"]==c["lengths_m"] and r["links_microohm"]==c["links_microohm"]
        pred=m.predict(base,response,r["lengths_m"],r["links_microohm"])
        assert len(r["direct_sections"])==len(r["lengths_m"])
        for i,a in enumerate(r["direct_sections"]):
            assert same_numeric(a["job"],m.job_for(base,name,i)), "Unexpected direct FEMM job"
            sl.errors(pred["sections"][i],a)
        assert max(r["network"]["section_loop_residual_relative"])<.001
    rid=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    s["provenance"]={"workflow_run_id":rid,"source_commit_sha":run["head_sha"],"status":"direct section FEMM and network closure checks passed"}
    gs.dump(out/f"run-{rid}.json",s)
    (out/f"run-{rid}.md").write_text((source/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{rid}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-intermediate-bonds-index-v1","run_id":rid,"source_commit_sha":run["head_sha"],"path":f"run-{rid}.json"})

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
