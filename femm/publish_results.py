#!/usr/bin/env python3
"""Replay a trusted FEMM result and advance the legacy index monotonically."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import geometry_study as gs
import prepare_publication as source
from source_provenance import SOURCE_PROVENANCE_VERSION, check_femm_index_commit, exact_provenance, parse_source_url, source_created_at, source_url


def store_result(run, record, out, *, source_name="GitHub Actions Windows FEMM 4.2"):
    """Write a validated record without rolling back a newer run or attempt."""
    rid = source.wa.positive_integer(run["id"])
    attempt = source.wa.positive_integer(run["run_attempt"])
    index = out / "index.json"
    manifest = gs.read(index) if index.exists() else {"schema": "ipb-results-index-v1", "runs": []}
    assert manifest["schema"] == "ipb-results-index-v1"
    entries = manifest["runs"]
    assert len({entry["run_id"] for entry in entries}) == len(entries), "Duplicate result run ID"
    previous = next((entry for entry in entries if entry["run_id"] == rid), None)
    target = out / f"run-{rid}.json"
    if previous:
        assert previous["path"] == f"results/run-{rid}.json", "Unexpected legacy result path"
        archived = gs.read(target)
        check_femm_index_commit(previous, archived.get("provenance", {}))
        old_attempt = previous.get("run_attempt", archived.get("provenance", {}).get("workflow_run_attempt"))
        if old_attempt is not None:
            source.wa.positive_integer(old_attempt)
            if old_attempt > attempt:
                print(f"Skipped archived newer attempt {rid}/{old_attempt}; selected {attempt}", flush=True)
                return False
    record = dict(record)
    record["provenance"] = dict(workflow_run_id=rid, workflow_run_attempt=attempt,
                                source_commit_sha=run["head_sha"],
                                source=source_name, status="validated",
                                repository=run["head_repository"]["full_name"],
                                source_run_url=source_url(run), created_at=source_created_at(run),
                                source_provenance_version=SOURCE_PROVENANCE_VERSION)
    entry = dict(run_id=rid, run_attempt=attempt, path=f"results/run-{rid}.json",
                 mode=record["job"]["electrical"]["mode"], mesh_mm=record["job"]["solver"]["mesh_mm"],
                 source_commit_sha=run["head_sha"], source_provenance_version=SOURCE_PROVENANCE_VERSION)
    check_femm_index_commit(entry, record["provenance"])
    text = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    if previous and old_attempt == attempt:
        expected=dict(record)
        old_provenance=archived.get("provenance",{})
        if not exact_provenance(old_provenance):
            # An exact repeat may validate an old result, but must not change
            # its bytes/hashes solely to add fields introduced by this release.
            expected["provenance"]=dict(record["provenance"])
            for key in ("repository","source_run_url","created_at","source_provenance_version"):
                if key not in old_provenance:expected["provenance"].pop(key,None)
            if "source_run_url" in old_provenance:
                repo,url_run,url_attempt=parse_source_url(old_provenance["source_run_url"])
                assert repo==run["head_repository"]["full_name"] and url_run==rid and url_attempt in (None,attempt)
                expected["provenance"]["source_run_url"]=old_provenance["source_run_url"]
        assert archived == expected, "Existing source attempt has different result evidence"
        return False
    out.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    manifest["runs"] = sorted([item for item in entries if item["run_id"] != rid] + [entry], key=lambda item: -item["run_id"])
    if manifest["runs"][0]["run_id"] == rid:
        (out / "latest.json").write_text(text, encoding="utf-8")
    gs.dump(index, manifest)
    return True


def publish(run, incoming, out, repo):
    source.check_result_run(run, repo)
    # Never recursively select an intermediate electrothermal iteration.
    raw = incoming / "result"
    assert (raw / "job.json").is_file() and (raw / "ipb_result.json").is_file(), "Missing complete FEMM artifact root"
    femm = Path(__file__).resolve().parent
    subprocess.run([sys.executable, str(femm / "process.py"), "--dir", str(raw), "--check-only"], check=True)
    subprocess.run(["node", str(femm / "run.js"), "--validate-result", str(raw / "ipb_result.json")], check=True)
    record = gs.read(raw / "ipb_result.json")
    geometry = record["job"]["geometry"]
    if geometry.get("conductor_shape", "circular") != "circular" or "phase_centers_mm" in geometry:
        if run["name"] not in source.PILOTS:
            print("Experimental geometry requires a browser-tested pilot workflow; artifact retained", flush=True)
            return False
    return store_result(run, record, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()
    publish(gs.read(args.run), args.source, args.out, args.repo)
