"""Canonical GitHub source identities, independent of publication time.

``source_url(run, attempt=None, *, repo=None)`` accepts GitHub API metadata,
stored provenance, or a numeric run ID with an explicit repository. Unknown
attempts retain the historical run URL; a known attempt always has its own URL.
Version 2 marks newly published provenance requiring that exact URL and the
source API's creation timestamp. Missing versions describe legacy archives.
"""
from collections.abc import Mapping
from datetime import datetime
import re


SOURCE_PROVENANCE_VERSION = 2
_REPOSITORY = r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*"
_SOURCE_URL = re.compile(r"https://github\.com/(?P<repo>" + _REPOSITORY +
                         r")/actions/runs/(?P<run>[1-9][0-9]*)(?:/attempts/(?P<attempt>[1-9][0-9]*))?")
_SOURCE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                          r"(?:\.[0-9]+)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])")


def _positive(value, label):
    if type(value) is not int or value <= 0:
        raise ValueError(f"Invalid source {label}: expected a positive integer")
    return value


def _consistent(values, label):
    if not values or any(value != values[0] for value in values):
        raise ValueError(f"Missing or conflicting source {label}")
    return values[0]


def source_url(run, attempt=None, *, repo=None):
    """Return the exact attempt URL, or the base URL for an unknown legacy attempt.

    API mappings use ``id``, ``run_attempt`` and ``head_repository.full_name``.
    Stored mappings may use ``run_id``/``workflow_run_id``,
    ``run_attempt``/``workflow_run_attempt`` and ``repository``/``repo``.
    Explicit arguments must agree with fields already present in the mapping.
    """
    repositories = [] if repo is None else [repo]
    attempts = [] if attempt is None else [_positive(attempt, "attempt")]
    if isinstance(run, Mapping):
        ids = [_positive(run[key], "run ID") for key in ("run_id", "workflow_run_id") if key in run]
        # An archive entry's `id` is a relative path, unlike the GitHub API ID.
        if "id" in run and (not ids or not isinstance(run["id"], str)):
            ids.append(_positive(run["id"], "run ID"))
        rid = _consistent(ids, "run ID")
        attempts += [_positive(run[key], "attempt") for key in ("run_attempt", "workflow_run_attempt") if key in run]
        for key in ("repository", "repo", "head_repository"):
            if key in run:
                value = run[key]
                repositories.append(value.get("full_name") if isinstance(value, Mapping) else value)
    else:
        rid = _positive(run, "run ID")
    repository = _consistent(repositories, "repository")
    if not isinstance(repository, str) or re.fullmatch(_REPOSITORY, repository) is None:
        raise ValueError("Invalid source repository")
    selected = _consistent(attempts, "attempt") if attempts else None
    return f"https://github.com/{repository}/actions/runs/{rid}" + (f"/attempts/{selected}" if selected is not None else "")


def parse_source_url(url):
    """Return (repository, run ID, attempt or None); reject noncanonical URLs."""
    match = _SOURCE_URL.fullmatch(url) if isinstance(url, str) else None
    if match is None:
        raise ValueError("Invalid GitHub source URL")
    return match["repo"], int(match["run"]), int(match["attempt"]) if match["attempt"] else None


def source_created_at(run):
    """Validate and preserve the source API timestamp; never use the wall clock."""
    value = run.get("created_at")
    # Match the browser's zoned timestamp grammar before validating the actual
    # calendar date. fromisoformat alone accepts e.g. week dates and +00:60.
    if not isinstance(value, str) or not _SOURCE_TIME.fullmatch(value):
        raise ValueError("Missing or invalid source creation timestamp")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Missing or invalid source creation timestamp") from exc
    return value


def exact_provenance(record):
    """Whether an archive explicitly opts into complete, attempt-specific origin."""
    if "source_provenance_version" not in record:
        return False
    version = record["source_provenance_version"]
    if type(version) is not int or version != SOURCE_PROVENANCE_VERSION:
        raise ValueError("Unsupported source provenance version")
    return True


def check_femm_index_commit(entry, provenance):
    """Bind modern FEMM evidence to an independent, persisted index entry.

    Old records without either v2 marker or index binding keep their original
    meaning. Removing one side of a v2 binding is not a legacy migration.
    """
    indexed = exact_provenance(entry)
    stored = exact_provenance(provenance)
    if indexed or stored or "source_commit_sha" in entry:
        sha = entry.get("source_commit_sha")
        if not (indexed and stored and isinstance(sha, str)
                and re.fullmatch(r"[a-f0-9]{40}", sha)
                and provenance.get("source_commit_sha") == sha
                and type(entry.get("run_attempt")) is int and entry["run_attempt"] > 0
                and type(provenance.get("workflow_run_attempt")) is int
                and provenance["workflow_run_attempt"] == entry["run_attempt"]):
            raise ValueError("FEMM index source commit/attempt mismatch")
    return provenance
