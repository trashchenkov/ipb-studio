"""Archive only the validated segmented-return FEMM study."""
import argparse
from pathlib import Path
import re
import geometry_study as gs
import segmented_return_study as m
import shell_connection_study as sc
from publish_metallic_return_study import same_numeric

def publish(run,source,out,repo):
    assert run["name"]=="IPB segmented metallic return study" and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo and re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    s=gs.read(source/"study.json");base=m.load_source();model=base["model"]
    assert s["schema"]=="ipb-segmented-return-study-v1" and s["source_run_id"]==m.BASE_RUN and s["source_commit_sha"]==m.BASE_SHA
    assert s["return_path"]==base["return_path"] and [a["case"] for a in s["cases"]]==list(m.CASES)
    for a in s["cases"]:
        c=m.CASES[a["case"]];assert all(a[k]==c[k] for k in c)
        L,R,G=c["lengths_m"],c["shell_links_microohm"],c["return_links_microohm"]
        p=m.predict(model,L,R,G);direct=a["direct_sections"];assert len(direct)==len(L)
        for k,r in enumerate(direct):
            assert same_numeric(r["job"],m.job_for(model,a["case"],k))
            target=r["external_samples_mT"];v=p["sections"][k]
            assert len(target)==72 and max(abs(x-y) for x,y in zip(v["external_samples_mT"],target))/max(target)<.005
            assert abs(v["section_loss_W_per_m"]/r["losses_W_per_m"]["total"]-1)<.005
            assert sc.vnorm(sc.subtract(sc.uv(v["currents_rms_A"]),sc.uv(r["currents_rms_A"])))<.005*max(1,sc.vnorm(sc.uv(r["currents_rms_A"])))
        q=m.closure(model,L,R,G,[sc.uv(r["currents_rms_A"]) for r in direct],[sc.uv(r["loop_conductor_voltage_rms_V_per_m"]) for r in direct],sum(l*r["losses_W_per_m"]["total"] for l,r in zip(L,direct)))
        assert abs(q["link_losses_W"]-a["network"]["link_losses_W"])<1
    rid=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    s["provenance"]={"workflow_run_id":rid,"source_commit_sha":run["head_sha"],"status":"direct FEMM and exact open-link closure verified"}
    gs.dump(out/f"run-{rid}.json",s)
    (out/f"run-{rid}.md").write_text((source/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{rid}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-segmented-return-index-v1","run_id":rid,"source_commit_sha":run["head_sha"],"path":f"run-{rid}.json"})
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
