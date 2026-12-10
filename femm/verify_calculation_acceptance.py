#!/usr/bin/env python3
"""Read-only acceptance of six standard unified calculation modes.

Bind the submitted request, immutable input/RAW/verified artifacts, the exact
public archive record and the PDF shipped by Pages. This command never builds
an archive, regenerates a public PDF, fetches GitHub metadata or observes a
browser. Saved API responses and a deployed reports directory must be supplied
by the caller. Optional browser captures are checked as evidence files only.
The two electrothermal network modes retain verify_publication_acceptance.py.
"""
import argparse
import contextlib
import copy
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys

import archive_attempts as aa
import ipb_cli as cli
import publish_distributed_thermal as thermal
import publish_network as network
import unified_workflow as unified
import workflow_artifacts as artifacts
from source_provenance import SOURCE_PROVENANCE_VERSION, exact_provenance, source_created_at, source_url
from verify_publication_acceptance import (
    check_artifact_zips, check_capture, file_record, same_json, tree_files, tree_record,
)

SCHEMA = "ipb-calculation-acceptance-v1"
FEMM_KINDS = {"femm_harmonic", "femm_harmonic_fault", "femm_lumped_thermal"}
NETWORK_KINDS = {"femm_shell_network": "shell", "femm_return_network": "return"}
KINDS = FEMM_KINDS | set(NETWORK_KINDS) | {"femm_distributed_thermal"}
TITLES = {
    "femm_harmonic": "Номинальный гармонический расчёт",
    "femm_harmonic_fault": "Гармонический расчёт аварийного сечения",
    "femm_lumped_thermal": "Связанный сосредоточенный нагрев",
    "femm_distributed_thermal": "Распределённый связанный нагрев",
    "femm_shell_network": "Продольная сеть оболочек",
    "femm_return_network": "Продольная сеть оболочек с металлической шиной G",
}


@contextlib.contextmanager
def diagnostics_to_stderr():
    """Keep CLI stdout as one JSON value, including child-process diagnostics.

    Python stream redirection alone cannot redirect a numerical verifier that
    inherits file descriptor 1. This CLI-only scope restores that descriptor
    even when verification fails; the library verify() API is unaffected.
    """
    output = sys.stdout
    output.flush()
    descriptor = output.fileno()
    saved = os.dup(descriptor)
    try:
        os.dup2(sys.stderr.fileno(), descriptor)
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        output.flush()
        os.dup2(saved, descriptor)
        os.close(saved)


def safe_path(root, relative):
    """Reject escapes and symlinks before opening a selected public file."""
    assert isinstance(relative, str) and relative and "\\" not in relative
    parts = relative.split("/")
    assert all(part not in ("", ".", "..") for part in parts), "Unsafe evidence path"
    assert not PurePosixPath(relative).is_absolute(), "Unsafe evidence path"
    assert root.is_dir() and not root.is_symlink(), "Missing or linked evidence directory"
    path = root
    for part in parts:
        path /= part
        assert not path.is_symlink(), "Evidence symlinks are not accepted"
    assert path.resolve().is_relative_to(root.resolve()), "Evidence path escapes its root"
    return path


def select_publication(run, kind, root, case):
    """Select exactly one attempt; never silently use the latest result."""
    rid, attempt = run["id"], run["run_attempt"]
    if kind in FEMM_KINDS:
        index_relative = "results/index.json"
        index = cli.gs.read(safe_path(root, index_relative))
        assert index["schema"] == "ipb-results-index-v1"
        entries = index["runs"]
        assert len({e["run_id"] for e in entries}) == len(entries), "Duplicate FEMM run ID"
        found = [e for e in entries if e["run_id"] == rid]
        assert len(found) == 1, "No unique public FEMM result for this source run"
        entry = found[0]
        assert aa.source_attempt(entry, required=True) == attempt, "Public FEMM attempt mismatch"
        assert entry["path"] == f"results/run-{rid}.json", "Unexpected FEMM result path"
        return dict(route="femm", entry=entry, id=f"run-{rid}", index=index_relative,
                    source=entry["path"], pdf=f"femm/run-{rid}.pdf", folder=None)
    route = "distributed" if kind == "femm_distributed_thermal" else "network"
    prefix = "studies/distributed-thermal" if route == "distributed" else "studies/networks"
    index_relative = prefix + "/index.json"
    index = cli.gs.read(safe_path(root, index_relative))
    if route == "network":
        entries = network.check_index(index)
    else:
        assert index["schema"] == thermal.INDEX_SCHEMA
        entries = index["entries"]
        ids = [aa.validate_entry_identity(e) for e in entries]
        assert len(set(ids)) == len(ids), "Duplicate distributed archive identity"
    entry = aa.existing_attempt(entries, rid, attempt, case)
    assert entry is not None, "No unique archive entry for this exact source attempt"
    ident = aa.identity(rid, attempt, case)
    assert entry["id"] == ident, "New calculation acceptance requires an attempt-qualified archive"
    assert entry["source_commit_sha"] == run["head_sha"], "Archive source commit mismatch"
    assert source_created_at(entry) == source_created_at(run), "Archive source creation timestamp mismatch"
    if route == "network" and exact_provenance(entry):
        assert entry["source_run_url"] == source_url(run), "Network source differs from workflow API"
    return dict(route=route, entry=entry, id=ident, index=index_relative,
                source=prefix + "/" + entry["path"],
                pdf=("thermal/" if route == "distributed" else "network/") + ident + ".pdf",
                folder=prefix + "/" + ident, prefix=prefix)


def public_files(root, layout):
    paths = {layout["index"], layout["source"]}
    if layout["folder"] is not None:
        folder = safe_path(root, layout["folder"])
        paths.update(layout["folder"] + "/" + name for name in tree_files(folder))
    return {name: file_record(safe_path(root, name)) for name in sorted(paths)}


def replay_iterations(kind, request, bundle, result):
    """Recheck every saved thermal solve, not merely the final RAW plus history.

    The normal CLI already checks each network basis/direct solve. For lumped
    and distributed thermal calculations it checks the final FEMM solve and
    history arithmetic. Bind the intermediate history to its own FEMM CSVs
    here as well; distributed iterations also repeat their nonlinear field
    solve. The original arrays and reports are never replaced.
    """
    if kind not in {"femm_lumped_thermal", "femm_distributed_thermal"}:
        return []
    payload = bundle / "calculation/payload"
    history = result["result"]["thermal"]["history"] if kind == "femm_lumped_thermal" else result["history"]
    iterations = payload / "iterations"
    expected_names = {f"{n:03d}" for n in range(1, len(history) + 1)}
    assert {p.name for p in iterations.iterdir()} == expected_names, "Incomplete or extra thermal iteration evidence"
    checked = []
    if kind == "femm_distributed_thermal":
        base, settings, _ = thermal.dt.validate(request)
        geometry = base["geometry"]
        ray = thermal.ct.rad.trace(geometry) if geometry.get("conductor_shape") == "four_angles" else None
        heat_settings = {**thermal.tf.SETTINGS, **settings}
    for number, row in enumerate(history, 1):
        assert row["iteration"] == number
        folder = iterations / f"{number:03d}"
        if kind == "femm_lumped_thermal":
            job = copy.deepcopy(result["job"])
            job["materials"]["phase_temperatures_C"] = row["input_temperatures_C"]
            assert same_json(cli.gs.read(folder / "job.json"), job), "Thermal iteration job/history mismatch"
            cli.execute([sys.executable, cli.HERE / "process.py", "--dir", folder, "--check-only"])
            raw = cli.gs.read(folder / "ipb_result.json")
            assert same_json(raw["job"], job), "Thermal iteration result/job mismatch"
            actual = {(r["phase"], r["region"]): r["P_W_per_m"] for r in raw["result"]["regions"]}
            expected = {(r["phase"], r["region"]): r["P_W_per_m"] for r in row["regions"]}
            assert len(actual) == len(expected) == len(row["regions"]) == len(raw["result"]["regions"]) == 6
            assert same_json(actual, expected), "Thermal history losses differ from the iteration RAW"
        else:
            used = row["input_temperatures_C"]
            job = thermal.dt.magnetic_job(base, settings, used)
            assert same_json(cli.gs.read(folder / "job.json"), job), "Distributed iteration job/history mismatch"
            gap = thermal.dt.gap_values(geometry, settings, used)
            data, _ = thermal.ct.heat_step(folder, job, used, "surface", ray,
                                         settings=heat_settings, gap_override=gap)
            # Newton iteration count and the last sub-tolerance residual are
            # platform diagnostics. Compare physical fields with the same
            # strict tolerances used by the publisher's final field replay.
            for key in ("mesh", "regions", "phase_heat_balance", "gap_k_W_mK_by_phase", "radiation"):
                thermal.compare(data[key], row[key])
        checked.append(dict(iteration=number, result=file_record(folder / "ipb_result.json")))
    return checked


def bind_publication(run, repo, request, kind, bundle, root, layout, verified):
    import report_pdf
    source = safe_path(root, layout["source"])
    raw_path = bundle / "calculation" / cli.RESULT_PATH[kind]
    raw = cli.gs.read(raw_path)
    assert file_record(raw_path)["sha256"] == verified["result_sha256"], "Replay result hash mismatch"
    entry = layout["entry"]
    raw_sources = {}
    if layout["route"] == "femm":
        public = cli.gs.read(source)
        assert same_json({k: v for k, v in public.items() if k != "provenance"},
                         {k: v for k, v in raw.items() if k != "provenance"}), "Public FEMM body differs from replayed RAW"
        expected = dict(workflow_run_id=run["id"], workflow_run_attempt=run["run_attempt"],
                        source_commit_sha=run["head_sha"], source="GitHub Actions Windows FEMM 4.2 (unified)",
                        status="validated", repository=repo, source_run_url=source_url(run, repo=repo),
                        created_at=source_created_at(run), source_provenance_version=SOURCE_PROVENANCE_VERSION)
        assert same_json(public["provenance"], expected), "Public FEMM provenance differs from source API"
        report_pdf.prepare_femm(public, entry)
        assert same_json(public.get("requested_job", public["job"]), request), "Public FEMM request mismatch"
        binding = "equal JSON body; added source provenance checked separately"
    elif layout["route"] == "distributed":
        base = safe_path(root, layout["prefix"])
        public = thermal.read_publication(base, entry, repo=repo)
        assert same_json(public["result"], raw), "Public distributed result differs from replayed RAW"
        assert same_json(raw["requested_job"], request), "Public distributed request mismatch"
        expected = thermal.item(run, entry["case"], raw)
        assert all(same_json(entry.get(k), value) for k, value in expected.items()), "Distributed index/source mismatch"
        assert entry["run_url"] == source_url(run, repo=repo), "Distributed source attempt URL mismatch"
        for key, value in thermal.source_provenance(run, repo).items():
            assert same_json(public["provenance"].get(key), value), "Distributed provenance differs from source API"
        final = raw_path.parent
        hashes = thermal.source_hashes(request, raw, final)
        assert entry["source_sha256"] == hashes, "Distributed source request/result/NPZ digest mismatch"
        raw_sources["thermal-field.npz"] = dict(raw_path=(final / "thermal-field.npz").relative_to(bundle).as_posix(),
                                               **file_record(final / "thermal-field.npz"))
        report_pdf.prepare_distributed(public, entry)
        binding = "equal wrapper result; canonical request/result and exact source NPZ digests"
    else:
        assert entry["kind"] == NETWORK_KINDS[kind], "Public network kind mismatch"
        public, _ = network.read_publication(safe_path(root, layout["prefix"]), entry)
        assert same_json(public["requested_job"], request), "Public network request mismatch"
        assert file_record(source) == file_record(raw_path), "Public network result differs from replayed RAW bytes"
        assert entry["result_sha256"] == verified["result_sha256"]
        files = {"result.json": raw_path, "REPORT.md": raw_path.parent / "REPORT.md"}
        for number, section in enumerate(public["sections"], 1):
            source_section = raw_path.parent / "sections" / f"{number:03d}" / "ipb_result.json"
            files[f"section-{number:03d}.json"] = source_section
            assert file_record(source_section)["sha256"] == section["source_sha256"]
        assert len(public["sections"]) == entry["section_count"]
        assert set(tree_files(source.parent)) == set(files), "Unexpected public network payload"
        for name, original in files.items():
            record = file_record(original)
            assert file_record(source.parent / name) == record, ("Public network file differs from replayed RAW bytes", name)
            raw_sources[name] = dict(raw_path=original.relative_to(bundle).as_posix(), **record)
        binding = "identical result, direct section JSON and REPORT bytes"
    return raw, dict(binding=binding, raw_file_sources=raw_sources)


def check_public_pdf(path, run, repo, kind, source_relative, source_sha, generator_sha):
    """Inspect the actual shipped PDF; rendering a replacement proves nothing."""
    import fitz
    import report_pdf
    with fitz.open(path) as document:
        assert not document.is_encrypted and 3 <= len(document) <= 18, "Invalid public PDF page count"
        texts, links = [], []
        for number, page in enumerate(document, 1):
            assert abs(page.rect.width - 595.28) < 1 and abs(page.rect.height - 841.89) < 1, "Public PDF must be A4"
            text = page.get_text()
            assert len(text.strip()) > 70, ("Blank public PDF page", number)
            texts.append(text)
            links += [link["uri"] for link in page.get_links() if "uri" in link]
            for block in page.get_text("dict")["blocks"]:
                if block["type"] != 0:
                    continue
                for line in block["lines"]:
                    for span in line["spans"]:
                        x0, y0, x1, y1 = span["bbox"]
                        assert x0 >= 12 and y0 >= 8 and x1 <= page.rect.width - 12 and y1 <= page.rect.height - 8, ("Clipped public PDF text", number)
        text = "\n".join(texts)
        compact = re.sub(r"\s+", "", text)
        spaced = re.sub(r"\s+", " ", text)
        assert "\ufffd" not in text, "Missing public PDF glyph"
        for required in ("Расчётный отчёт", "Электрические потери", "Геометрия", "Заключение", TITLES[kind]):
            assert required in spaced, ("Missing public PDF section or calculation kind", required)
        headings = [int(value) for value in re.findall(
            r"(?m)^(\d+)\. (?:Геометрия|Электрическая постановка|Электрические потери|Магнитное поле|Электромагнитные силы|Тепловая постановка|Температурное поле|Баланс и согласование|Результаты нагрева|Заключение)", text)]
        assert len(headings) >= 4 and headings == list(range(1, len(headings) + 1)), "Public PDF section numbering mismatch"
        assert "норматив" in text.lower(), "Missing public PDF model limitations"
        for value in (source_sha, run["head_sha"], generator_sha):
            assert value in compact, "Public PDF source/generator digest mismatch"
        assert re.search(r"(?<!\d)" + str(run["id"]) + r"(?!\d)", text), "Public PDF run ID mismatch"
        assert re.search(r"Попытка исходного запуска\s+" + str(run["run_attempt"]) + r"(?!\d)", spaced), "Public PDF source attempt mismatch"
        assert "Время исходного запуска: " + source_created_at(run) in spaced, "Public PDF source creation timestamp mismatch"
        expected_url = source_url(run, repo=repo)
        run_links = [url for url in links if re.match(r"https://github\.com/[^/]+/[^/]+/actions/runs/", url)]
        assert run_links and all(url == expected_url for url in run_links), "Public PDF contains a missing or inexact attempt URL"
        assert report_pdf.SITE + source_relative in links, "Public PDF source JSON link mismatch"
        if kind == "femm_distributed_thermal":
            assert "Температурное поле" in spaced and "Баланс и согласование" in spaced
        return dict(pages=len(document), source_run_url=expected_url, source_run_links=len(run_links),
                    source_created_at=source_created_at(run), source_commit_sha=run["head_sha"],
                    run_attempt=run["run_attempt"], generator_sha=generator_sha)


def check_report_manifest(reports, root, layout, run, repo, kind, expected_generator_sha=None):
    manifest = cli.gs.read(safe_path(reports, "index.json"))
    assert manifest["schema"] == "ipb-report-index-v1"
    generator = manifest["generator_sha"]
    assert isinstance(generator, str) and re.fullmatch(r"[a-f0-9]{40}", generator), "Missing public report generator commit"
    assert expected_generator_sha is None or generator == expected_generator_sha, "Deployed report generator commit mismatch"
    entries = manifest["entries"]
    assert len({e["path"] for e in entries}) == len(entries), "Duplicate public PDF path"
    selected = [e for e in entries if e["path"] == layout["pdf"]]
    assert len(selected) == 1, "No unique public PDF manifest entry for this calculation"
    entry = selected[0]
    assert entry["kind"] == layout["route"] and entry["run_id"] == run["id"] and entry["source"] == layout["source"], "Public PDF manifest identity mismatch"
    if layout["route"] != "femm":
        assert entry["case"] == layout["entry"]["case"], "Public PDF manifest case mismatch"
    source_record = file_record(safe_path(root, layout["source"]))
    pdf = safe_path(reports, layout["pdf"])
    pdf_record = file_record(pdf)
    assert entry["source_sha256"] == source_record["sha256"], "Public PDF manifest source digest mismatch"
    assert entry["pdf_sha256"] == pdf_record["sha256"], "Public PDF manifest PDF digest mismatch"
    details = check_public_pdf(pdf, run, repo, kind, layout["source"], source_record["sha256"], generator)
    return dict(path=layout["pdf"], source=layout["source"], source_sha256=source_record["sha256"],
                **pdf_record, **details)


def verify(run, repo, request_file, bundle, proof, archive_root, published_reports, *, case="user",
           input_bundle=None, restored=None, clipboard=None, downloads=None,
           artifact_records=None, artifact_zips=None, expected_generator_sha=None):
    """Accept saved evidence without network access or any publication writes."""
    artifacts.check_source(run, repo, {"unified-calculation.yml": unified.NAME})
    assert run["event"] == "workflow_dispatch", "Manual calculation acceptance requires workflow_dispatch"
    source_created_at(run)
    expected = unified.identity(run["id"], run["run_attempt"], run["head_sha"])
    assert isinstance(case, str) and aa.CASE.fullmatch(case)
    submitted = request_file.read_bytes()
    request = unified.parse_request(submitted)
    kind = cli.dispatch(request)
    assert kind in KINDS, "Use verify_publication_acceptance.py for electrothermal network modes"
    layout = select_publication(run, kind, archive_root, case)
    roots = {"raw": bundle, "verified": proof}
    if input_bundle is not None:
        roots["input"] = input_bundle
    before = {name: tree_files(root) for name, root in roots.items()}
    public_before = public_files(archive_root, layout)
    reports_before = {name: file_record(safe_path(published_reports, name)) for name in ("index.json", layout["pdf"])}
    request_record = file_record(request_file)
    captures_before = {name: file_record(path) for name, path in (("restored", restored), ("clipboard", clipboard)) if path is not None}
    downloads_before = tree_files(downloads) if downloads is not None else None
    assert (artifact_records is None) == (artifact_zips is None), "Supply both artifact records and ZIP directory"
    checked_artifacts = (check_artifact_zips(run, repo, artifact_records, artifact_zips, roots)
                         if artifact_records is not None else None)

    intent, received = unified.validate_intent(bundle, expected)
    assert intent["event"] == "workflow_dispatch" and intent["publish_result"] is True, "Explicit publication consent required"
    assert same_json(received, request) and intent["kind"] == kind, "Submitted request/intent mismatch"
    locations = {"raw_input": bundle / "input.json", "calculation_request": bundle / "calculation/request.json"}
    if input_bundle is not None:
        prepared, prepared_request = unified.validate_intent(input_bundle, expected)
        assert prepared == intent and same_json(prepared_request, request), "Prepared input intent mismatch"
        locations["prepared_input"] = input_bundle / "input.json"
    for name, path in locations.items():
        assert path.read_bytes() == submitted, ("Submitted request bytes changed", name)

    _, _, verified = unified.validate_proof(bundle, proof, expected)
    assert verified["request_sha256"] == request_record["sha256"] and verified["kind"] == kind
    raw, binding = bind_publication(run, repo, request, kind, bundle, archive_root, layout, verified)
    iterations = replay_iterations(kind, request, bundle, raw)
    public_pdf = check_report_manifest(published_reports, archive_root, layout, run, repo, kind, expected_generator_sha)
    captures = {}
    for name, path in (("restored_json", restored), ("clipboard_json", clipboard)):
        if path is not None:
            captures[name] = check_capture(path, submitted, request)
    if downloads is not None:
        captures["downloaded_files"] = {}
        for name, original in (("result.json", safe_path(archive_root, layout["source"])),
                               ("report.pdf", safe_path(published_reports, layout["pdf"]))):
            record = file_record(downloads / name)
            assert record == file_record(original), ("Browser download differs from public evidence", name)
            captures["downloaded_files"][name] = record

    for name, root in roots.items():
        assert tree_files(root) == before[name], ("Acceptance modified evidence", name)
    assert public_files(archive_root, layout) == public_before, "Acceptance modified public archive"
    assert {name: file_record(safe_path(published_reports, name)) for name in reports_before} == reports_before, "Acceptance modified public report evidence"
    assert file_record(request_file) == request_record, "Submitted request changed during acceptance"
    assert {name: file_record(path) for name, path in (("restored", restored), ("clipboard", clipboard)) if path is not None} == captures_before, "Browser capture changed during acceptance"
    if downloads is not None:
        assert tree_files(downloads) == downloads_before, "Downloaded evidence changed during acceptance"
    if checked_artifacts is not None:
        for record in checked_artifacts:
            actual = file_record(artifact_zips / f"{record['id']}.zip")
            assert actual["bytes"] == record["size_in_bytes"] and "sha256:" + actual["sha256"] == record["digest"], "Artifact ZIP changed during acceptance"
    proof_record = cli.gs.read(proof / "verification.json")
    return dict(
        schema=SCHEMA, kind=kind,
        scope=dict(full_raw_replay=True, all_thermal_iterations_replayed=bool(iterations),
                   public_archive=True, public_pdf_provenance=True, public_pdf_manifest=True,
                   public_sections_match_raw=kind in NETWORK_KINDS,
                   public_source_field_digest=kind == "femm_distributed_thermal",
                   public_image_hashes=kind == "femm_distributed_thermal", public_images_rerendered=False,
                   input_artifact=input_bundle is not None, artifact_zip_integrity=checked_artifacts is not None,
                   restored_json=restored is not None, clipboard_json=clipboard is not None,
                   downloaded_files=downloads is not None, live_browser_interactions=False,
                   live_deployment_checked=False),
        source_run={key: run[key] for key in ("id", "run_attempt", "event", "head_branch", "head_sha", "status", "conclusion", "created_at")},
        source_run_url=source_url(run, repo=repo), publish_result=True,
        request=dict(**request_record, exact_bytes_preserved=True, locations=["submitted", *locations]),
        result=dict(sha256=verified["result_sha256"], thermal_iteration_replays=iterations),
        archive=dict(id=layout["id"], path=layout["source"], run_attempt=run["run_attempt"],
                     attempt_qualified_path=layout["route"] != "femm", source_commit_sha=run["head_sha"],
                     public_json=file_record(safe_path(archive_root, layout["source"])), files=public_before, **binding),
        public_pdf=public_pdf, public_reports_index=reports_before["index.json"],
        verified_artifact_pdf=dict(**file_record(proof / "report.pdf"), pages=proof_record["report_pages"]),
        artifact_zips=checked_artifacts, browser_captures=captures,
        unchanged_evidence={**{name: tree_record(files) for name, files in before.items()},
                            "public_archive": tree_record(public_before), "public_reports": tree_record(reports_before)},
        verifier_version=cli.source_version(), verifier_script_sha256=cli.digest(Path(__file__)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    for name in ("run", "request", "bundle", "proof", "archive", "published-reports", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--case", default="user")
    parser.add_argument("--expected-generator-sha")
    for name in ("input-bundle", "restored", "clipboard", "downloads", "artifacts", "artifact-zips"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    protected = (args.bundle, args.proof, args.archive, args.published_reports, args.input_bundle, args.downloads, args.artifact_zips)
    assert not any(args.out.resolve().is_relative_to(root.resolve()) for root in protected if root is not None), "Write evidence outside checked directories"
    assert not args.out.exists(), "Refusing to replace acceptance evidence"
    with diagnostics_to_stderr():
        result = verify(cli.gs.read(args.run), args.repo, args.request, args.bundle, args.proof, args.archive,
                        args.published_reports, case=args.case, input_bundle=args.input_bundle,
                        restored=args.restored, clipboard=args.clipboard, downloads=args.downloads,
                        artifact_records=cli.gs.read(args.artifacts) if args.artifacts else None,
                        artifact_zips=args.artifact_zips, expected_generator_sha=args.expected_generator_sha)
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(encoded)
    print(encoded, end="")


if __name__ == "__main__":
    main()
