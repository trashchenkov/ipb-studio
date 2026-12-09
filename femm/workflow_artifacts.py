#!/usr/bin/env python3
"""Read successful main-branch workflow evidence by immutable artifact IDs.

Artifact names select records; downloads use the selected IDs and SHA256.
Publishers accept only the latest successful attempt. Older, unsuffixed names
are supported only when their creation time proves the selected attempt.
"""
import argparse
from datetime import datetime, timezone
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
CHAINED_STUDIES = frozenset({"IPB cooling sensitivity at converged losses"})


class SupersededAttempt(RuntimeError):
    pass


class ArtifactUnavailable(AssertionError):
    """A complete, non-expired artifact from this attempt is unavailable."""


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


def exact_attempt(candidate, repo):
    """Use the attempt endpoint, never listing/base timestamps, as its window."""
    selected = fetch_run(repo, positive_integer(candidate["id"]), positive_integer(candidate["run_attempt"]))
    for key in ("id", "run_attempt", "head_sha", "name", "event", "head_branch"):
        assert selected[key] == candidate[key], f"Attempt metadata disagrees with candidate {key}"
    assert selected["head_repository"]["id"] == candidate["head_repository"]["id"]
    assert selected["head_repository"]["full_name"] == candidate["head_repository"]["full_name"]
    return selected


def allowed_events(workflow):
    if workflow == UNIFIED:
        return ("workflow_dispatch",)
    return ("push", "workflow_dispatch", "workflow_run") if workflow in CHAINED_STUDIES else ("push", "workflow_dispatch")


def latest_attempt(selected, current, repo, *, workflow=None):
    """A new attempt supersedes delayed publication, even while it is running."""
    workflow = workflow or selected["name"]
    check_run(selected, repo, workflow=workflow)
    assert selected["event"] in allowed_events(workflow)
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


def still_current(selected, current, repo, *, workflow=None):
    return latest_attempt(selected, current, repo, workflow=workflow)


def require_current(selected, repo, *, workflow=None):
    if not still_current(selected, fetch_run(repo, selected["id"]), repo, workflow=workflow):
        raise SupersededAttempt(f"Skipped superseded run {selected['id']} attempt {selected['run_attempt']}")


def require_current_smoke(selected, repo):
    require_current(selected, repo, workflow=SMOKE)


def source_candidates(repo, workflows, *, event=None, run_id=None, attempt=None):
    """Return event-pinned, manually selected, or newest successful sources.

    ``workflows`` maps trusted workflow filenames to their display names.
    API listings are only candidates: callers must check their current attempt
    before downloading anything, since a rerun can start after the listing.
    """
    assert workflows and all(re.fullmatch(r"[A-Za-z0-9_.-]+\.ya?ml", name) for name in workflows)
    if event is not None:
        source = event["workflow_run"]
        if run_id is not None:
            assert run_id == source["id"]
        if attempt is not None:
            assert attempt == source["run_attempt"]
        run = fetch_run(repo, source["id"], source["run_attempt"])
        assert run["head_sha"] == source["head_sha"] and run["id"] == source["id"]
        assert run["run_attempt"] == source["run_attempt"]
        return [run]
    if run_id is not None:
        run = fetch_run(repo, run_id, attempt)
        assert run["id"] == run_id
        if attempt is not None:
            assert run["run_attempt"] == attempt
        return [run]
    assert attempt is None, "An attempt needs an explicit run"
    candidates = []
    for filename in workflows:
        candidates.extend(api_json(repo, f"actions/workflows/{filename}/runs?branch=main&status=success&per_page=30")["workflow_runs"])
    return sorted(candidates, key=lambda run: (run.get("created_at", ""), run["id"]), reverse=True)


def check_source(run, repo, workflows):
    check_run(run, repo)
    assert run["name"] in workflows.values(), "Unexpected source workflow"
    if "path" in run:
        assert workflows.get(run["path"].removeprefix(".github/workflows/").split("@", 1)[0]) == run["name"], "Unexpected source workflow file"
    assert run["event"] in allowed_events(run["name"]), "Unexpected source event"
    return run


def select_source(repo, workflows, *, event=None, run_id=None, attempt=None, required_artifacts=()):
    """Select a current, complete source before any publication is built.

    Matrix producers may supply a callable ``required_artifacts(run, available)``
    which reads their digest-checked input artifact and returns the complete
    expected set. This keeps variable user cases under the same attempt policy.
    """
    explicit = event is not None or run_id is not None
    for run in source_candidates(repo, workflows, event=event, run_id=run_id, attempt=attempt):
        if event is None and attempt is None:
            run = exact_attempt(run, repo)
        check_source(run, repo, workflows)
        try:
            require_current(run, repo)
            if required_artifacts:
                available = list_artifacts(repo, run["id"])
                names = required_artifacts(run, available) if callable(required_artifacts) else required_artifacts
                for name in names:
                    select_attempt_artifact(run, repo, available, name)
        except (SupersededAttempt, ArtifactUnavailable):
            if explicit:
                raise
            continue
        return run
    raise ArtifactUnavailable("No current successful main-branch run with the required artifacts; run all jobs first")


def list_artifacts(repo, run_id):
    pages = api_json(repo, f"actions/runs/{positive_integer(run_id)}/artifacts?per_page=100", paginate=True)
    assert isinstance(pages, list)
    return [artifact for page in pages for artifact in page["artifacts"]]


def select_artifact(run, repo, artifacts, name):
    check_run(run, repo)
    found = [a for a in artifacts if a["name"] == name]
    if not found:
        raise ArtifactUnavailable(f"Missing artifact {name}; a partial rerun can omit required inputs/results. Re-run all jobs")
    assert len(found) == 1, f"Expected one exact artifact {name}; found {len(found)}"
    artifact = found[0]
    positive_integer(artifact["id"])
    if artifact["expired"] is not False:
        raise ArtifactUnavailable(f"Artifact expired: {name}; re-run all jobs")
    source = artifact["workflow_run"]
    assert source["id"] == run["id"] and source["head_sha"] == run["head_sha"]
    assert source["head_branch"] == "main" and source["head_repository_id"] == run["head_repository"]["id"]
    assert re.fullmatch(r"sha256:[a-f0-9]{64}", artifact["digest"]), "Missing immutable artifact digest"
    return artifact


def timestamp(value):
    assert isinstance(value, str), "Missing attempt/artifact timestamp"
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert instant.tzinfo is not None and instant.utcoffset() == timezone.utc.utcoffset(instant), "Expected UTC timestamp"
    return instant


def select_attempt_artifact(run, repo, artifacts, base_name, *, legacy_names=None):
    """Select one immutable record, never mixing partial rerun generations.

    New producers include the attempt in the name. Old names have no attempt
    field in GitHub's artifact API; restrict them to the exact attempt's time
    interval instead. A strict lower bound rejects ambiguous same-second
    boundaries with the preceding attempt. Do not use job.run_attempt: GitHub
    also labels reused jobs with the latest attempt number.
    """
    check_run(run, repo)
    name = f"{base_name}-{run['run_attempt']}"
    if any(artifact["name"] == name for artifact in artifacts):
        return select_artifact(run, repo, artifacts, name)
    legacy_names = (base_name,) if legacy_names is None else tuple(legacy_names)
    legacy = [artifact for artifact in artifacts if artifact["name"] in legacy_names]
    if not legacy:
        raise ArtifactUnavailable(f"Missing artifact {name}; a partial rerun can omit required inputs/results. Re-run all jobs")
    start, end = timestamp(run.get("run_started_at")), timestamp(run.get("updated_at"))
    assert start <= end, "Invalid source attempt interval"
    matching = [artifact for artifact in legacy if start < timestamp(artifact.get("created_at")) <= end]
    if not matching:
        raise ArtifactUnavailable(f"No legacy artifact {base_name} belongs to attempt {run['run_attempt']}; re-run all jobs")
    assert len(matching) == 1, f"Ambiguous legacy artifact {base_name} in attempt {run['run_attempt']}"
    return select_artifact(run, repo, matching, matching[0]["name"])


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


def download_attempt_artifact(run, repo, artifacts, base_name, destination, *, legacy_names=None):
    selected = select_attempt_artifact(run, repo, artifacts, base_name, legacy_names=legacy_names)
    record = download_artifact(run, repo, [selected], selected["name"], destination)
    record["run_attempt"] = run["run_attempt"]
    return record


def write_selection(metadata, run, selection):
    metadata.with_name("artifact-selection.json").write_text(json.dumps(dict(
        schema="ipb-workflow-artifact-selection-v1", run_id=run["id"], run_attempt=run["run_attempt"],
        source_commit_sha=run["head_sha"], artifacts=selection), indent=2) + "\n", encoding="utf-8")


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
    selection = [download_attempt_artifact(run, repo, artifacts, f"ipb-{kind}", destination)
                 for kind, destination in (("raw", bundle), ("verified", proof))]
    write_selection(metadata, run, selection)
    try:
        require_current(run, repo, workflow=UNIFIED)
    except SupersededAttempt as exc:
        output("ready", "false")
        print(str(exc), flush=True)
        return False
    output("ready", "true")
    return True


def smoke_source(repo, modes, *, event=None, run_id=None):
    """Pin the triggering smoke, an explicit run, or the latest complete fixture."""
    workflows = {SMOKE_WORKFLOW: SMOKE}
    candidates = source_candidates(repo, workflows, event=event, run_id=run_id)
    for run in candidates:
        if event is None:
            run = exact_attempt(run, repo)
        check_run(run, repo, workflow=SMOKE)
        assert run["event"] in ("push", "workflow_dispatch")
        try:
            require_current_smoke(run, repo)
        except SupersededAttempt:
            if event is not None or run_id is not None:
                raise
            continue
        artifacts = list_artifacts(repo, run["id"])
        try:
            for mode in modes:
                select_attempt_artifact(run, repo, artifacts, "cli-" + mode)
            return run, artifacts
        except ArtifactUnavailable as exc:
            if event is not None or run_id is not None:
                raise ArtifactUnavailable("Selected smoke lacks required real calculation artifacts; re-run all jobs") from exc
    raise AssertionError("No successful smoke with all required calculation artifacts; run the eight-mode smoke first")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fetch-unified", "select-run", "download", "check-current"))
    parser.add_argument("--repo", required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--run-id", type=int)
    parser.add_argument("--attempt", type=int)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--proof", type=Path)
    parser.add_argument("--workflow")
    parser.add_argument("--workflow-file", action="append", default=[], metavar="FILE=DISPLAY_NAME")
    parser.add_argument("--event", type=Path)
    parser.add_argument("--artifact", action="append", default=[], metavar="BASE_NAME=DESTINATION")
    parser.add_argument("--require-artifact", action="append", default=[], metavar="BASE_NAME")
    args = parser.parse_args()
    if args.command == "fetch-unified":
        assert None not in (args.run_id, args.attempt, args.bundle, args.proof)
        fetch_unified(args.repo, args.run_id, args.attempt, args.metadata, args.bundle, args.proof)
    elif args.command == "select-run":
        workflows = dict(item.split("=", 1) for item in args.workflow_file)
        event = json.loads(args.event.read_text(encoding="utf-8")) if args.event else None
        try:
            selected = select_source(args.repo, workflows, event=event, run_id=args.run_id, attempt=args.attempt,
                                     required_artifacts=args.require_artifact)
        except SupersededAttempt as exc:
            print(str(exc), flush=True)
            output("ready", "false")
            return
        args.metadata.write_text(json.dumps(selected, indent=2) + "\n", encoding="utf-8")
        output("run_id", selected["id"])
        output("run_attempt", selected["run_attempt"])
        output("ready", "true")
    elif args.command == "download":
        selected = json.loads(args.metadata.read_text(encoding="utf-8"))
        try:
            require_current(selected, args.repo, workflow=args.workflow)
            available = list_artifacts(args.repo, selected["id"])
            selection = [download_attempt_artifact(selected, args.repo, available, name, Path(dest))
                         for name, dest in (item.split("=", 1) for item in args.artifact)]
            require_current(selected, args.repo, workflow=args.workflow)
        except SupersededAttempt as exc:
            print(str(exc), flush=True)
            output("ready", "false")
            raise SystemExit(3)
        write_selection(args.metadata, selected, selection)
        output("ready", "true")
    else:
        selected = json.loads(args.metadata.read_text(encoding="utf-8"))
        if not still_current(selected, fetch_run(args.repo, selected["id"]), args.repo, workflow=args.workflow):
            print(f"Skipped superseded run {selected['id']} attempt {selected['run_attempt']}", flush=True)
            raise SystemExit(3)


if __name__ == "__main__":
    main()
