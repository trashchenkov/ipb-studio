#!/usr/bin/env python3
"""Read successful main-branch workflow evidence by immutable artifact IDs.

Artifact names select records; downloads use the selected IDs and SHA256.
The unified publisher additionally accepts only the latest successful attempt.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

UNIFIED = "IPB unified user calculation"
SMOKE = "IPB unified calculation interface — real solver smoke"
SMOKE_WORKFLOW = "ipb-cli-smoke.yml"
MODES = ("harmonic", "fault", "coupled", "distributed", "network", "return-network",
         "network-thermal", "return-network-thermal")


class SupersededAttempt(RuntimeError):
    pass


def positive_integer(value):
    assert type(value) is int and value > 0, "Expected a positive integer"
    return value


def repository(value):
    assert re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value), "Invalid repository"
    return value


def api_json(repo, path, *, paginate=False):
    args = ["gh", "api", f"repos/{repository(repo)}/{path}"]
    if paginate:
        args += ["--paginate", "--slurp"]
    return json.loads(subprocess.run(args, check=True, capture_output=True).stdout)


def check_run(run, repo, *, workflow=None):
    positive_integer(run["id"])
    positive_integer(run["run_attempt"])
    assert re.fullmatch(r"[a-f0-9]{40}", run["head_sha"]), "Invalid source commit"
    assert run["status"] == "completed" and run["conclusion"] == "success", "Unsuccessful source run"
    assert run["head_branch"] == "main" and run["head_repository"]["full_name"] == repository(repo)
    positive_integer(run["head_repository"]["id"])
    if workflow is not None:
        assert run["name"] == workflow, "Unexpected source workflow"
    return run


def fetch_run(repo, run_id, attempt=None):
    path = f"actions/runs/{positive_integer(run_id)}"
    if attempt is not None:
        path += f"/attempts/{positive_integer(attempt)}"
    return api_json(repo, path)


def latest_attempt(selected, current, repo, *, workflow):
    """A new attempt supersedes delayed publication, even while it is running."""
    check_run(selected, repo, workflow=workflow)
    allowed = ("workflow_dispatch",) if workflow == UNIFIED else ("push", "workflow_dispatch")
    assert selected["event"] in allowed
    assert current["id"] == selected["id"] and current["head_sha"] == selected["head_sha"]
    assert current["head_repository"]["id"] == selected["head_repository"]["id"]
    assert current["head_repository"]["full_name"] == selected["head_repository"]["full_name"]
    assert current["head_branch"] == "main" and current["name"] == workflow
    assert current["event"] == selected["event"]
    attempt = positive_integer(current["run_attempt"])
    assert attempt >= selected["run_attempt"], "Attempt number moved backwards"
    if attempt > selected["run_attempt"]:
        return False
    check_run(current, repo, workflow=workflow)
    return True


def still_current(selected, current, repo):
    return latest_attempt(selected, current, repo, workflow=UNIFIED)


def require_current_smoke(selected, repo):
    if not latest_attempt(selected, fetch_run(repo, selected["id"]), repo, workflow=SMOKE):
        raise SupersededAttempt(f"Skipped superseded smoke {selected['id']} attempt {selected['run_attempt']}")


def list_artifacts(repo, run_id):
    pages = api_json(repo, f"actions/runs/{positive_integer(run_id)}/artifacts?per_page=100", paginate=True)
    assert isinstance(pages, list)
    return [artifact for page in pages for artifact in page["artifacts"]]


def select_artifact(run, repo, artifacts, name):
    check_run(run, repo)
    found = [a for a in artifacts if a["name"] == name]
    assert len(found) == 1, f"Expected one exact artifact {name}; found {len(found)}"
    artifact = found[0]
    positive_integer(artifact["id"])
    assert artifact["expired"] is False, f"Artifact expired: {name}"
    source = artifact["workflow_run"]
    assert source["id"] == run["id"] and source["head_sha"] == run["head_sha"]
    assert source["head_branch"] == "main" and source["head_repository_id"] == run["head_repository"]["id"]
    assert re.fullmatch(r"sha256:[a-f0-9]{64}", artifact["digest"]), "Missing immutable artifact digest"
    return artifact


def extract_checked(archive, destination, digest):
    assert re.fullmatch(r"sha256:[a-f0-9]{64}", digest), "Invalid artifact digest"
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest.removeprefix("sha256:"), "Artifact ZIP digest mismatch"
    assert not destination.exists(), f"Refusing to overwrite artifact destination: {destination}"
    with zipfile.ZipFile(archive) as zipped:
        names = set()
        for entry in zipped.infolist():
            path = PurePosixPath(entry.filename)
            assert entry.filename and "\\" not in entry.filename and not path.is_absolute()
            assert not any(part in (".", "..") for part in entry.filename.rstrip("/").split("/")), "Unsafe artifact path"
            assert not stat.S_ISLNK(entry.external_attr >> 16), "Artifact symlink is not allowed"
            assert path.as_posix() not in names, "Duplicate artifact path"
            names.add(path.as_posix())
        destination.mkdir(parents=True, exist_ok=False)
        try:
            zipped.extractall(destination)
        except Exception:
            shutil.rmtree(destination)
            raise


def download_artifact(run, repo, artifacts, name, destination):
    artifact = select_artifact(run, repo, artifacts, name)
    with tempfile.TemporaryDirectory(prefix="ipb-artifact-") as directory:
        archive = Path(directory) / "artifact.zip"
        with archive.open("wb") as stream:
            subprocess.run(["gh", "api", f"repos/{repository(repo)}/actions/artifacts/{artifact['id']}/zip"],
                           check=True, stdout=stream)
        extract_checked(archive, destination, artifact["digest"])
    return {key: artifact[key] for key in ("id", "name", "digest", "created_at")}


def output(name, value):
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write(f"{name}={value}\n")


def fetch_unified(repo, run_id, attempt, metadata, bundle, proof):
    run = check_run(fetch_run(repo, run_id, attempt), repo, workflow=UNIFIED)
    assert run["id"] == run_id and run["run_attempt"] == attempt and run["event"] == "workflow_dispatch"
    metadata.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    if not still_current(run, fetch_run(repo, run_id), repo):
        output("ready", "false")
        print(f"Skipped superseded run {run_id} attempt {attempt}", flush=True)
        return False
    artifacts = list_artifacts(repo, run_id)
    selection = [download_artifact(run, repo, artifacts, f"ipb-{kind}-{attempt}", destination)
                 for kind, destination in (("raw", bundle), ("verified", proof))]
    metadata.with_name("artifact-selection.json").write_text(json.dumps(dict(
        schema="ipb-workflow-artifact-selection-v1", run_id=run_id, run_attempt=attempt,
        source_commit_sha=run["head_sha"], artifacts=selection), indent=2) + "\n", encoding="utf-8")
    output("ready", "true")
    return True


def smoke_source(repo, modes, *, event=None, run_id=None):
    """Pin the triggering smoke, an explicit run, or the latest complete fixture."""
    wanted = {"cli-" + name for name in modes}
    if event is not None:
        source = event["workflow_run"]
        run = fetch_run(repo, source["id"], source["run_attempt"])
        assert run["head_sha"] == source["head_sha"] and run["id"] == source["id"]
        assert run["run_attempt"] == source["run_attempt"]
        candidates = [run]
    elif run_id is not None:
        candidates = [fetch_run(repo, run_id)]
    else:
        candidates = api_json(repo, f"actions/workflows/{SMOKE_WORKFLOW}/runs?branch=main&status=success&per_page=30")["workflow_runs"]
    for run in candidates:
        check_run(run, repo, workflow=SMOKE)
        assert run["event"] in ("push", "workflow_dispatch")
        try:
            require_current_smoke(run, repo)
        except SupersededAttempt:
            if event is not None or run_id is not None:
                raise
            continue
        artifacts = list_artifacts(repo, run["id"])
        available = {a["name"] for a in artifacts if not a["expired"]}
        if wanted <= available:
            for name in wanted:
                select_artifact(run, repo, artifacts, name)
            return run, artifacts
        if event is not None or run_id is not None:
            raise AssertionError("Selected smoke lacks required real calculation artifacts")
    raise AssertionError("No successful smoke with all required calculation artifacts; run the eight-mode smoke first")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fetch-unified", "check-current"))
    parser.add_argument("--repo", required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--run-id", type=int)
    parser.add_argument("--attempt", type=int)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--proof", type=Path)
    args = parser.parse_args()
    if args.command == "fetch-unified":
        assert None not in (args.run_id, args.attempt, args.bundle, args.proof)
        fetch_unified(args.repo, args.run_id, args.attempt, args.metadata, args.bundle, args.proof)
    else:
        selected = json.loads(args.metadata.read_text(encoding="utf-8"))
        if not still_current(selected, fetch_run(args.repo, selected["id"]), args.repo):
            print(f"Skipped superseded run {selected['id']} attempt {selected['run_attempt']}", flush=True)
            raise SystemExit(3)


if __name__ == "__main__":
    main()
