#!/usr/bin/env python3
"""Plan or fetch both directional chains without inferring a source from a partial rerun."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

import openfoam_kg_directional_source as source
import workflow_artifacts as artifacts


LEVELS = ("radial", "angular")
ENDPOINTS = range(30, 511, 30)


def number(text):
    assert re.fullmatch("[1-9][0-9]*", text), "Expected a positive decimal integer"
    return int(text)


def latest(run, inventory, level, limit):
    prefix = f"kg-directional-checkpoint-{level}-"
    suffix = f"-a{run['run_attempt']}"
    checkpoints = {}
    for item in inventory:
        name = item["name"]
        if name.startswith(prefix) and name.endswith(suffix):
            end = number(name[len(prefix):-len(suffix)])
            assert end in ENDPOINTS, "Invalid checkpoint endpoint"
            assert end not in checkpoints, f"Ambiguous checkpoint {name}"
            checkpoints[end] = item
    assert checkpoints, f"Missing {level} checkpoint for the selected attempt"
    # Select first, then check availability. An expired final checkpoint
    # must not cause an implicit restart from an earlier physical time.
    end = max(checkpoints)
    assert end <= limit, f"Limit precedes {level} checkpoint at {end}"
    item = checkpoints[end]
    source.verify_artifact(run, item, item["id"], item["digest"], level, end)
    return dict(level=level, end=end, id=item["id"], digest=item["digest"],
                run=run["id"], attempt=run["run_attempt"], sha=run["head_sha"])


def verify_endpoints(run, inventory, selected):
    """A deleted final checkpoint must not silently turn an earlier one into the endpoint."""
    final = artifacts.select_attempt_artifact(
        run, source.REPOSITORY, inventory, "kg-directional-comparison", legacy_names=())
    assert final["workflow_run"]["repository_id"] == run["head_repository"]["id"]
    created = artifacts.timestamp(final["created_at"])
    assert artifacts.timestamp(run["run_started_at"]) <= created <= artifacts.timestamp(run["updated_at"])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "comparison"
        source.download_zip(final, root)
        result = json.loads((root / "result.json").read_bytes())
        assert result["schema"] == "ipb-kg-directional-comparison-v1"
        for level, record in selected.items():
            end = record["end"]
            assert result["rows"][level]["end_freefall"] == end, f"Missing final {level} checkpoint"
            matches = [a for a in inventory if a.get("id") == record["id"]]
            assert len(matches) == 1, "Ambiguous checkpoint ID"
            item = matches[0]
            assert artifacts.timestamp(item["created_at"]) <= created, "Checkpoint postdates comparison"
            receipt = json.loads((root / f"{level}.json").read_bytes())
            # The producing workflow compares two artifacts of its own attempt.
            expected = source.transfer_receipt(run, run, item, level, end)
            assert json.dumps(receipt, sort_keys=True) == json.dumps(expected, sort_keys=True), (
                f"Different final {level} checkpoint receipt")
        return final, result


def plan(env):
    limit = number(env["LIMIT"])
    assert limit in ENDPOINTS, "Limit must be a multiple of 30 in 30..510"
    request, attempt = env.get("SOURCE_RUN", ""), env.get("SOURCE_ATTEMPT", "")
    assert bool(request) == bool(attempt), "Supply both source run and attempt"
    run_id, attempt = (number(request), number(attempt)) if request else (None, None)
    assert env["GITHUB_REPOSITORY"] == source.REPOSITORY and env["GITHUB_REF"] == "refs/heads/main"
    repo_id = number(env["GITHUB_REPOSITORY_ID"])
    own_id, own_attempt = number(env["GITHUB_RUN_ID"]), number(env["GITHUB_RUN_ATTEMPT"])
    assert run_id != own_id, "Cannot use another attempt of this run"
    own = source.verify_run(artifacts.fetch_run(source.REPOSITORY, own_id, own_attempt),
                            own_id, own_attempt, repo_id, env["GITHUB_SHA"], completed=False)
    if not request:
        # Detect an incompatible run title or attempt before spending time on the first solve.
        source.check_current(own, completed=False)
        return {level: dict(level=level, end=0, id=None, digest=None, run=None, attempt=None, sha=None)
                for level in LEVELS}
    run = source.verify_run(artifacts.fetch_run(source.REPOSITORY, run_id, attempt),
                            run_id, attempt, repo_id, None, completed=True)
    assert run["workflow_id"] == own["workflow_id"], "Different workflow"
    source.check_current(run, completed=True)
    inventory = artifacts.list_artifacts(source.REPOSITORY, run_id)
    selected = {level: latest(run, inventory, level, limit) for level in LEVELS}
    assert selected["radial"]["id"] != selected["angular"]["id"], "Reused checkpoint ID"
    verify_endpoints(run, inventory, selected)
    source.check_current(own, completed=False)
    source.check_current(run, completed=True)
    return selected


def fetch(record, level, root, proof, env):
    assert level in LEVELS and record["level"] == level, "Wrong directional grid"
    end = record["end"]
    assert type(end) is int
    if end == 0:
        assert all(record[k] is None for k in ("id", "digest", "run", "attempt", "sha"))
        assert not root.exists() and not root.is_symlink(), "Cold start requires an empty destination"
        assert not proof.exists() and not proof.is_symlink()
        print(f"Cold start for {level}")
        return
    assert end in ENDPOINTS
    artifact_id = artifacts.positive_integer(record["id"])
    run_id = artifacts.positive_integer(record["run"])
    attempt = artifacts.positive_integer(record["attempt"])
    sha = record["sha"]
    assert isinstance(sha, str) and re.fullmatch("[a-f0-9]{40}", sha)
    checksum = source.digest(record["digest"])
    external = {}
    if run_id == number(env["GITHUB_RUN_ID"]):
        assert attempt == number(env["GITHUB_RUN_ATTEMPT"]), "Wrong attempt of the executing run"
        assert sha == env["GITHUB_SHA"], "Wrong commit of the executing run"
    else:
        external = dict(source_run=run_id, source_attempt=attempt, source_sha=sha)
    source.fetch_checkpoint(artifact_id, checksum, level, end, root, proof, environment=env, **external)


def main():
    if not __debug__:
        raise RuntimeError("Checkpoint transfer requires Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    download = sub.add_parser("fetch")
    download.add_argument("--level", choices=LEVELS, required=True)
    download.add_argument("--root", required=True, type=Path)
    download.add_argument("--proof", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "plan":
        records = plan(os.environ)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            for level, record in records.items():
                stream.write(level + "=" + json.dumps(record, separators=(",", ":")) + "\n")
    else:
        fetch(json.loads(os.environ["RECORD"]), args.level, args.root, args.proof, os.environ)


if __name__ == "__main__":
    main()
