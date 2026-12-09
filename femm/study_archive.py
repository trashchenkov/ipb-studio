"""Immutable attempt archives shared by study publishers.

Legacy index entries are retained verbatim. An absent historical attempt stays
unknown; only new publications use the exact attempt reported by Actions.
"""
import json
import os
from pathlib import Path
import re
import tempfile

from archive_attempts import identity, source_attempt
from source_provenance import source_url, source_created_at, SOURCE_PROVENANCE_VERSION


def encoded_json(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")


def provenance(run, repo, status=None):
    attempt = source_attempt(run, required=True)
    identity(run["id"], attempt)
    assert re.fullmatch(r"[0-9a-f]{40}", run["head_sha"]), "Invalid source commit"
    created_at = source_created_at(run)
    value = {"workflow_run_id": run["id"], "workflow_run_attempt": attempt,
             "run_attempt": attempt, "source_commit_sha": run["head_sha"],
             "created_at": created_at, "source_provenance_version": SOURCE_PROVENANCE_VERSION,
             "run_url": source_url(run, repo=repo)}
    if status is not None:
        value["status"] = status
    if "name" in run:
        value["source_workflow"] = run["name"]
    return value


def entry(run, repo, **extra):
    p = provenance(run, repo)
    ident = identity(run["id"], p["run_attempt"])
    return {"id": ident, "run_id": run["id"], "run_attempt": p["run_attempt"],
            "workflow_run_attempt": p["run_attempt"], "source_commit_sha": p["source_commit_sha"],
            "created_at": p["created_at"], "run_url": p["run_url"],
            "source_provenance_version": SOURCE_PROVENANCE_VERSION, "path": ident + "/result.json",
            "report_path": ident + "/REPORT.md", "assets_path": ident + "/", **extra}


def safe_relative(name):
    parts = Path(name).parts
    assert parts and not Path(name).is_absolute() and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", p) for p in parts), "Unsafe archive path"
    return Path(name)


def existing_payload(directory):
    assert directory.is_dir() and not directory.is_symlink(), "Archive must be a real directory"
    result = {}
    for path in directory.rglob("*"):
        assert not path.is_symlink(), "Symlink in published archive"
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = path.read_bytes()
    return result


def check_immutable(directory, payload, *, archive_root):
    for name, data in payload.items():
        safe_relative(name)
        assert isinstance(data, bytes)
    # Only the archive is under publication control. A trusted parent may be
    # a platform alias, e.g. macOS /var -> /private/var for temporary folders.
    # Still reject links at the archive root and every component below it.
    relative = safe_relative(directory.relative_to(archive_root).as_posix())
    current = archive_root
    assert not current.is_symlink(), "Symlink in publication path"
    for part in relative.parts:
        current = current / part
        assert not current.is_symlink(), "Symlink in publication path"
    if directory.exists():
        assert existing_payload(directory) == payload, "This source attempt already has different published evidence"


def write_immutable(directory, payload, *, archive_root):
    check_immutable(directory, payload, archive_root=archive_root)
    if directory.exists():
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".publish-study-") as temporary:
        stage = Path(temporary) / "record"
        stage.mkdir()
        for name, data in payload.items():
            target = stage / safe_relative(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        stage.rename(directory)


def atomic_json(path, value):
    data = encoded_json(value)
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".publish-index-", delete=False) as f:
        temporary = Path(f.name)
        f.write(data)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def order(record):
    return int(record["run_id"]), source_attempt(record) or 0, record.get("id", record.get("path", ""))


def merged_index(out, schema, new_entry, *, single=True):
    path = out / "index.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema": schema, "runs": []}
    assert old["schema"] == schema, "Unexpected study index"
    runs = old.get("runs")
    if runs is None:
        runs = [{k: v for k, v in old.items() if k != "schema"}] if "run_id" in old else []
    assert isinstance(runs, list)
    key = lambda r: (int(r["run_id"]), source_attempt(r), r.get("kind"))
    previous = [r for r in runs if key(r) == key(new_entry)]
    assert len(previous) <= 1, "Ambiguous source attempt in study index"
    assert not previous or previous[0] == new_entry, "Published study identity cannot change"
    runs = sorted([r for r in runs if key(r) != key(new_entry)] + [new_entry], key=order, reverse=True)
    return {"schema": schema, **(runs[0] if single else {}), "runs": runs}


def publish_record(out, schema, new_entry, payload, *, single=True):
    index = merged_index(out, schema, new_entry, single=single)
    write_immutable(out / safe_relative(new_entry["id"]), payload, archive_root=out)
    atomic_json(out / "index.json", index)
    return new_entry


def publish_summary(run, data, report, out, repo, schema, status, *, assets=None, single=True, extra=None):
    data = {**data, "provenance": provenance(run, repo, status)}
    e = entry(run, repo, **(extra or {}))
    report += f"\nSource: {e['run_url']}, commit {run['head_sha']}.\nSource run created at: {e['created_at']}.\n"
    payload = {"result.json": encoded_json(data), "REPORT.md": report.encode("utf-8"), **(assets or {})}
    return publish_record(out, schema, e, payload, single=single)
