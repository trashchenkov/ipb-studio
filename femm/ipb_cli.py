#!/usr/bin/env python3
"""Public, deterministic calculation entrypoint; dispatch by explicit job schema."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import distributed_thermal as dt
import shell_network as network
import return_network as rn
import shell_network_thermal as nt
import return_network_thermal as rt
import geometry_study as gs

HERE=Path(__file__).resolve().parent
REPO=HERE.parent
ENVELOPE="ipb-calculation-envelope-v1"
SCHEMA_MAP={
    "femm_harmonic":"ipb-femm-job-v1",
    "femm_harmonic_fault":"ipb-femm-job-v1",
    "femm_lumped_thermal":"ipb-femm-job-v1",
    "femm_distributed_thermal":dt.SCHEMA,
    "femm_shell_network":network.SCHEMA,
    "femm_return_network":rn.SCHEMA,
    "femm_shell_network_thermal":nt.SCHEMA,
    "femm_return_network_thermal":rt.SCHEMA,
}
RESULT_PATH={k:"payload/ipb_result.json" for k in SCHEMA_MAP}
RESULT_PATH.update(femm_distributed_thermal="payload/final/result.json",femm_shell_network="payload/result.json",femm_return_network="payload/result.json",femm_shell_network_thermal="payload/final/result.json",femm_return_network_thermal="payload/final/result.json")
LOCAL_ONLY={"femm_return_network_thermal"}
SCRIPTS={"femm_distributed_thermal":"distributed_thermal.py","femm_shell_network":"shell_network.py","femm_return_network":"return_network.py","femm_shell_network_thermal":"shell_network_thermal.py","femm_return_network_thermal":"return_network_thermal.py"}

def now():return datetime.now(timezone.utc).isoformat()
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def write_atomic(path,data):
    temp=path.with_name(path.name+".tmp")
    gs.dump(temp,data);temp.replace(path)

def execute(args,*,cwd=REPO):
    # Reserve stdout for one JSON response. Solver diagnostics use stderr.
    subprocess.run([str(x) for x in args],cwd=str(cwd),stdout=sys.stderr,check=True)

def source_version():
    try:
        sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=REPO,text=True,stderr=subprocess.DEVNULL).strip()
        dirty=bool(subprocess.check_output(["git","status","--porcelain"],cwd=REPO,text=True,stderr=subprocess.DEVNULL).strip())
        if re.fullmatch(r"[a-f0-9]{40}",sha):
            return {"repository_commit_sha":sha,"working_tree_dirty":dirty}
    except (OSError,subprocess.CalledProcessError):pass
    return {"repository_commit_sha":None,"working_tree_dirty":None}

def dispatch(request):
    if not isinstance(request,dict):raise ValueError("Request must be a JSON object")
    schema=request.get("schema")
    if schema==dt.SCHEMA:return "femm_distributed_thermal"
    if schema==network.SCHEMA:return "femm_shell_network"
    if schema==rn.SCHEMA:return "femm_return_network"
    if schema==nt.SCHEMA:return "femm_shell_network_thermal"
    if schema==rt.SCHEMA:return "femm_return_network_thermal"
    if schema!="ipb-femm-job-v1":raise ValueError("Unsupported calculation schema")
    e=request.get("electrical")
    if not isinstance(e,dict):raise ValueError("Missing electrical parameters")
    fault="fault_case" in request or "fault_phasors_rms_A" in e
    thermal="thermal" in request
    if fault and thermal:raise ValueError("Fault is not a nominal steady thermal task")
    return "femm_harmonic_fault" if fault else "femm_lumped_thermal" if thermal else "femm_harmonic"

def validate_femm(request,kind):
    dt.keys(request,("schema","geometry","electrical","materials","solver"),
            ("thermal","fault_case","require_circuit_diagnostics"))
    if "require_circuit_diagnostics" in request and type(request["require_circuit_diagnostics"]) is not bool:
        raise ValueError("require_circuit_diagnostics must be boolean")
    base=copy.deepcopy(request)
    for k in ("thermal","fault_case","require_circuit_diagnostics"):base.pop(k,None)
    phasors=base["electrical"].pop("fault_phasors_rms_A",None)
    dt.validate_nominal_job(base)
    if kind=="femm_harmonic_fault":
        f=request.get("fault_case")
        if not isinstance(f,dict) or f.get("type")!="harmonic_section":
            raise ValueError("Expected harmonic_section fault metadata")
        if base["geometry"].get("conductor_shape","circular")!="circular" or "phase_centers_mm" in base["geometry"]:
            raise ValueError("Public fault interface currently requires the circular row geometry")
        if not isinstance(phasors,list) or len(phasors)!=3:raise ValueError("Three complex RMS fault phasors required")
        cur=[]
        for z in phasors:
            dt.keys(z,("re","im"));cur.append(complex(dt.number(z["re"],"Re I"),dt.number(z["im"],"Im I")))
        peak=max(map(abs,cur))
        if not (peak>0 and abs(sum(cur))<1e-5*peak and math.isclose(peak,base["electrical"]["phase_current_rms_A"],rel_tol=1e-9,abs_tol=1e-6)):
            raise ValueError("Unbalanced fault phasors or scalar current mismatch")
    with tempfile.TemporaryDirectory() as d:
        folder=Path(d);job=folder/"job.json";gs.dump(job,request)
        if kind=="femm_lumped_thermal":
            execute(["node","-e",
              "const fs=require('node:fs');const et=require('./electrothermal.js');et.validateJob(JSON.parse(fs.readFileSync(process.argv[1],'utf8')));",job])
        execute([sys.executable,HERE/"generate.py","--job",job,"--outdir",folder])

def preflight(request):
    kind=dispatch(request)
    if kind in SCRIPTS:
        script=SCRIPTS[kind]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"job.json";gs.dump(p,request)
            execute([sys.executable,HERE/script,"preflight","--job",p])
    else:validate_femm(request,kind)
    return dict(schema="ipb-calculation-preflight-v1",status="validated_input",kind=kind,
                input_schema=request["schema"],result_path=RESULT_PATH[kind],
                scope="Input and generator check, not a completed numerical calculation")

def solve_payload(kind,job,root,femm):
    payload=root/"payload"
    if kind in SCRIPTS:
        script=SCRIPTS[kind]
        execute([sys.executable,HERE/script,"run","--job",job,"--root",payload,"--femm-exe",femm])
    else:execute(["node",HERE/"run.js","--job",job,"--outdir",payload,"--femm-exe",femm,"--python",sys.executable])

def verify_payload(kind,request,root):
    payload=root/"payload";p=root/RESULT_PATH[kind]
    if not p.is_file():raise ValueError("Solver did not produce the requested result")
    value=gs.read(p)
    if kind in ("femm_shell_network","femm_return_network"):
        if value["requested_job"]!=request:raise ValueError("Network result belongs to another request")
        script="return_network.py" if kind=="femm_return_network" else "shell_network.py"
        execute([sys.executable,HERE/script,"verify","--root",payload])
    elif kind in ("femm_shell_network_thermal","femm_return_network_thermal"):
        expected_schema=rt.RESULT if kind=="femm_return_network_thermal" else nt.RESULT
        if value.get("schema")!=expected_schema or value.get("converged") is not True or value.get("requested_job")!=request or gs.read(payload/"requested-job.json")!=request:
            raise ValueError("Coupled network result does not belong to this converged request")
        execute([sys.executable,HERE/SCRIPTS[kind],"verify","--root",payload])
    elif kind=="femm_distributed_thermal":
        if value["requested_job"]!=request:raise ValueError("Thermal result belongs to another request")
        code=("import sys;from pathlib import Path;import geometry_study as gs;"
              "from publish_distributed_thermal import verify_fields;"
              "r=Path(sys.argv[1]);verify_fields(gs.read(Path(sys.argv[2])),r/'final',r)")
        execute([sys.executable,"-c",code,payload,root/"request.json"],cwd=HERE)
    else:
        if value["schema"]!="ipb-femm-result-v2":raise ValueError("Unexpected FEMM result schema")
        expected=value.get("requested_job") if kind=="femm_lumped_thermal" else value.get("job")
        if expected!=request:raise ValueError("FEMM result belongs to another request")
        if kind=="femm_lumped_thermal" and not value["result"]["thermal"]["converged"]:
            raise ValueError("Thermal iterations not converged")
        execute([sys.executable,HERE/"process.py","--dir",payload,"--check-only"])
        execute(["node",HERE/"run.js","--validate-result",p])
    return p

def run(job_file,root,femm):
    job_file=job_file.resolve();root=root.resolve();femm=femm.resolve()
    if root.exists():raise FileExistsError("Use a fresh output directory")
    if not femm.is_file():raise FileNotFoundError("FEMM executable not found")
    original=job_file.read_bytes();request=json.loads(original)
    validated=preflight(request);kind=validated["kind"];version=source_version()
    root.mkdir(parents=True,exist_ok=False)
    request_file=root/"request.json";request_file.write_bytes(original)
    manifest=root/"manifest.json"
    meta=dict(schema=ENVELOPE,kind=kind,input_schema=request["schema"],status="running",
              request_path="request.json",request_sha256=digest(request_file),
              result_path=None,result_sha256=None,started_utc=now(),source_version=version)
    write_atomic(manifest,meta)
    try:
        solve_payload(kind,request_file,root,femm)
        p=verify_payload(kind,request,root)
        if digest(request_file)!=meta["request_sha256"]:raise ValueError("Immutable request was modified")
        meta.update(status="verified",result_path=RESULT_PATH[kind],result_sha256=digest(p),finished_utc=now())
        write_atomic(manifest,meta);return meta
    except Exception as exc:
        meta.update(status="failed",result_path=None,result_sha256=None,error=str(exc),finished_utc=now())
        write_atomic(manifest,meta);raise

def verify(root):
    root=root.resolve();meta=gs.read(root/"manifest.json")
    if meta.get("schema")!=ENVELOPE or meta.get("status")!="verified":raise ValueError("No verified calculation manifest")
    if meta.get("request_path")!="request.json":raise ValueError("Unexpected request path")
    path=root/"request.json"
    if digest(path)!=meta["request_sha256"]:raise ValueError("Request hash mismatch")
    request=gs.read(path);kind=dispatch(request)
    if kind!=meta["kind"] or meta["input_schema"]!=request["schema"] or meta["result_path"]!=RESULT_PATH[kind]:
        raise ValueError("Result/manifest type mismatch")
    result=root/RESULT_PATH[kind]
    if digest(result)!=meta["result_sha256"]:raise ValueError("Result hash mismatch")
    verify_payload(kind,request,root)
    return dict(schema="ipb-calculation-verification-v1",status="verified",kind=kind,
                request_sha256=meta["request_sha256"],result_sha256=meta["result_sha256"],
                result_path=RESULT_PATH[kind],verifier_version=source_version())

def describe():
    return dict(schema="ipb-calculation-capabilities-v1",report_command="report --out CALCULATION_DIRECTORY",modes=[
        dict(kind=k,input_schema=s,result_path=RESULT_PATH[k]) for k,s in SCHEMA_MAP.items()],
        local_only_modes=sorted(LOCAL_ONLY),
        report_unsupported_modes=["femm_return_network_thermal"],
        limits=["2D FEMM 4.2 on Windows; public cross-section input domain",
                "CFD and optimizer are not public unified job modes; metallic return does not model earth conduction",
                "Verified means numerical/output checks, not engineering certification"])

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("describe")
    v=sub.add_parser("validate");v.add_argument("--job",type=Path,required=True)
    r=sub.add_parser("run");r.add_argument("--job",type=Path,required=True);r.add_argument("--out",type=Path,required=True);r.add_argument("--femm-exe",type=Path,required=True)
    v=sub.add_parser("verify");v.add_argument("--out",type=Path,required=True)
    v=sub.add_parser("report");v.add_argument("--out",type=Path,required=True);a=p.parse_args()
    try:
        if a.action=="describe":result=describe()
        elif a.action=="validate":result=preflight(gs.read(a.job))
        elif a.action=="run":result=run(a.job,a.out,a.femm_exe)
        elif a.action=="report":
            from report_local import build
            result=build(a.out)
        else:result=verify(a.out)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    except Exception as exc:
        print(json.dumps({"schema":"ipb-calculation-error-v1","status":"failed","error":str(exc)},ensure_ascii=False))
        return 1
    return 0

if __name__=="__main__":raise SystemExit(main())
