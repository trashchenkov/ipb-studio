"""Attempt-qualified archive identities with read-only legacy compatibility."""
import re

CASE = re.compile(r"[a-z0-9-]{1,80}")
IDENTITY = re.compile(r"run-[1-9][0-9]*/(?:attempt-[1-9][0-9]*/)?[a-z0-9-]{1,80}")


def source_attempt(record, *, required=False):
    values = [record[key] for key in ("run_attempt", "workflow_run_attempt") if key in record]
    assert values or not required, "An exact source run attempt is required"
    assert all(type(value) is int and value > 0 for value in values), "Invalid publication attempt"
    assert not values or all(value == values[0] for value in values), "Conflicting publication attempts"
    return values[0] if values else None


def identity(run_id, attempt, case=None):
    assert type(run_id) is int and run_id > 0
    assert type(attempt) is int and attempt > 0, "An exact source run attempt is required"
    assert case is None or isinstance(case, str) and CASE.fullmatch(case)
    prefix = f"run-{run_id}/attempt-{attempt}"
    return prefix if case is None else prefix + "/" + case


def validate_entry_identity(entry):
    run_id, case = entry["run_id"], entry["case"]
    assert type(run_id) is int and run_id > 0 and isinstance(case, str) and CASE.fullmatch(case)
    attempt = source_attempt(entry)
    # Existing records keep their original links and any explicitly known attempt.
    allowed = {f"run-{run_id}/{case}"}
    if attempt is not None:
        allowed.add(identity(run_id, attempt, case))
    assert entry["id"] in allowed and entry["path"] == entry["id"] + "/result.json", "Invalid archive identity"
    return entry["id"]


def existing_attempt(entries, run_id, attempt, case):
    """Do not infer an attempt for a historical record whose provenance lacks it."""
    found = [entry for entry in entries if entry["run_id"] == run_id and entry["case"] == case
             and source_attempt(entry) == attempt]
    assert len(found) <= 1, "Ambiguous archive source attempt"
    return found[0] if found else None


def order(entry):
    return entry["run_id"], source_attempt(entry) or 0, entry["case"], entry["id"]


def newest_first(entry):
    run_id, attempt, case, ident = order(entry)
    return -run_id, -attempt, case, ident
