#!/usr/bin/env python3
"""Immutable input transfer for the bounded fine-grid time-step experiment.

The scientific source is deliberately pinned to the accepted fine180 field;
selecting a newer calculation would change the experiment. In-flight transfers
use upload-artifact IDs and digests from job outputs, with the current run and
attempt checked explicitly. They do not treat a running workflow as a successful
publication source.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import workflow_artifacts as artifacts
from source_provenance import source_url


REPOSITORY = "trashchenkov/ipb-studio"
SOURCE_RUN = 48167647936
SOURCE_ATTEMPT = 1
SOURCE_SHA = "719b950519d249666c1b2236625a4d3b55531ecb"
SOURCE_WORKFLOW = "IPB KG dimensional three-grid convergence"
SOURCE_PATH = ".github/workflows/openfoam-kg-dimensional-grid.yml"
SOURCE_ARTIFACT = 16261551171
SOURCE_NAME = "kg-dimensional-checkpoint-fine-180-a1"
SOURCE_BASE_NAME = "kg-dimensional-checkpoint-fine-180"
SOURCE_DIGEST = "sha256:ef679856638321e786cdc8c76e4c2ed40c0b6b9a27a88e927009d48c9d4f6684"
WORKFLOW = "IPB KG fine-grid time-step control"
WORKFLOW_PATH = ".github/workflows/openfoam-kg-fine-time.yml"


def digest(value):
    assert isinstance(value, str), "Missing artifact digest"
    value = value if value.startswith("sha256:") else "sha256:" + value
    assert re.fullmatch(r"sha256:[a-f0-9]{64}", value), "Invalid artifact digest"
    return value


def source_identity(run, artifact):
    artifacts.check_run(run, REPOSITORY, workflow=SOURCE_WORKFLOW)
    assert (run["id"], run["run_attempt"], run["head_sha"], run["path"]) == (
        SOURCE_RUN, SOURCE_ATTEMPT, SOURCE_SHA, SOURCE_PATH), "Scientific source changed"
    assert run["event"] in ("push", "workflow_dispatch")
    artifacts.timestamp(run["created_at"])
    selected = artifacts.select_attempt_artifact(
        run, REPOSITORY, [artifact], SOURCE_BASE_NAME, legacy_names=(SOURCE_NAME,))
    assert (selected["id"], selected["name"], selected["digest"]) == (
        SOURCE_ARTIFACT, SOURCE_NAME, SOURCE_DIGEST), "Pinned checkpoint changed"
    return selected


def execution_identity(run, environment):
    """Check an executing job's own run without weakening publication guards."""
    assert environment["GITHUB_REPOSITORY"] == REPOSITORY
    run_id = artifacts.positive_integer(int(environment["GITHUB_RUN_ID"]))
    attempt = artifacts.positive_integer(int(environment["GITHUB_RUN_ATTEMPT"]))
    repo_id = artifacts.positive_integer(int(environment["GITHUB_REPOSITORY_ID"]))
    sha = environment["GITHUB_SHA"]
    assert re.fullmatch(r"[a-f0-9]{40}", sha)
    assert (run["id"], run["run_attempt"], run["head_sha"]) == (run_id, attempt, sha), \
        "Checkpoint transfer belongs to a different run, attempt or commit"
    assert run["head_repository"]["full_name"] == REPOSITORY
    assert run["head_repository"]["id"] == repo_id
    assert run["head_branch"] == "main" and environment["GITHUB_REF"] == "refs/heads/main"
    assert run["name"] == WORKFLOW and run["path"] == WORKFLOW_PATH
    assert run["event"] in ("push", "workflow_dispatch")
    assert run["status"] in ("queued", "in_progress", "completed")
    if run["status"] == "completed":
        assert run["conclusion"] == "success", "Failed execution cannot supply a checkpoint"
    artifacts.timestamp(run["created_at"])
    return run


def checkpoint_identity(run, artifact, artifact_id, expected_digest, branch, end):
    assert branch in ("normal", "refined")
    assert type(end) is int and 180 <= end <= 360 and end % 30 == 0
    expected_name = f"kg-fine-time-checkpoint-{branch}-{end}-{run['run_attempt']}"
    assert artifact["id"] == artifacts.positive_integer(artifact_id), "Artifact ID differs"
    assert artifact["name"] == expected_name, "Checkpoint branch, endpoint or attempt differs"
    assert artifact["digest"] == digest(expected_digest), "Artifact metadata digest differs"
    assert artifact["expired"] is False, "Checkpoint artifact expired"
    producing = artifact["workflow_run"]
    assert (producing["id"], producing["head_sha"], producing["head_branch"],
            producing["head_repository_id"]) == (
        run["id"], run["head_sha"], "main", run["head_repository"]["id"]), \
        "Artifact belongs to a different source"
    start = artifacts.timestamp(run["run_started_at"])
    created = artifacts.timestamp(artifact["created_at"])
    assert start <= created, "Checkpoint predates the current attempt"
    return artifact


def write_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def download_zip(artifact, root):
    with tempfile.TemporaryDirectory(prefix="ipb-fine-time-") as temporary:
        archive = Path(temporary) / "artifact.zip"
        with archive.open("wb") as stream:
            subprocess.run(["gh", "api", f"repos/{REPOSITORY}/actions/artifacts/{artifact['id']}/zip"],
                           stdout=stream, check=True)
        artifacts.extract_checked(archive, root, artifact["digest"])


def receipt(run, artifact, purpose):
    return dict(schema="ipb-kg-fine-time-artifact-transfer-v1", purpose=purpose,
                repository=REPOSITORY, producing_run_id=run["id"],
                producing_run_attempt=run["run_attempt"], producing_commit_sha=run["head_sha"],
                source_url=source_url(run),
                created_at=run["created_at"], zip_sha256_verified=True,
                artifact={key: artifact[key] for key in (
                    "id", "name", "digest", "created_at", "size_in_bytes")})


def fetch_source(root, metadata, proof):
    assert len({root.resolve(), metadata.resolve(), proof.resolve()}) == 3
    assert not any(path.exists() for path in (root, metadata, proof)), "Refusing to replace existing evidence"
    run = artifacts.fetch_run(REPOSITORY, SOURCE_RUN, SOURCE_ATTEMPT)
    artifact = artifacts.api_json(REPOSITORY, f"actions/artifacts/{SOURCE_ARTIFACT}")
    source_identity(run, artifact)
    download_zip(artifact, root)
    write_new(metadata, run)
    write_new(proof, receipt(run, artifact, "fixed scientific fine180 source"))


def fetch_checkpoint(artifact_id, expected_digest, branch, end, root, proof, environment=None):
    assert root.resolve() != proof.resolve()
    assert not root.exists() and not proof.exists(), "Refusing to replace existing evidence"
    environment = os.environ if environment is None else environment
    run_id = artifacts.positive_integer(int(environment["GITHUB_RUN_ID"]))
    attempt = artifacts.positive_integer(int(environment["GITHUB_RUN_ATTEMPT"]))
    run = execution_identity(artifacts.fetch_run(REPOSITORY, run_id, attempt), environment)
    # A failed-job-only rerun must not reuse outputs from the preceding attempt.
    execution_identity(artifacts.fetch_run(REPOSITORY, run_id), environment)
    artifact = artifacts.api_json(REPOSITORY, f"actions/artifacts/{artifacts.positive_integer(artifact_id)}")
    checkpoint_identity(run, artifact, artifact_id, expected_digest, branch, end)
    download_zip(artifact, root)
    execution_identity(artifacts.fetch_run(REPOSITORY, run_id), environment)
    write_new(proof, receipt(run, artifact, "same-attempt checkpoint transfer"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    source = sub.add_parser("source")
    source.add_argument("--root", type=Path, required=True)
    source.add_argument("--metadata", type=Path, required=True)
    source.add_argument("--receipt", type=Path, required=True)
    checkpoint = sub.add_parser("checkpoint")
    checkpoint.add_argument("--artifact-id", type=int, required=True)
    checkpoint.add_argument("--digest", required=True)
    checkpoint.add_argument("--branch", choices=("normal", "refined"), required=True)
    checkpoint.add_argument("--end", type=int, required=True)
    checkpoint.add_argument("--root", type=Path, required=True)
    checkpoint.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "source":
        fetch_source(args.root, args.metadata, args.receipt)
    else:
        fetch_checkpoint(args.artifact_id, args.digest, args.branch, args.end, args.root, args.receipt)


if __name__ == "__main__":
    main()
