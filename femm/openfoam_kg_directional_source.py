#!/usr/bin/env python3
"""Transfer an exact KG directional checkpoint for restart or comparison.

An in-flight job can consume checkpoints from its own current attempt.
Resuming a different run requires a successful, still current attempt of
this workflow. The solver must replay the checkpoint before advancing it.
"""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

from openfoam_kg_fine_time_source import digest, download_zip, write_new
from source_provenance import source_url
import workflow_artifacts as artifacts


REPOSITORY = "trashchenkov/ipb-studio"
WORKFLOW = "IPB KG directional refinement"
WORKFLOW_PATH = ".github/workflows/kg-directional.yml"


def verify_run(run, run_id, attempt, repo_id, sha, *, completed):
    assert artifacts.positive_integer(run["id"]) == run_id, "Wrong execution"
    assert artifacts.positive_integer(run["run_attempt"]) == attempt, "Wrong or superseded attempt"
    assert run["head_repository"]["full_name"] == REPOSITORY
    assert run["head_repository"]["id"] == repo_id
    assert run["head_branch"] == "main"
    assert run["event"] in ("push", "workflow_dispatch")
    assert run["name"] == WORKFLOW and run["path"] == WORKFLOW_PATH
    assert re.fullmatch("[0-9a-f]{40}", run["head_sha"])
    assert sha is None or run["head_sha"] == sha, "Unexpected commit"
    if completed or run["status"] == "completed":
        artifacts.check_run(run, REPOSITORY, workflow=WORKFLOW)
    else:
        assert run["status"] in ("queued", "in_progress") and run["conclusion"] is None
    artifacts.timestamp(run["created_at"])
    return run


def check_current(run, *, completed):
    current = artifacts.fetch_run(REPOSITORY, run["id"])
    verify_run(current, run["id"], run["run_attempt"], run["head_repository"]["id"],
               run["head_sha"], completed=completed)
    assert current["event"] == run["event"]


def verify_artifact(run, artifact, artifact_id, expected_digest, level, end):
    assert level in ("radial", "angular")
    assert type(end) is int and end in range(30, 511, 30)
    name = f"kg-directional-checkpoint-{level}-{end}-a{run['run_attempt']}"
    assert artifacts.positive_integer(artifact["id"]) == artifact_id, "Wrong checkpoint ID"
    assert artifact["name"] == name, "Wrong grid, endpoint or attempt"
    assert artifact["expired"] is False, "Checkpoint expired"
    assert artifact["digest"] == digest(expected_digest), "Wrong checkpoint digest"
    artifacts.positive_integer(artifact["size_in_bytes"])
    owner = artifact["workflow_run"]
    assert owner["id"] == run["id"] and owner["head_sha"] == run["head_sha"]
    assert owner["head_branch"] == "main"
    assert owner["head_repository_id"] == owner["repository_id"] == run["head_repository"]["id"]
    created = artifacts.timestamp(artifact["created_at"])
    assert artifacts.timestamp(run["run_started_at"]) <= created, "Checkpoint predates attempt"
    if run["status"] == "completed":
        assert created <= artifacts.timestamp(run["updated_at"]), "Checkpoint postdates attempt"


def fetch_checkpoint(artifact_id, expected_digest, level, end, root, proof, *,
                     source_run=None, source_attempt=None, source_sha=None, environment=None):
    if not __debug__:
        raise RuntimeError("Checkpoint transfer requires Python assertions")
    assert not root.exists() and not root.is_symlink() and not proof.exists() and not proof.is_symlink()
    assert not proof.resolve().is_relative_to(root.resolve()) and not root.resolve().is_relative_to(proof.resolve())
    assert (source_run is None) == (source_attempt is None), "Supply both source run and attempt"
    assert source_run is not None or source_sha is None, "Source commit requires a source run"
    env = os.environ if environment is None else environment
    assert env["GITHUB_REPOSITORY"] == REPOSITORY and env["GITHUB_REF"] == "refs/heads/main"
    repo_id = artifacts.positive_integer(int(env["GITHUB_REPOSITORY_ID"]))
    run_id = artifacts.positive_integer(int(env["GITHUB_RUN_ID"]))
    attempt = artifacts.positive_integer(int(env["GITHUB_RUN_ATTEMPT"]))
    own = verify_run(artifacts.fetch_run(REPOSITORY, run_id, attempt), run_id, attempt,
                     repo_id, env["GITHUB_SHA"], completed=False)
    producer = own
    if source_run is not None:
        assert source_run != run_id, "Cannot import an earlier attempt of this run"
        producer = verify_run(artifacts.fetch_run(REPOSITORY, source_run, source_attempt),
                              source_run, source_attempt, repo_id, source_sha, completed=True)
        assert producer["workflow_id"] == own["workflow_id"], "Different workflow"

    def guard():
        check_current(own, completed=False)
        if source_run is not None:
            check_current(producer, completed=True)

    guard()
    artifact = artifacts.api_json(REPOSITORY, f"actions/artifacts/{artifacts.positive_integer(artifact_id)}")
    verify_artifact(producer, artifact, artifact_id, expected_digest, level, end)
    root.parent.mkdir(parents=True, exist_ok=True)
    # A superseded transfer must leave neither a usable solver tree nor a receipt.
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        staged = Path(tmp) / "case"
        download_zip(artifact, staged)
        result = json.loads((staged / "checkpoint.json").read_bytes())["result"]
        assert (result["level"], result["end_freefall"]) == (level, end), "Mislabeled checkpoint"
        if producer["head_sha"] != own["head_sha"]:
            from openfoam_kg_directional import implementation_hashes
            assert result["implementation_sha256"] == implementation_hashes(), "Checkpoint code changed"
        guard()
        staged.rename(root)

    write_new(proof, transfer_receipt(producer, own, artifact, level, end))


def transfer_receipt(producer, own, artifact, level, end):
    """The same provenance is checked again when resuming a completed comparison."""
    return dict(
        schema="ipb-kg-directional-transfer-v1", repository=REPOSITORY,
        producing_run_id=producer["id"], producing_run_attempt=producer["run_attempt"],
        producing_commit_sha=producer["head_sha"], source_url=source_url(producer),
        created_at=producer["created_at"], run_started_at=producer["run_started_at"],
        consuming_run_url=source_url(own), consuming_commit_sha=own["head_sha"],
        level=level, end_freefall=end, zip_sha256_verified=True,
        artifact={key: artifact[key] for key in ("id", "name", "digest", "created_at", "size_in_bytes")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-id", type=int, required=True)
    parser.add_argument("--digest", dest="expected_digest", required=True)
    parser.add_argument("--level", choices=("radial", "angular"), required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--proof", type=Path, required=True)
    parser.add_argument("--source-run", type=int)
    parser.add_argument("--source-attempt", type=int)
    parser.add_argument("--source-sha")
    fetch_checkpoint(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
