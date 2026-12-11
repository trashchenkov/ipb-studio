#!/usr/bin/env python3
"""Submit a validated IPB request via the locally authenticated GitHub CLI.

Dry-run by default. No shell, browser credentials, generic workflow dispatch,
automatic retry or inference of the run ID from the latest public run.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import unified_workflow as unified

REPO="trashchenkov/ipb-studio"
WORKFLOW="unified-calculation.yml"
REF="main"
API_VERSION="2026-03-10"
URL="https://github.com/"+REPO+"/actions/runs/"
ENDPOINT=f"repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches"
RECEIPT="ipb-cloud-dispatch-receipt-v1"


def prepare(raw,publish=False):
    if type(publish) is not bool:raise ValueError("Explicit boolean publication choice required")
    request=unified.parse_request(raw)
    kind=unified.cli.dispatch(request)
    if kind in unified.cli.LOCAL_ONLY:raise ValueError("Mode is not available in the cloud")
    pre=unified.cli.preflight(request)
    if pre["kind"]!=kind or pre["status"]!="validated_input":
        raise ValueError("Input preflight did not confirm the requested mode")
    # Preserve the exact UTF-8 input, including whitespace. JSON wrapping is
    # only the REST envelope, not a reserialization of the engineering job.
    payload={"ref":REF,"inputs":{"job_json":raw.decode("utf-8"),"publish_result":publish}}
    summary=dict(schema="ipb-cloud-dispatch-preview-v1",repository=REPO,workflow=WORKFLOW,ref=REF,
                 kind=kind,publish_result=publish,request_sha256=hashlib.sha256(raw).hexdigest(),
                 request_bytes=len(raw),status="validated_input_not_submitted")
    return summary,payload


def receipt_from_response(pre,response):
    """Reject missing or ambiguous identities; never guess the latest run."""
    if not isinstance(response,dict):raise ValueError("Dispatch response is not an object")
    run=response.get("workflow_run_id")
    if type(run) is not int or not 0<run<2**53:raise ValueError("GitHub did not return an exact run ID")
    if response.get("html_url")!=URL+str(run):
        raise ValueError("Dispatch returned an unexpected HTML URL")
    expected_api=f"https://api.github.com/repos/{REPO}/actions/runs/{run}"
    if response.get("run_url")!=expected_api:
        raise ValueError("Dispatch returned an unexpected API URL")
    return dict(schema=RECEIPT,repository=REPO,workflow=WORKFLOW,ref=REF,api_version=API_VERSION,
        run_id=run,run_url=response["html_url"],kind=pre["kind"],publish_result=pre["publish_result"],
        request_sha256=pre["request_sha256"],request_bytes=pre["request_bytes"],
        submitted_at=datetime.now(timezone.utc).isoformat(),status="dispatch_accepted")


def dispatch(pre,payload):
    # No credentials in argv/input. gh uses its already configured local
    # account. Fix hostname, repository, workflow and branch. A timeout,
    # lost response or invalid response is an unknown submission outcome.
    args=["gh","api","--hostname","github.com","--method","POST",
          "-H","Accept: application/vnd.github+json",
          "-H","X-GitHub-Api-Version: "+API_VERSION,"--input","-",ENDPOINT]
    try:
        r=subprocess.run(args,input=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8"),
            capture_output=True,check=False,timeout=90)
    except FileNotFoundError as e:
        raise RuntimeError("GitHub CLI is not installed. Install gh and authenticate locally.") from e
    except (OSError,subprocess.TimeoutExpired) as e:
        raise RuntimeError("Dispatch outcome unknown; check GitHub before manually retrying. No retry was sent.") from e
    if r.returncode!=0:
        # Do not print the payload or raw credentials/error stream. On
        # ambiguous HTTP/transport failures do not retry the POST.
        raise RuntimeError("GitHub CLI did not confirm dispatch. Check local gh auth status, Actions write access and the run list before retrying.")
    try:
        return receipt_from_response(pre,json.loads(r.stdout))
    except (ValueError,TypeError,UnicodeError) as e:
        raise RuntimeError("Dispatch may have been accepted, but exact run identity was not confirmed. Do not retry automatically.") from e


def launch(raw,*,submit=False,public_confirmed=False,publish=False,receipt_path=None):
    if type(submit) is not bool or type(public_confirmed) is not bool:raise ValueError("Explicit flags required")
    if submit and not public_confirmed:
        raise ValueError("The repository and Actions artifacts are public; --public-data-confirmed is required")
    if submit and receipt_path is None:raise ValueError("Use --receipt with a new output filename")
    if not submit and receipt_path is not None:raise ValueError("--receipt is used only with --submit")
    pre,payload=prepare(raw,publish)
    if not submit:return pre
    path=Path(receipt_path)
    if path.exists():raise FileExistsError("Receipt path exists; choose a new name, do not overwrite a prior run")
    if not path.parent.is_dir():raise ValueError("Receipt parent directory does not exist")
    # Reserve the destination BEFORE any network action, so accidental
    # duplicate clicks/processes cannot dispatch twice using this filename.
    with path.open("x",encoding="utf-8") as f:
        f.write(json.dumps(dict(pre,status="dispatch_pending_or_unknown"),ensure_ascii=False,indent=2)+"\n")
        f.flush();os.fsync(f.fileno())
    result=dispatch(pre,payload)
    # The run ID exists even if local storage then fails. Report it explicitly
    # rather than asking the caller to resubmit.
    try:
        tmp=path.with_name(path.name+".tmp")
        with tmp.open("x",encoding="utf-8") as f:
            f.write(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    except OSError as e:
        print(json.dumps(result,ensure_ascii=False),flush=True)
        raise RuntimeError("Dispatch accepted for "+result["run_url"]+" but receipt could not be written. Do not resubmit.") from e
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("job",type=Path)
    p.add_argument("--submit",action="store_true",help="Actually send one workflow_dispatch; otherwise only validate")
    p.add_argument("--public-data-confirmed",action="store_true",help="Confirm that the input and Actions artifacts may be public")
    p.add_argument("--publish",action="store_true",help="Explicitly request publication of the verified result to the site")
    p.add_argument("--receipt",type=Path,help="New output file for the exact GitHub run identity")
    a=p.parse_args()
    try:
        result=launch(a.job.read_bytes(),submit=a.submit,public_confirmed=a.public_data_confirmed,
                      publish=a.publish,receipt_path=a.receipt)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,RuntimeError,AssertionError,subprocess.CalledProcessError) as e:
        print(str(e),file=sys.stderr);return 1
    return 0


if __name__=="__main__":raise SystemExit(main())
