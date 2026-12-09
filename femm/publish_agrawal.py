#!/usr/bin/env python3
"""Verify and publish a completed Agrawal study without touching ordinary results.

The upstream study is immutable, including reports and case JSON. Publication
adds a separate provenance file and stable entry points. A failed numerical
convergence criterion is reported honestly; incomplete evidence is rejected.
"""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from archive_attempts import source_attempt
from source_provenance import source_url, source_created_at, SOURCE_PROVENANCE_VERSION

REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_ROOT_FILES = ("manifest.json", "study.json", "reference.json", "report.md", "report.html")
MESHES = (4, 2, 1)
EXCLUDED_SUFFIXES = {".ans", ".node", ".ele", ".edge", ".pbc", ".poly"}
EVIDENCE_SUFFIXES = {".json", ".csv", ".lua", ".fem", ".md", ".html", ".log", ".txt"}


def fail_unless(condition, message):
    if not condition:
        raise ValueError(message)


def decimal_id(value, label):
    text = str(value)
    fail_unless(bool(re.fullmatch(r"[1-9][0-9]*", text)), f"Invalid {label}")
    return text


def commit_sha(value):
    fail_unless(isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}", value)), "Expected a lowercase 40-character source SHA")
    return value


def read_json(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def encoded_json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def safe_inventory(directory):
    """Reject symlinks and unexpected paths before the verifier reads artifacts."""
    fail_unless(directory.is_dir() and not directory.is_symlink(), "Study source must be a real directory")
    inventory = {}
    for path in sorted(directory.rglob("*")):
        fail_unless(not path.is_symlink(), f"Symlink in study evidence: {path.name}")
        relative = path.relative_to(directory)
        fail_unless(all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", part) for part in relative.parts), f"Unsafe evidence path: {relative}")
        if path.is_dir():
            fail_unless(relative.as_posix() == "cases" or (len(relative.parts) == 2 and relative.parts[0] == "cases" and relative.parts[1] in {f"mesh-{m}" for m in MESHES}), f"Unexpected evidence directory: {relative}")
            continue
        fail_unless(path.is_file(), f"Non-file study evidence: {relative}")
        name = relative.as_posix()
        if len(relative.parts) == 1:
            fail_unless(name in REQUIRED_ROOT_FILES, f"Unexpected study root file: {name}")
        else:
            fail_unless(len(relative.parts) == 3 and relative.parts[0] == "cases" and relative.parts[1] in {f"mesh-{m}" for m in MESHES}, f"Unexpected case evidence path: {name}")
            if path.suffix.lower() in EXCLUDED_SUFFIXES:
                continue
            fail_unless(path.suffix.lower() in EVIDENCE_SUFFIXES, f"Unexpected evidence file type: {name}")
        inventory[name] = path
    for name in REQUIRED_ROOT_FILES:
        fail_unless(name in inventory, f"Incomplete study: missing {name}")
    return inventory


def validate_identity(source, source_sha, run_id):
    manifest, study = read_json(source / "manifest.json"), read_json(source / "study.json")
    for name, document, schema in (
        ("manifest", manifest, "ipb-agrawal-study-manifest-v1"),
        ("study", study, "ipb-agrawal-study-v1"),
    ):
        fail_unless(isinstance(document, dict) and document.get("schema") == schema, f"Unsupported {name} schema")
        fail_unless(document.get("status") == "completed", f"Incomplete {name}: status must be completed")
        fail_unless(document.get("source_sha") == source_sha, f"Source SHA mismatch in {name}")
        fail_unless(decimal_id(document.get("run_id"), "study run_id") == run_id, f"Workflow run ID mismatch in {name}")
    fail_unless(manifest.get("planned_meshes_mm") == list(MESHES), "Expected the fixed 4, 2 and 1 mm study")
    expected = [{"mesh_mm": m, "path": f"cases/mesh-{m}", "result_path": f"cases/mesh-{m}/ipb_result.json"} for m in MESHES]
    completed = manifest.get("completed_cases")
    fail_unless(isinstance(completed, list) and len(completed) == len(expected), "Incomplete case list")
    headers = [{key: case.get(key) for key in ("mesh_mm", "path", "result_path")} if isinstance(case, dict) else None for case in completed]
    fail_unless(headers == expected, "Incomplete or unsafe completed case paths")
    # The study verifier checks each manifest.sha256 entry against its raw file.
    for case in expected:
        folder = source / case["path"]
        fail_unless((folder / "job.json").is_file() and (folder / "ipb_result.json").is_file(), f"Incomplete case: {case['path']}")
    fail_unless(isinstance(study.get("convergence"), dict) and type(study["convergence"].get("passed")) is bool, "Study must state the numerical convergence outcome")
    return study


def pointer(run_id, source_sha, convergence_passed, run_attempt=None, created_at=None):
    prefix = f"run-{run_id}"
    if run_attempt is not None:
        run_attempt = int(decimal_id(run_attempt, "workflow run attempt"))
        prefix += f"/attempt-{run_attempt}"
    result = {
        "run_id": run_id,
        "source_sha": source_sha,
        "status": "completed",
        "convergence_passed": convergence_passed,
        "report_path": f"{prefix}/report.html",
        "study_path": f"{prefix}/study.json",
        "reference_path": f"{prefix}/reference.json",
        "provenance_path": f"{prefix}/provenance.json",
        "workflow_url": source_url(int(run_id), run_attempt, repo="trashchenkov/ipb-studio"),
    }
    if run_attempt is not None:
        result.update(run_attempt=run_attempt, workflow_run_attempt=run_attempt,
                      created_at=source_created_at({"created_at": created_at}),
                      source_provenance_version=SOURCE_PROVENANCE_VERSION)
    return result


def read_index(destination):
    path = destination / "index.json"
    if not path.exists():
        return {"schema": "ipb-agrawal-index-v1", "runs": []}
    index = read_json(path)
    fail_unless(isinstance(index, dict) and index.get("schema") == "ipb-agrawal-index-v1" and isinstance(index.get("runs"), list), "Invalid existing study index")
    found = set()
    for entry in index["runs"]:
        fail_unless(isinstance(entry, dict), "Invalid existing index entry")
        run_id = decimal_id(entry.get("run_id"), "indexed run ID")
        source_sha = commit_sha(entry.get("source_sha"))
        fail_unless(type(entry.get("convergence_passed")) is bool, "Invalid indexed convergence outcome")
        attempt = source_attempt(entry)
        fail_unless(entry == pointer(run_id, source_sha, entry["convergence_passed"], attempt, entry.get("created_at")), "Invalid paths or provenance in existing study index")
        key = (run_id, attempt)
        fail_unless(key not in found, "Duplicate study in index")
        found.add(key)
    return index


def atomic_write(path, payload):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".publish-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def existing_payload(directory):
    fail_unless(directory.is_dir() and not directory.is_symlink(), "Existing study must be an immutable real directory")
    output = {}
    for path in directory.rglob("*"):
        fail_unless(not path.is_symlink(), "Symlink in existing published study")
        if path.is_file():
            output[path.relative_to(directory).as_posix()] = path.read_bytes()
    return output


def latest_html(entry):
    target = html.escape(entry["report_path"], quote=True)
    gate = "Критерий сходимости сетки выполнен." if entry["convergence_passed"] else "Критерий сходимости сетки не выполнен; подробности приведены в отчёте."
    return ("<!doctype html><html lang=\"ru\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<meta http-equiv=\"refresh\" content=\"0;url={target}\">"
            "<title>Агравал 31.1 — последний расчёт</title></head><body>"
            "<h1>Сопоставление с примером 31.1 Агравала</h1>"
            f"<p>Серия {entry['run_id']} полностью рассчитана. {gate}</p>"
            f"<p><a href=\"{target}\">Открыть полный отчёт</a></p></body></html>\n").encode("utf-8")


def publish(source, destination, source_sha=None, run_id=None, run_attempt=None, *, created_at=None, run=None):
    source, destination = Path(source), Path(destination)
    if run is not None:
        fail_unless(run["name"] == "Validate Agrawal example 31.1 (FEMM)" and
                    run["status"] == "completed" and run["conclusion"] == "success" and
                    run["head_branch"] == "main" and run["head_repository"]["full_name"] == "trashchenkov/ipb-studio", "Unexpected source workflow")
        for supplied, actual in ((source_sha, run["head_sha"]), (run_id, run["id"]), (run_attempt, run["run_attempt"])):
            fail_unless(supplied is None or str(supplied) == str(actual), "Conflicting source identity")
        source_sha, run_id, run_attempt = run["head_sha"], run["id"], source_attempt(run, required=True)
        created_at = source_created_at(run)
    source_sha, run_id = commit_sha(source_sha), decimal_id(run_id, "workflow run ID")
    run_attempt = decimal_id(run_attempt, "workflow run attempt")
    created_at = source_created_at({"created_at": created_at})
    inventory = safe_inventory(source)
    study = validate_identity(source, source_sha, run_id)
    subprocess.run([
        sys.executable, str(REPO_ROOT / "femm/agrawal_study.py"), "verify",
        "--dir", str(source.resolve()), "--source-sha", source_sha, "--run-id", run_id,
    ], cwd=REPO_ROOT, check=True)
    # Read verified bytes before touching publication paths. Root reports and
    # case JSON remain byte-for-byte unchanged; provenance is a separate file.
    payload = {name: path.read_bytes() for name, path in inventory.items()}
    provenance = {
        "schema": "ipb-agrawal-publication-v1",
        "workflow_run_id": int(run_id),
        "workflow_run_attempt": int(run_attempt),
        "run_attempt": int(run_attempt),
        "created_at": created_at,
        "source_provenance_version": SOURCE_PROVENANCE_VERSION,
        "run_url": source_url(int(run_id), int(run_attempt), repo="trashchenkov/ipb-studio"),
        "source_commit_sha": source_sha,
        "source": "GitHub Actions Windows FEMM 4.2",
        "status": "validated",
        "study_status": "completed",
        "convergence_passed": study["convergence"]["passed"],
        "files_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()},
    }
    payload["provenance.json"] = encoded_json(provenance)
    fail_unless(not destination.is_symlink(), "Publication root must not be a symlink")
    index = read_index(destination)
    entry = pointer(run_id, source_sha, study["convergence"]["passed"], int(run_attempt), created_at)
    same_attempt = lambda x: x["run_id"] == run_id and source_attempt(x) == int(run_attempt)
    previous = next((x for x in index["runs"] if same_attempt(x)), None)
    fail_unless(previous is None or previous == entry, "Published run identity or convergence outcome cannot change")
    target = destination / f"run-{run_id}/attempt-{run_attempt}"
    if target.exists() or target.is_symlink():
        fail_unless(existing_payload(target) == payload, "This run attempt already has different published evidence; preserve it and start a new workflow attempt")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        fail_unless(not target.parent.is_symlink(), "Publication run must not be a symlink")
        with tempfile.TemporaryDirectory(dir=destination, prefix=".publish-agrawal-") as temporary:
            staging = Path(temporary) / "study"
            staging.mkdir()
            for name, data in payload.items():
                path = staging / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            staging.rename(target)
    index["runs"] = [x for x in index["runs"] if not same_attempt(x)] + [entry]
    index["runs"].sort(key=lambda x: (int(x["run_id"]), source_attempt(x) or 0), reverse=True)
    latest = index["runs"][0]
    # All files enter one git commit; each local replacement is also atomic.
    atomic_write(destination / "index.json", encoded_json(index))
    atomic_write(destination / "latest.json", encoded_json({"schema": "ipb-agrawal-latest-v1", **latest}))
    atomic_write(destination / "latest.html", latest_html(latest))
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, default=Path("studies/agrawal"))
    parser.add_argument("--source-sha")
    parser.add_argument("--run-id")
    parser.add_argument("--run-attempt")
    parser.add_argument("--created-at")
    parser.add_argument("--run", type=Path, help="Exact-attempt GitHub API metadata including created_at")
    arguments = parser.parse_args()
    entry = publish(arguments.source, arguments.destination, arguments.source_sha, arguments.run_id, arguments.run_attempt,
                    created_at=arguments.created_at, run=read_json(arguments.run) if arguments.run else None)
    print(f"Published completed Agrawal study {entry['run_id']}; numerical convergence passed: {entry['convergence_passed']}")


if __name__ == "__main__":
    main()
