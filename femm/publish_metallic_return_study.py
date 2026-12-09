"""Publish a complete, validated metallic-return FEMM study."""
import argparse
from study_archive import publish_summary
from pathlib import Path
import re
import geometry_study as gs
import shell_connection_study as sc
import metallic_return_study as m
from numeric_validation import same_numeric

def publish(run,source,out,repo):
    assert run["name"]=="IPB explicit metallic return study" and run["status"]=="completed" and run["conclusion"]=="success"
    assert run["head_branch"]=="main" and run["head_repository"]["full_name"]==repo
    assert re.fullmatch(r"[0-9a-f]{40}",run["head_sha"])
    s=verify_study(gs.read(source/"study.json"))
    return publish_summary(run,s,(source/"REPORT.md").read_text(encoding="utf-8"),out,repo,
                           "ipb-metallic-return-index-v1","direct FEMM return closure checks passed")

def verify_study(s):
    model=s["model"]
    assert s["schema"]=="ipb-metallic-return-study-v1" and s["length_m"]==m.LENGTH_M and s["return_path"]==m.RETURN
    assert list(model["basis_records"])==list(m.BASIS)
    for name in m.BASIS:assert same_numeric(model["basis_records"][name]["job"],m.basis_job(name))
    recovered=m.identify(model["basis_records"])
    for k in ("source_loop_voltage_V_per_m","loop_impedance_ohm_per_m","reciprocity_residual"):
        assert same_numeric(recovered[k],model[k]), f"Reidentified {k} differs beyond rounding tolerance"
    for n in ("ideal","floating"):assert 0<=model[n+"_current_relative_error"]<.005
    assert [a["case"] for a in s["cases"]]==list(m.CASES)
    for a in s["cases"]:
        name=a["case"];c=m.CASES[name]
        assert all(a[k]==c[k] for k in c)
        assert same_numeric(a["actual"]["job"],m.direct_job(model,name)), "Unexpected direct FEMM job"
        I=m.solve(model,m.LENGTH_M,c["shell_links_microohm"],c["return_links_microohm"])
        B,P=m.prediction(model,I);r=a["actual"];target=r["external_samples_mT"]
        assert len(target)==72 and max(abs(x-y) for x,y in zip(B,target))/max(target)<.005
        assert abs(P/r["losses_W_per_m"]["total"]-1)<.005
        assert sc.vnorm(sc.subtract(I,sc.uv(r["currents_rms_A"])))/max(1,sc.vnorm(I))<.005
        assert 0<=a["loop_residual_relative"]<.001
    return s

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--run",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repo",required=True)
    a=p.parse_args();publish(gs.read(a.run),a.source,a.out,a.repo)
