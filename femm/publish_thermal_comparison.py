"""Publish verified thermal comparison data from exact successful runs."""
import argparse
from pathlib import Path
import shutil
import geometry_study as gs
import thermal_layout_study as tl
import cooling_sensitivity_study as cs
import thermal_field_study as tf
import gap_radiation as rad
from publish_thermal_field_study import verify_case

def check_run(meta,run,sha,name,repo):
    assert meta["id"]==run and meta["head_sha"]==sha and meta["name"]==name
    assert meta["status"]=="completed" and meta["conclusion"]=="success"
    assert meta["head_branch"]=="main" and meta["head_repository"]["full_name"]==repo
    return {"run_id":run,"source_commit_sha":sha}

def publish(source,out,repo):
    a=check_run(gs.read(source/"triangle-meta.json"),47356617230,"6b0e638a4e42dd4b26d5ea06b7108d17214ab1eb","IPB triangular coupled temperature field",repo)
    b=check_run(gs.read(source/"cooling-meta.json"),47356981307,"ad86a9136f56fe6852c284e312fc726d601e7d45","IPB cooling sensitivity at converged losses",repo)
    tri=gs.read(source/"triangle-thermal-summary"/"study.json");cool=gs.read(source/"cooling-sensitivity-summary"/"study.json")
    assert tri["schema"]=="ipb-thermal-layout-study-v1" and [v["case"] for v in tri["cases"]]==[tl.key(*k) for k in tl.CASES]
    assert cool["schema"]=="ipb-cooling-sensitivity-study-v1" and [v["base_case"] for v in cool["cases"]]==list(cs.BASES)
    out.mkdir(parents=True,exist_ok=True)
    import numpy as np
    for r in tri["cases"]:
        tl.verify(r);folder=source/("triangle-heat-final-"+r["case"]);assert r==gs.read(folder/"result.json")
        h=r["history"][-1]
        verify_case({"schema":"ipb-thermal-field-v1","settings":tf.SETTINGS,"regions":h["regions"],"mesh":h["mesh"],"phase_heat_balance":h["phase_heat_balance"]},folder)
        with np.load(folder/"thermal-field.npz",allow_pickle=False) as f:
            xy,el,grp,T=[f[k] for k in ("xy_m","triangles","groups","T_C")]
        v=rad.build(xy,el,grp,r["final_job"]["geometry"],tf.SETTINGS)
        q=h["radiation"];mean=v["surface_weights"]@T
        assert q["labels"]==v["labels"] and np.allclose(q["view_factors_by_phase"],v["view_factors_by_phase"],rtol=1e-10,atol=1e-10)
        assert np.allclose(mean,q["surface_mean_C"],rtol=0,atol=1e-7)
        power=rad.SB*(v["radiation_matrix"]@((mean+rad.K0)**4-(25+rad.K0)**4))
        assert np.allclose(power,q["net_outgoing_W_per_m"],rtol=1e-8,atol=1e-6)
        dest=out/"triangle"/r["case"];dest.mkdir(parents=True,exist_ok=True)
        for name in ("temperature.png","metal-detail.png","REPORT.md"):
            p=folder/name;assert p.is_file() and p.stat().st_size>0
            if p.suffix==".png":assert p.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
            shutil.copy2(p,dest/name)
    row=gs.read(Path(__file__).resolve().parents[1]/"studies/coupled-thermal-field/run-47354845145.json")
    assert row["provenance"]["workflow_run_id"]==47354845145 and row["provenance"]["source_commit_sha"]==cs.SOURCE_SHA
    for r in cool["cases"]:
        cs.verify(r);assert r==gs.read(source/("cooling-sensitivity-"+r["base_case"])/"result.json")
        ref=next(v for v in row["cases"] if v["case"]==r["base_case"])
        assert r["source_job"]==ref["final_job"] and r["source_temperatures_C"]==ref["history"][-1]["computed_temperatures_C"]
        for q in r["cases"]:
            for a0,b0 in zip(q["regions"],ref["history"][-1]["regions"]):
                assert abs(a0["loss_W_per_m"]-b0["mapped_loss_W_per_m"])<1e-7*max(1,b0["mapped_loss_W_per_m"])
    gs.dump(out/"comparison.json",{"schema":"ipb-thermal-comparison-v1","provenance":{"layout":a,"cooling":b},"layout":tri,"cooling":cool})
    gs.dump(out/"index.json",{"schema":"ipb-thermal-comparison-index-v1","path":"comparison.json"})
    shutil.copy2(source/"triangle-thermal-summary"/"REPORT.md",out/"triangle.md")
    shutil.copy2(source/"cooling-sensitivity-summary"/"REPORT.md",out/"cooling.md")
    if (source/"exterior-meta.json").exists():
        import exterior_radiation_study as e
        meta=check_run(gs.read(source/"exterior-meta.json"),47359931082,"722a4fa18ad02fe8b1dfd45a3ec1d966180588be","IPB exterior mutual radiation study",repo)
        d=gs.read(source/"exterior-radiation-summary"/"study.json")
        assert d["schema"]=="ipb-exterior-radiation-study-v1" and [r["case"] for r in d["cases"]]==[e.key(*k) for k in e.CASES]
        for r in d["cases"]:
            folder=source/("exterior-radiation-"+r["case"])
            assert r==gs.read(folder/"result.json")
            with np.load(folder/"comparison.npz",allow_pickle=False) as f:
                xy,tri,grp,q,Ta,Tb=[f[k] for k in ("xy_m","triangles","groups","q_W_m3","T_independent_C","T_mutual_C")]
            area,*_=tf.mesh_geometry(xy,tri)
            for name,T in (("independent",Ta),("mutual",Tb)):
                v=r[name];assert len(v["regions"])==6
                assert np.all(np.isfinite(T)) and np.min(T)>=25-1e-6
                for p in v["regions"]:
                    mask=grp==p["group"];stats=tf.group_stats(T,tri,area,mask)
                    assert all(abs(stats[k]-p[k])<1e-7*max(1,abs(p[k])) for k in stats)
                    loss=float((area[mask]*q[mask].mean(axis=1)).sum())
                    assert abs(loss-p["loss_W_per_m"])<1e-7*max(1,loss)
                assert all(x["relative_residual"]<1e-6 for x in v["balances"])
                assert abs(sum(x["mutual_radiation_W_per_m"] for x in v["balances"]))<1e-6
            for k in ("main","shell"):assert abs(r["delta_max_K"][k]-(e.maxes(r["mutual"])[k]-e.maxes(r["independent"])[k]))<1e-8
        d["provenance"]=meta;gs.dump(out/"exterior.json",d)
        shutil.copy2(source/"exterior-radiation-summary"/"REPORT.md",out/"exterior.md")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args();publish(a.source,a.out,a.repo)
