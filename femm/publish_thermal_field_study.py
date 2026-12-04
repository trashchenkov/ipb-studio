"""Publish complete fixed-loss thermal fields only after independent NPZ checks."""
import argparse
import math
from pathlib import Path
import re
import shutil
import geometry_study as gs
import thermal_field_study as t

def close(a,b,tol=1e-8):
    return math.isfinite(a) and math.isfinite(b) and abs(a-b)<=tol*max(1,abs(a),abs(b))

def verify_case(d,folder):
    import numpy as np
    assert d["schema"]=="ipb-thermal-field-v1" and d["settings"]==t.SETTINGS
    with np.load(folder/"thermal-field.npz",allow_pickle=False) as raw:
        xy,tri,grp,T,q=[raw[k] for k in ("xy_m","triangles","groups","T_C","q_W_m3")]
    assert xy.shape==(d["mesh"]["nodes"],2) and tri.shape==(d["mesh"]["triangles"],3)
    assert len(T)==len(xy) and len(grp)==len(tri) and q.shape==(len(tri),3)
    assert np.all(np.isfinite(T)) and np.all(T>=t.SETTINGS["ambient_C"]-1e-6) and np.all(np.isfinite(q)) and np.all(q>=0)
    assert np.issubdtype(tri.dtype,np.integer) and np.all(tri>=0) and np.all(tri<len(xy))
    area,*_=t.mesh_geometry(xy,tri);edges,eg=t.exterior_edges(tri,grp)
    assert len(edges)==d["mesh"]["outer_edges"] and set(eg)=={11,12,13}
    assert len(d["regions"])==6 and {r["group"] for r in d["regions"]}=={1,2,3,11,12,13}
    for r in d["regions"]:
        mask=grp==r["group"]
        stats=t.group_stats(T,tri,area,mask)
        assert all(close(stats[k],r[k]) for k in stats)
        p=float(np.dot(area[mask],q[mask].mean(axis=1)))
        assert close(p,r["mapped_loss_W_per_m"])
        assert abs(p/r["FEMM_loss_W_per_m"]-1)<.001 and r["J_formula_relative_error"]<.001
    assert np.all(q[grp>=30]==0)
    length=np.linalg.norm(xy[edges[:,1]]-xy[edges[:,0]],axis=1)
    u=np.array([(1-math.sqrt(.6))/2,.5,(1+math.sqrt(.6))/2])
    N=np.stack((1-u,u),axis=1);w=np.array([5/18,8/18,5/18])
    temp=T[edges]@N.T;amb=t.SETTINGS["ambient_C"]
    conv=t.SETTINGS["h_out_W_m2K"]*(temp-amb)
    rad=t.SETTINGS["eps_shell_outer"]*t.SB*((temp+t.K0)**4-(amb+t.K0)**4)
    cv=length*(conv@w);rd=length*(rad@w)
    assert len(d["phase_heat_balance"])==3
    for i,r in enumerate(d["phase_heat_balance"],1):
        p=float(np.dot(area[grp%10==i],q[grp%10==i].mean(axis=1)))
        a,b=float(cv[eg==10+i].sum()),float(rd[eg==10+i].sum())
        assert r["phase"]=="ABC"[i-1] and close(p,r["source_W_per_m"]) and close(a,r["outer_convection_W_per_m"]) and close(b,r["outer_radiation_W_per_m"])
        assert abs(a+b-p)/max(1,p)<1e-6

def publish(run,source,out,repo):
    assert run["name"]=="IPB distributed steady thermal field" and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    s=gs.read(source/"thermal-field-summary"/"study.json")
    assert s["schema"]=="ipb-thermal-field-study-v1"
    assert [r["case"] for r in s["cases"]]==[t.key(*k) for k in t.CASES]
    rid=int(run["id"]);out.mkdir(parents=True,exist_ok=True)
    for k,d in zip(t.CASES,s["cases"]):
        name=t.key(*k);f=source/("heat-report-"+name)
        assert d==gs.read(f/"thermal-study.json") and d["job"]==t.job_for(*k)
        verify_case(d,f)
        target=out/f"run-{rid}"/name;target.mkdir(parents=True,exist_ok=True)
        for file in ("temperature.png","metal-detail.png","REPORT.md"):
            p=f/file;assert p.is_file() and p.stat().st_size>0
            if p.suffix==".png":assert p.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
            shutil.copy2(p,target/file)
    s["provenance"]={"workflow_run_id":rid,"source_commit_sha":run["head_sha"],"status":"distributed losses and numerical heat balance verified"}
    gs.dump(out/f"run-{rid}.json",s)
    (out/f"run-{rid}.md").write_text((source/"thermal-field-summary"/"REPORT.md").read_text(encoding="utf-8")+f"\nSource: https://github.com/{repo}/actions/runs/{rid}, commit {run['head_sha']}.\n",encoding="utf-8")
    gs.dump(out/"index.json",{"schema":"ipb-thermal-field-index-v1","run_id":rid,"source_commit_sha":run["head_sha"],"path":f"run-{rid}.json"})

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
