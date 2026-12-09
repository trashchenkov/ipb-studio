#!/usr/bin/env python3
"""Read-only acceptance of a published unified ABC or ABC + G thermal run.

The exact submitted request, raw numerical replay, verification artifact and
public archive must describe the same run/attempt/commit. Optional captures
check restored/copied JSON and downloaded files without claiming that this
offline command observed browser interactions. No GitHub operation is made.
"""
import argparse
import contextlib
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import archive_attempts as aa
import ipb_cli as cli
import publish_shell_network_thermal as archive
import report_local
import unified_workflow as unified
import workflow_artifacts as artifacts
from source_provenance import SOURCE_PROVENANCE_VERSION, exact_provenance, source_created_at, source_url

SCHEMA = "ipb-publication-acceptance-v1"


def file_record(path):
    assert path.is_file() and not path.is_symlink(), ("Missing or linked evidence", str(path))
    return dict(bytes=path.stat().st_size, sha256=cli.digest(path))


def tree_files(root):
    """Hash every file, including evidence that the numerical replay may not read."""
    assert root.is_dir() and not root.is_symlink(), "Expected an evidence directory"
    result = {}
    for path in sorted(root.rglob("*")):
        assert not path.is_symlink(), "Evidence symlinks are not accepted"
        if path.is_file():
            result[path.relative_to(root).as_posix()] = file_record(path)
    assert result, "Empty evidence directory"
    return result


def tree_record(files):
    raw = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return dict(files=len(files), bytes=sum(value["bytes"] for value in files.values()),
                sha256=hashlib.sha256(raw).hexdigest())


def same_json(left, right):
    """JSON structural equality, preserving booleans while allowing 1 and 1.0."""
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_json(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_json(a, b) for a, b in zip(left, right))
    return left == right


def check_capture(path, submitted, request):
    raw = path.read_bytes()
    assert same_json(unified.parse_request(raw), request), "Restored/copied JSON differs from submitted request"
    return dict(**file_record(path), exact_json_preserved=True, exact_bytes_preserved=raw == submitted)


def check_artifact_zips(run, repo, records, zip_dir, roots):
    """Bind saved API records and immutable ZIPs to the actual replay inputs."""
    if isinstance(records, dict):
        records = records["artifacts"]
    assert isinstance(records, list)
    checked = []
    with tempfile.TemporaryDirectory(prefix="ipb-acceptance-artifacts-") as tmp:
        for kind, root in roots.items():
            selected = artifacts.select_attempt_artifact(run, repo, records, "ipb-" + kind)
            zipped = zip_dir / f"{selected['id']}.zip"
            actual = file_record(zipped)
            assert selected["size_in_bytes"] == actual["bytes"], "Artifact ZIP size mismatch"
            destination = Path(tmp) / kind
            artifacts.extract_checked(zipped, destination, selected["digest"])
            assert tree_files(destination) == tree_files(root), "Artifact ZIP/extracted evidence mismatch"
            checked.append({key: selected[key] for key in ("id", "name", "digest", "size_in_bytes", "created_at")})
    return checked


def check_raw_fields(bundle, folder, entry, result):
    """Bind copied fields and section JSON to the exact replayed final iteration."""
    sources = {}
    iteration = result["history"][-1]["iteration"]
    assert type(iteration) is int and iteration > 0
    for section in range(1, entry["section_count"] + 1):
        relative = f"{section:03d}"
        final = bundle / "calculation/payload/final" / relative
        fields = {"thermal-field.npz": final / "thermal-field.npz"}
        if entry["kind"] == archive.RETURN_KIND:
            fields = {"thermal-field.npz": final / "abc/thermal-field.npz",
                      "return-field.npz": final / "return/thermal-field.npz"}
        fields["section.json"] = (bundle / "calculation/payload/iterations" / f"{iteration:03d}" /
                                  relative / "direct/ipb_result.json")
        for name, source in fields.items():
            target = relative + "/" + name
            record = file_record(source)
            assert file_record(folder / target) == record, ("Public field or section differs from replayed raw evidence", target)
            assert entry["files_sha256"][target] == record["sha256"]
            sources[target] = dict(raw_path=source.relative_to(bundle).as_posix(), **record)
    return sources


def verify(run, repo, request_file, bundle, proof, archive_root, *, case="user", input_bundle=None,
           restored=None, clipboard=None, downloads=None, artifact_records=None, artifact_zips=None,
           require_attempt_path=False):
    """Return checked evidence; never alter a calculation, proof, or archive.

    ``run`` and optional artifact records are saved GitHub API responses for
    the selected source attempt. Their authenticity/freshness is the caller's
    responsibility; retrospective acceptance does not require the latest run.
    The browser captures are optional files saved from real UI interactions.
    """
    artifacts.check_source(run, repo, {"unified-calculation.yml": unified.NAME})
    assert run["event"] == "workflow_dispatch", "Manual publication acceptance requires workflow_dispatch"
    expected = unified.identity(run["id"], run["run_attempt"], run["head_sha"])
    assert isinstance(case, str) and archive.CASE.fullmatch(case)
    submitted = request_file.read_bytes()
    request = unified.parse_request(submitted)
    kind = cli.dispatch(request)
    assert kind in archive.KINDS, "Acceptance supports ABC and ABC + G thermal networks"
    request_record = file_record(request_file)

    entries = archive.check_index(cli.gs.read(archive_root / "index.json"))
    entry = aa.existing_attempt(entries, run["id"], run["run_attempt"], case)
    assert entry is not None, "No unique archive entry for this exact source attempt"
    assert entry["source_commit_sha"] == run["head_sha"], "Archive source commit mismatch"
    assert entry["kind"] == kind, "Archive calculation kind mismatch"
    qualified = entry["id"] == aa.identity(run["id"], run["run_attempt"], case)
    assert qualified or not require_attempt_path, "An attempt-qualified archive path is required"
    folder = archive_root / entry["id"]

    roots = {"raw": bundle, "verified": proof}
    if input_bundle is not None:
        roots["input"] = input_bundle
    snapshots = {name: tree_files(root) for name, root in roots.items()}
    archive_before = tree_files(folder)
    index_before = file_record(archive_root / "index.json")
    assert (artifact_records is None) == (artifact_zips is None), "Supply both artifact records and ZIP directory"
    checked_artifacts = (check_artifact_zips(run, repo, artifact_records, artifact_zips, roots)
                         if artifact_records is not None else None)

    intent, received = unified.validate_intent(bundle, expected)
    assert intent["event"] == "workflow_dispatch" and intent["publish_result"] is True, "Explicit publication consent required"
    assert same_json(received, request) and intent["kind"] == kind
    request_locations = {"raw_input": bundle / "input.json",
                         "calculation_request": bundle / "calculation/request.json",
                         "archive_request": folder / "request.json"}
    if input_bundle is not None:
        prepared, prepared_request = unified.validate_intent(input_bundle, expected)
        assert prepared == intent and same_json(prepared_request, request), "Prepared input intent mismatch"
        request_locations["prepared_input"] = input_bundle / "input.json"
    for name, path in request_locations.items():
        assert path.read_bytes() == submitted, ("Submitted request bytes changed", name)

    # This invokes the complete FEMM/thermal replay and checks the local PDF
    # carried by the verification artifact. The compact archive alone cannot.
    _, _, verified = unified.validate_proof(bundle, proof, expected)
    assert verified["request_sha256"] == request_record["sha256"] and verified["kind"] == kind
    result = archive.read_publication(archive_root, entry)
    assert same_json(result["requested_job"], request)
    assert entry["files_sha256"]["request.json"] == verified["request_sha256"]
    assert entry["files_sha256"]["result.json"] == verified["result_sha256"], "Public result differs from replayed result"
    raw_files = check_raw_fields(bundle, folder, entry, result)
    run_url = source_url(run,repo=repo)
    precise_origin = exact_provenance(entry)
    # Attempt-qualified archives existed before PDFs acquired exact attempt
    # links. Only the explicit provenance version can require the new contract;
    # validating an older immutable PDF must never rewrite it.
    legacy_url = source_url(run["id"],repo=repo)
    pdf_url = entry.get("source_run_url", legacy_url)
    assert pdf_url in (run_url,legacy_url),"Archive source URL mismatch"
    if precise_origin:
        assert pdf_url == run_url,"Archive source URL mismatch"
        assert source_created_at(entry) == source_created_at(run),"Archive source creation timestamp mismatch"
    publication = dict(local=False, run_id=run["id"], run_attempt=run["run_attempt"],
                       source_commit_sha=run["head_sha"], source_run_url=pdf_url,
                       request_sha256=verified["request_sha256"], result_sha256=verified["result_sha256"])
    if precise_origin:
        publication.update(source_provenance_version=SOURCE_PROVENANCE_VERSION,created_at=entry["created_at"])
    pages = report_local.check_pdf(folder / "report.pdf", verified["request_sha256"], verified["result_sha256"],
                                   f"run-{run['id']}/attempt-{run['run_attempt']}", kind, publication=publication)
    proof_record = cli.gs.read(proof / "verification.json")

    captures = {}
    for name, path in (("restored_json", restored), ("clipboard_json", clipboard)):
        if path is not None:
            captures[name] = check_capture(path, submitted, request)
    if downloads is not None:
        captures["downloaded_files"] = {}
        downloaded_json = [name for name in ("request.json", "result.json") if (downloads / name).exists()]
        assert downloaded_json, "Supply the downloaded original request.json or result.json"
        for name in ("report.pdf", *downloaded_json):
            record = file_record(downloads / name)
            assert record == file_record(folder / name), ("Browser download differs from archive", name)
            captures["downloaded_files"][name] = record

    for name, root in roots.items():
        assert tree_files(root) == snapshots[name], ("Acceptance modified evidence", name)
    assert tree_files(folder) == archive_before, "Acceptance modified public files"
    assert file_record(archive_root / "index.json") == index_before, "Archive index changed during acceptance"
    return dict(
        schema=SCHEMA, kind=kind,
        scope=dict(full_raw_replay=True, public_archive=True, public_fields_match_raw=True, public_pdf_provenance=True,
                   public_sections_match_raw=True,
                   public_image_hashes=True, public_images_rerendered=False,
                   input_artifact=input_bundle is not None, artifact_zip_integrity=checked_artifacts is not None,
                   restored_json=restored is not None, clipboard_json=clipboard is not None,
                   downloaded_files=downloads is not None, live_browser_interactions=False),
        source_run={key: run[key] for key in ("id", "run_attempt", "event", "head_branch", "head_sha", "status", "conclusion", "created_at") if key in run},
        source_run_url=run_url, publish_result=True,
        request=dict(**request_record, exact_bytes_preserved=True, locations=["submitted", *request_locations]),
        result=dict(sha256=verified["result_sha256"], full_raw_replay=True),
        archive=dict(id=entry["id"], path=entry["path"], run_attempt=aa.source_attempt(entry, required=True),
                     attempt_qualified_path=qualified, source_commit_sha=entry["source_commit_sha"],
                     section_count=entry["section_count"], files=archive_before, raw_file_sources=raw_files),
        public_pdf=dict(**file_record(folder / "report.pdf"), pages=pages, source_run_url=pdf_url,
                        run_attempt=run["run_attempt"], source_commit_sha=run["head_sha"],
                        source_provenance_version=entry.get("source_provenance_version"),
                        source_created_at=entry["created_at"] if precise_origin else None,
                        legacy_provenance=not precise_origin),
        verified_artifact_pdf=dict(**file_record(proof / "report.pdf"), pages=proof_record["report_pages"]),
        artifact_zips=checked_artifacts, browser_captures=captures,
        unchanged_evidence={name: tree_record(files) for name, files in snapshots.items()},
        verifier_version=cli.source_version(), verifier_script_sha256=cli.digest(Path(__file__)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    for name in ("run", "request", "bundle", "proof", "archive", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--case", default="user")
    for name in ("input-bundle", "restored", "clipboard", "downloads", "artifacts", "artifact-zips"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--require-attempt-path", action="store_true")
    args = parser.parse_args()
    protected = (args.bundle, args.proof, args.archive, args.input_bundle, args.downloads, args.artifact_zips)
    assert not any(args.out.resolve().is_relative_to(root.resolve()) for root in protected if root is not None), "Write evidence outside checked directories"
    assert not args.out.exists(), "Refusing to replace acceptance evidence"
    with contextlib.redirect_stdout(sys.stderr):
        result = verify(cli.gs.read(args.run), args.repo, args.request, args.bundle, args.proof, args.archive,
                        case=args.case, input_bundle=args.input_bundle, restored=args.restored, clipboard=args.clipboard,
                        downloads=args.downloads, artifact_records=cli.gs.read(args.artifacts) if args.artifacts else None,
                        artifact_zips=args.artifact_zips, require_attempt_path=args.require_attempt_path)
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(encoded)
    print(encoded, end="")


if __name__ == "__main__":
    main()
