"""Publish verified thermal comparison data from exact successful runs."""
import argparse
from pathlib import Path
import shutil
import re
import geometry_study as gs
import thermal_layout_study as tl
import cooling_sensitivity_study as cs
import thermal_field_study as tf
import gap_radiation as rad
from publish_thermal_field_study import verify_case
from study_archive import provenance, encoded_json, write_immutable, atomic_json

def check_run(meta,name,repo):
    assert meta["name"]==name and re.fullmatch(r"[0-9a-f]{40}",meta["head_sha"])
    assert meta["status"]=="completed" and meta["conclusion"]=="success"
    assert meta["head_branch"]=="main" and meta["head_repository"]["full_name"]==repo
    return {"run_id":meta["id"],**provenance(meta,repo)}

def publish(source,out,repo):
    a=check_run(gs.read(source/"triangle-meta.json"),"IPB triangular coupled temperature field",repo)
    b=check_run(gs.read(source/"cooling-meta.json"),"IPB cooling sensitivity at converged losses",repo)
    tri=gs.read(source/"triangle-thermal-summary"/"study.json");cool=gs.read(source/"cooling-sensitivity-summary"/"study.json")
    assert tri["schema"]=="ipb-thermal-layout-study-v1" and [v["case"] for v in tri["cases"]]==[tl.key(*k) for k in tl.CASES]
    assert cool["schema"]=="ipb-cooling-sensitivity-study-v1" and [v["base_case"] for v in cool["cases"]]==list(cs.BASES)
    payload={}
    sources={"layout":a,"cooling":b}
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
        for name in ("temperature.png","metal-detail.png","REPORT.md"):
            p=folder/name;assert p.is_file() and p.stat().st_size>0
            if p.suffix==".png":assert p.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
            payload["triangle/"+r["case"]+"/"+name]=p.read_bytes()
    modern_cooling=any("source_provenance" in r for r in cool["cases"])
    if modern_cooling:
        assert all("source_provenance" in r for r in cool["cases"]),"Mixed known and unknown cooling sources"
        upstream=cool["cases"][0]["source_provenance"]
        assert upstream["repository"]==repo
        assert all(r["source_provenance"]==upstream for r in cool["cases"]),"Cooling cases must use one source attempt"
        row={"schema":"ipb-coupled-thermal-field-study-v1","provenance":upstream,
             "cases":[r["source_result"] for r in cool["cases"]]}
    else:
        row=gs.read(Path(__file__).resolve().parents[1]/"studies/coupled-thermal-field/run-47354845145.json")
        assert row["provenance"]["workflow_run_id"]==47354845145 and row["provenance"]["source_commit_sha"]==cs.SOURCE_SHA
    for r in cool["cases"]:
        cs.verify(r);assert r==gs.read(source/("cooling-sensitivity-"+r["base_case"])/"result.json")
        ref=next(v for v in row["cases"] if v["case"]==r["base_case"])
        assert r["source_job"]==ref["final_job"] and r["source_temperatures_C"]==ref["history"][-1]["computed_temperatures_C"]
        for q in r["cases"]:
            for a0,b0 in zip(q["regions"],ref["history"][-1]["regions"]):
                assert abs(a0["loss_W_per_m"]-b0["mapped_loss_W_per_m"])<1e-7*max(1,b0["mapped_loss_W_per_m"])
    payload["comparison.json"]=encoded_json({"schema":"ipb-thermal-comparison-v1","provenance":sources.copy(),"layout":tri,"cooling":cool,
                                             **({"row_source":row} if modern_cooling else {})})
    for name,folder,meta in (("triangle","triangle-thermal-summary",a),("cooling","cooling-sensitivity-summary",b)):
        report=(source/folder/"REPORT.md").read_text(encoding="utf-8")
        payload[name+".md"]=(report+f"\nSource: {meta['run_url']}, commit {meta['source_commit_sha']}.\nSource run created at: {meta['created_at']}.\n").encode("utf-8")
    if (source/"exterior-meta.json").exists():
        import exterior_radiation_study as e
        meta=check_run(gs.read(source/"exterior-meta.json"),"IPB exterior mutual radiation study",repo)
        d=gs.read(source/"exterior-radiation-summary"/"study.json")
        assert d["schema"]=="ipb-exterior-radiation-study-v1" and [r["case"] for r in d["cases"]]==[e.key(*k) for k in e.CASES]
        for r in d["cases"]:
            if "source_provenance" in r:
                from study_publication import check_upstream
                import coupled_thermal_field_study as ct
                p=check_upstream(r,"coupled-thermal-field" if r["layout"]=="row" else "triangle")
                assert p["repository"]==repo
                original=r["source_result"]
                (ct.verify_result if r["layout"]=="row" else tl.verify)(original)
                assert original["final_job"]==r["source_job"]
                expected_case=ct.key(r["shape"],r["mode"],"surface") if r["layout"]=="row" else tl.key(r["shape"],r["mode"])
                assert original["case"]==expected_case
                for variant in ("independent","mutual"):
                    for left,right in zip(r[variant]["regions"],original["history"][-1]["regions"]):
                        assert left["group"]==right["group"] and abs(left["loss_W_per_m"]-right["mapped_loss_W_per_m"])<1e-7*max(1,right["mapped_loss_W_per_m"])
            else:
                assert r["source_run_id"]==(e.ROW_RUN if r["layout"]=="row" else e.TRI_RUN)
                assert r["source_commit_sha"]==(e.ROW_SHA if r["layout"]=="row" else e.TRI_SHA)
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
        sources["exterior"]=meta
        d["provenance"]=meta;payload["exterior.json"]=encoded_json(d)
        report=(source/"exterior-radiation-summary"/"REPORT.md").read_text(encoding="utf-8")
        payload["exterior.md"]=(report+f"\nSource: {meta['run_url']}, commit {meta['source_commit_sha']}.\nSource run created at: {meta['created_at']}.\n").encode("utf-8")
    ident=f"run-{a['run_id']}/attempt-{a['run_attempt']}/cooling-{b['run_id']}-attempt-{b['run_attempt']}"
    if "exterior" in sources:
        meta=sources["exterior"]
        ident+=f"/exterior-{meta['run_id']}-attempt-{meta['run_attempt']}"
    record={"id":ident,"path":ident+"/comparison.json","assets_path":ident+"/","sources":sources,
            **({"exterior_path":ident+"/exterior.json"} if "exterior" in sources else {})}
    schema="ipb-thermal-comparison-index-v1"
    old=gs.read(out/"index.json") if (out/"index.json").exists() else {"schema":schema,"runs":[]}
    assert old["schema"]==schema
    runs=old.get("runs",[{k:v for k,v in old.items() if k!="schema"}])
    previous=[r for r in runs if r.get("id")==ident]
    assert len(previous)<=1 and (not previous or previous[0]==record),"Published comparison identity cannot change"
    runs=[r for r in runs if r.get("id")!=ident]+[record]
    def order(r):
        return tuple((r.get("sources",{}).get(k,{}).get("run_id",0),r.get("sources",{}).get(k,{}).get("run_attempt",0)) for k in ("layout","cooling","exterior"))
    runs.sort(key=order,reverse=True)
    write_immutable(out/ident,payload,archive_root=out)
    atomic_json(out/"index.json",{"schema":schema,**runs[0],"runs":runs})
    return record

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True);a=p.parse_args();publish(a.source,a.out,a.repo)
