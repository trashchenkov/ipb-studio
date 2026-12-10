"""Independently replay a completed KG comparison from three verified GitHub archives."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

import kg_courant_fields as fields
import kg_courant_log as logs
import kg_restart_fields as restart
import openfoam_kg_directional_compare as comparison
import openfoam_kg_directional_source as source
import openfoam_kg_directional_transfer as transfer
import workflow_artifacts as artifacts

if not __debug__:
    raise RuntimeError("Replay requires Python assertions")


def current(run):
    """Ignore only a demonstrably newer attempt. Fail on a malformed or failed source."""
    latest = artifacts.fetch_run(source.REPOSITORY, run["id"])
    assert latest["id"] == run["id"] and latest["head_sha"] == run["head_sha"]
    if artifacts.positive_integer(latest["run_attempt"]) > run["run_attempt"]:
        return False
    source.verify_run(latest, run["id"], run["run_attempt"], run["head_repository"]["id"],
                      run["head_sha"], completed=True)
    assert latest["event"] == run["event"] and latest["workflow_id"] == run["workflow_id"]
    return True


def replay(out, env):
    assert env["GITHUB_REPOSITORY"] == source.REPOSITORY and env["GITHUB_REF"] == "refs/heads/main"
    assert not out.exists() and not out.is_symlink(), "Refusing to overwrite a replay"
    repo_id = transfer.number(env["GITHUB_REPOSITORY_ID"])
    run_id, attempt = transfer.number(env["SOURCE_RUN"]), transfer.number(env["SOURCE_ATTEMPT"])
    own_id = transfer.number(env["GITHUB_RUN_ID"])
    own_attempt = transfer.number(env["GITHUB_RUN_ATTEMPT"])
    assert own_id != run_id and re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"])
    run = source.verify_run(artifacts.fetch_run(source.REPOSITORY, run_id, attempt),
                            run_id, attempt, repo_id, env.get("SOURCE_SHA") or None, completed=True)
    assert run["event"] == "workflow_dispatch"
    if not current(run):
        return False
    inventory = artifacts.list_artifacts(source.REPOSITORY, run_id)
    selected = {key: transfer.latest(run, inventory, key, max(transfer.ENDPOINTS))
                for key in transfer.LEVELS}
    final, saved = transfer.verify_endpoints(run, inventory, selected)
    assert len({final["id"], *(item["id"] for item in selected.values())}) == 3
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        result = work / "replay"
        diagnostics = {}
        for name, item in selected.items():
            case = work / name
            if not current(run):
                return False
            source.download_zip(item, case)
            diagnostics[name] = dict(restart=restart.verify(case), logs=logs.summarize(case),
                                     fields=fields.summarize(case))
        # compare() replays every numerical stage, including the 14 implementation hashes.
        computed = comparison.compare(work / "radial", work / "angular", result)
        comparison.verify_arithmetic(saved, computed)
        comparison.verify_summary(result / "result.json")
        proof = dict(schema="ipb-kg-completed-replay-v1", repository=source.REPOSITORY,
                     source_url=source.source_url(run), source_commit=run["head_sha"],
                     created_at=run["created_at"], run_started_at=run["run_started_at"],
                     replay_url=source.source_url(own_id, own_attempt, repo=source.REPOSITORY),
                     replay_commit=env["GITHUB_SHA"], checkpoints=selected,
                     comparison={k: final[k] for k in ("id", "name", "digest", "created_at", "size_in_bytes")},
                     zip_digests_verified=True, solver_executed=False)
        source.write_new(result / "provenance.json", proof)
        source.write_new(result / "diagnostics.json", diagnostics)
        if not current(run):
            return False
        result.rename(out)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if replay(args.out, os.environ):
        info = json.loads((args.out / "provenance.json").read_bytes())
        data = json.loads((args.out / "diagnostics.json").read_bytes())
        print("\n[Verified source attempt](" + info["source_url"] + "). All three ZIP digests verified.")
        print("\n| Grid | Steps | Saved times | Max logged Co | Final field Co | Cells above 0.25 |")
        print("|---|---:|---:|---:|---:|---:|")
        for level, check in data.items():
            last = check["fields"]["snapshots"][-1]
            print(f"| {level} | {check['restart']['steps']} | {check['restart']['saved_times']} "
                  f"| {check['logs']['full_history']['max_logged_Courant']:.8g} "
                  f"| {last['max_Courant']:.8g} | {last['cells_above_reference']} |")
    else:
        print("Skipped a superseded KG source attempt. No results retained.")
