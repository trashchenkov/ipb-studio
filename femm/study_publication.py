#!/usr/bin/env python3
"""Fetch complete study evidence by attempt, then build the matching archive.

This catalog is shared by publishers and report replays. Downloads always pass
through workflow_artifacts' immutable ID, ZIP digest and exact-attempt checks.
All staging paths are relative to a caller-provided workspace outside the tree.
"""
import argparse
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import archive_attempts as aa
import workflow_artifacts as wa

ROOT = Path(__file__).resolve().parents[1]


def folders(names):
    return [(name, name) for name in names]


def source(filename, name, artifacts=(), *, inputs=None):
    return dict(filename=filename + ".yml", name=name, artifacts=list(artifacts), inputs=inputs)


SOURCES = {
    "shell-connection": source("shell-connection-study", "IPB finite end resistance study",
                               [("shell-connection-report", ".")]),
    "shell-length": source("shell-length-study", "IPB physical length and end resistance study",
                           [("shell-length-report", ".")]),
    "shell-unequal": source("shell-unequal-study", "IPB unequal end-link resistance study",
                            [("shell-unequal-report", ".")]),
    "shell-intermediate": source("shell-intermediate-study", "IPB intermediate floating bonding study",
                                 [("shell-intermediate-report", ".")]),
    "metallic-return": source("metallic-return-study", "IPB explicit metallic return study",
                              [("metallic-return-report", ".")]),
    "segmented-return": source("segmented-return-study", "IPB segmented metallic return study",
                               [("segmented-return-report", ".")]),
    "distributed-thermal": source("distributed-thermal", "IPB user-defined distributed thermal field",
                                  inputs="distributed"),
    "thermal-field": source("thermal-field-study", "IPB distributed steady thermal field",
                            folders(["thermal-field-summary"] + [
                                "heat-report-" + case for case in (
                                    "circular-bonded-h2", "circular-bonded-h1", "four_angles-bonded-h2",
                                    "four_angles-bonded-h1", "four_angles-isolated-h2")])),
    "coupled-thermal-field": source("coupled-thermal-field-study", "IPB coupled distributed thermal field",
                                    folders(["coupled-thermal-field-summary"] + [
                                        f"coupled-heat-final-{shape}-{mode}-{cooling}"
                                        for shape, mode in (("circular", "bonded"), ("four_angles", "bonded"), ("four_angles", "isolated"))
                                        for cooling in ("fixed", "surface")])),
    "geometry": source("geometry-study", "IPB nominal geometry and mesh study (24 FEMM solves)",
                       [("ipb-geometry-study-report", ".")]),
    "external-field": source("external-field-study", "IPB external field sensitivity (24 FEMM solves)",
                             [("ipb-external-field-report", ".")]),
    "force-nominal": source("force-density-study", "IPB element-wise Lorentz force pilot", folders([
        f"force-report-{shape}-{layout}-{mode}-h{mesh}" for shape, layout, mode, mesh in (
            ("circular", "row", "bonded", 4), ("four_angles", "row", "bonded", 4),
            ("four_angles", "row", "bonded", 2), ("four_angles", "triangle", "isolated", 4))])),
    "force-scaling": source("ab-force-study", "IPB AB harmonic distributed force study", folders([
        f"ab-report-{mode}-{ka}ka-h{mesh}" for mode in ("bonded", "isolated") for ka, mesh in ((20, 2), (100, 2), (100, 1))])),
    "force-agrawal": source("agrawal-force-study", "IPB Agrawal rated harmonic force study", folders([
        f"agrawal-force-report-{shape}-{mode}-{regime}" for shape, mode, regime in
        itertools.product(("circular", "four_angles"), ("bonded", "isolated"), ("ab_test", "abc_rating"))])),
    "triangle": source("thermal-layout-study", "IPB triangular coupled temperature field", folders([
        "triangle-thermal-summary"] + [f"triangle-heat-final-{shape}-triangle-{mode}"
                                     for shape, mode in itertools.product(("circular", "four_angles"), ("bonded", "isolated"))])),
    "cooling": source("cooling-sensitivity-study", "IPB cooling sensitivity at converged losses", folders([
        "cooling-sensitivity-summary"] + [f"cooling-sensitivity-{case}-surface"
                                         for case in ("circular-bonded", "four_angles-bonded", "four_angles-isolated")])),
    "exterior": source("exterior-radiation-study", "IPB exterior mutual radiation study", folders([
        "exterior-radiation-summary"] + [f"exterior-radiation-{layout}-{shape}-{mode}"
                                        for layout in ("row", "triangle")
                                        for shape, mode in (("circular", "bonded"), ("four_angles", "bonded"), ("four_angles", "isolated"))])),
    "shell-network-thermal": source("shell-network-thermal", "IPB coupled shell network thermal pilot", inputs="network-thermal"),
    "return-network-thermal": source("return-network-thermal", "IPB coupled metallic return thermal pilot", inputs="return-thermal"),
    "agrawal": source("agrawal-validation", "Validate Agrawal example 31.1 (FEMM)"),
}

# Upstream solver dependencies use the same trusted selection policy. The
# scientific baseline checks stay in their existing numerical study modules.
SOURCES["shell-basis"] = source("shell-connection-study", "IPB finite end resistance study",
                                 [("shell-connection-basis", ".")])
SOURCES["thermal-raw"] = source("thermal-field-study", "IPB distributed steady thermal field", folders([
    f"heat-raw-{case}" for case in ("circular-bonded-h2", "circular-bonded-h1", "four_angles-bonded-h2",
                                   "four_angles-bonded-h1", "four_angles-isolated-h2")]))
SOURCES["external-resume"] = source("external-field-study", "IPB external field sensitivity (24 FEMM solves)", folders([
    f"external-{layout}-{mode}" for layout, mode in itertools.product(("row", "triangle"), ("bonded", "isolated"))]))
CASE_PREFIXES = {"thermal-raw": "heat-raw-", "coupled-thermal-field": "coupled-heat-final-",
                 "triangle": "triangle-heat-final-", "external-resume": "external-"}


def route(sources, publisher=None, out=None, browser=None):
    return dict(sources=sources, publisher=publisher, out=out, browser=browser)


ROUTES = {
    "shell-connection": route(["shell-connection"], "publish_shell_connection_study.py", "shell-connections", "browser-shell-connection.cjs"),
    "shell-length": route(["shell-length"], "publish_shell_length_study.py", "shell-length", "browser-shell-length.cjs"),
    "shell-unequal": route(["shell-unequal"], "publish_shell_unequal_study.py", "shell-unequal", "browser-shell-unequal.cjs"),
    "shell-intermediate": route(["shell-intermediate"], "publish_shell_intermediate_study.py", "shell-intermediate", "browser-shell-intermediate.cjs"),
    "metallic-return": route(["metallic-return"], "publish_metallic_return_study.py", "metallic-return", "browser-metallic-return.cjs"),
    "segmented-return": route(["segmented-return"], "publish_segmented_return_study.py", "segmented-return", "browser-segmented-return.cjs"),
    "distributed-thermal": route(["distributed-thermal"], "publish_distributed_thermal.py", "distributed-thermal", "browser-distributed-thermal.cjs"),
    "thermal-field": route(["thermal-field"], "publish_thermal_field_study.py", "thermal-field", "browser-thermal-field.cjs"),
    "coupled-thermal-field": route(["coupled-thermal-field"], "publish_coupled_thermal_field_study.py", "coupled-thermal-field", "browser-coupled-thermal-field.cjs"),
    "field": route(["geometry", "external-field"], "publish_field_study.py", "external-field", "browser-external-field.cjs"),
    "force": route(["force-nominal", "force-scaling", "force-agrawal"], "publish_force_study.py", "forces", "browser-force-study.cjs"),
    "thermal-comparison": route(["triangle", "cooling", "exterior"], "publish_thermal_comparison.py", "thermal-comparison", "browser-thermal-comparison.cjs"),
    "shell-network-thermal": route(["shell-network-thermal"]),
    "return-network-thermal": route(["return-network-thermal"]),
    "agrawal": route(["agrawal"], "publish_agrawal.py", "agrawal"),
    "shell-basis": route(["shell-basis"]),
    "thermal-raw": route(["thermal-raw"]),
    "coupled-source": route(["coupled-thermal-field"]),
    "triangle-source": route(["triangle"]),
    "metallic-source": route(["metallic-return"]),
    "external-resume": route(["external-resume"]),
}


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def source_key(run, keys):
    matches = [key for key in keys if SOURCES[key]["name"] == run["name"]]
    assert len(matches) == 1, "Unexpected source workflow"
    return matches[0]


def matrix_cases(folder):
    # Existing prepare jobs upload one request JSON per case; the matrix itself
    # is a job output, not an artifact. Use those digest-checked requests as the
    # source of truth. Enforce the same names as the final archive paths.
    cases = sorted(path.stem for path in folder.glob("*.json"))
    assert cases, "Missing source cases"
    assert len(cases) == len(set(cases)), "Duplicate source case"
    for case in cases:
        assert aa.CASE.fullmatch(case), f"Invalid source case: {case!r}"
        assert (folder / (case + ".json")).is_file(), f"Missing request for {case}"
    return cases


def matrix_inputs(key, folder):
    """Map safe archive cases to the original names on the verified source ZIPs."""
    aliases = {}
    if key == "return-network-thermal":
        # This pilot names its physical conductor G in the input and both
        # artifact names. Adapt only this exact spelling in the staging tree.
        original, canonical = "circular-loaded-G", "circular-loaded-g"
        names = {p.stem for p in folder.glob("*.json")}
        if original in names:
            assert canonical not in names, "Ambiguous return thermal source case"
            (folder / (original + ".json")).rename(folder / (canonical + ".json"))
            aliases[canonical] = original
    return {name: aliases.get(name, name) for name in matrix_cases(folder)}


def artifact_plan(key, run, *, cases=()):
    spec = SOURCES[key]
    if key == "agrawal":
        return [(f"ipb-agrawal-study-{run['id']}", ".")]
    if spec["inputs"]:
        prefix = spec["inputs"]
        names = cases if isinstance(cases, dict) else {name: name for name in cases}
        return [(prefix + "-inputs", "inputs")] + [
            (f"{prefix}-{kind}-{original}", f"{kind}-{case}")
            for case, original in names.items() for kind in ("raw", "final")]
    return spec["artifacts"]


def requirements(repo, keys, *, case=None):
    def required(run, available):
        key = source_key(run, keys)
        if key == "agrawal":
            assert run["event"] == "workflow_dispatch", "Agrawal evidence must come from the authorized manual study"
        spec = SOURCES[key]
        cases = ()
        if spec["inputs"]:
            with tempfile.TemporaryDirectory(prefix="ipb-study-inputs-") as temporary:
                destination = Path(temporary) / "inputs"
                wa.download_attempt_artifact(run, repo, available, spec["inputs"] + "-inputs", destination)
                cases = matrix_inputs(key, destination)
                if case is not None and case not in cases:
                    raise wa.ArtifactUnavailable(f"Source attempt does not contain report case {case}")
        elif case is not None:
            assert key in CASE_PREFIXES and CASE_PREFIXES[key] + case in dict(spec["artifacts"]), "Unexpected source case"
        return [name for name, _ in artifact_plan(key, run, cases=cases)]
    return required


def select(repo, keys, *, event=None, run_id=None, attempt=None, case=None):
    workflows = {SOURCES[key]["filename"]: SOURCES[key]["name"] for key in keys}
    return wa.select_source(repo, workflows, event=event, run_id=run_id, attempt=attempt,
                            required_artifacts=requirements(repo, keys, case=case))


def source_record(key, workspace):
    """Portable manifest paths, including when the producer runs on Windows."""
    base = workspace / key
    return dict(key=key, metadata=(base / "run-meta.json").relative_to(workspace).as_posix(),
                source=(base / "source").relative_to(workspace).as_posix(),
                selection=(base / "artifact-selection.json").relative_to(workspace).as_posix())


def fetch_one(repo, keys, workspace, *, event=None, run_id=None, attempt=None, case=None):
    run = select(repo, keys, event=event, run_id=run_id, attempt=attempt, case=case)
    key = source_key(run, keys)
    base = workspace / key
    metadata = base / "run-meta.json"
    dump(metadata, run)
    available = wa.list_artifacts(repo, run["id"])
    selections = []
    cases = ()
    prefix = SOURCES[key]["inputs"]
    if prefix:
        selections.append(wa.download_attempt_artifact(run, repo, available, prefix + "-inputs", base / "source/inputs"))
        cases = matrix_inputs(key, base / "source/inputs")
        if case is not None:
            assert case in cases, "Requested report case is absent from the selected source"
            cases = {case: cases[case]}
    for name, destination in artifact_plan(key, run, cases=cases):
        if prefix and destination == "inputs":
            continue
        if not prefix and case is not None and name != CASE_PREFIXES[key] + case:
            continue
        selections.append(wa.download_attempt_artifact(run, repo, available, name, base / "source" / destination))
    wa.write_selection(metadata, run, selections)
    wa.require_current(run, repo)
    return source_record(key, workspace)


def event_source():
    """Reusable workflows retain the caller event; never infer it from run ID."""
    if os.environ.get("GITHUB_EVENT_NAME") != "workflow_run":
        return None
    value = read(Path(os.environ["GITHUB_EVENT_PATH"]))
    assert isinstance(value.get("workflow_run"), dict), "Missing original workflow_run payload"
    return value


def run_number(value):
    if value in (None, ""):
        return None
    assert re.fullmatch(r"[1-9][0-9]*", str(value)), "Expected one positive workflow run ID"
    return int(value)


def upstream_provenance(run, repo, key):
    """Validate API metadata for a solver dependency without changing physics."""
    import study_archive
    wa.check_source(run, repo, {SOURCES[key]["filename"]: SOURCES[key]["name"]})
    return {**study_archive.provenance(run, repo), "repository": repo}


def check_upstream(data, key):
    """Bind embedded upstream evidence to an exact, offline-checkable identity."""
    from source_provenance import parse_source_url, source_created_at, SOURCE_PROVENANCE_VERSION
    value = data["source_provenance"]
    assert value["source_provenance_version"] == SOURCE_PROVENANCE_VERSION
    assert value["source_workflow"] == SOURCES[key]["name"]
    run_id = wa.positive_integer(value["workflow_run_id"])
    attempt = wa.positive_integer(value["workflow_run_attempt"])
    assert value["run_attempt"] == attempt
    assert re.fullmatch(r"[a-f0-9]{40}", value["source_commit_sha"])
    assert parse_source_url(value["run_url"]) == (wa.repository(value["repository"]), run_id, attempt)
    source_created_at(value)
    assert data["source_run_id"] == run_id and data["source_run_attempt"] == attempt
    assert data["source_commit_sha"] == value["source_commit_sha"]
    return value


def pin(route_name, repo, workspace, *, source_run=None, source_attempt=None, event=None):
    """Pin a matrix producer's common upstream; workers still verify each ZIP.

    This evidence records API selection only and is deliberately not a build
    manifest. The fetch command is required before using the payload.
    """
    keys = ROUTES[route_name]["sources"]
    assert len(keys) == 1, "Pin one upstream workflow for all matrix jobs"
    assert not workspace.exists(), "Refusing to overwrite pinned upstream metadata"
    run = select(repo, keys, event=event, run_id=run_number(source_run), attempt=source_attempt)
    key = source_key(run, keys)
    available = wa.list_artifacts(repo, run["id"])
    names = requirements(repo, keys)(run, available)
    rows = [wa.select_attempt_artifact(run, repo, available, name) for name in names]
    metadata = workspace / "run-meta.json"
    dump(metadata, run)
    wa.write_selection(metadata, run, [dict(id=row["id"], name=row["name"], digest=row["digest"],
                                          created_at=row["created_at"], run_attempt=run["run_attempt"],
                                          zip_verified=False) for row in rows])
    wa.require_current(run, repo)
    wa.output("run_id", run["id"])
    wa.output("run_attempt", run["run_attempt"])
    wa.output("metadata", str(metadata))
    wa.output("ready", "true")
    return run


def fetch(route_name, repo, workspace, *, source_run=None, source_attempt=None, event=None, kind_runs=None, case=None):
    assert route_name in ROUTES
    assert not workspace.exists(), "Refusing to overwrite fetched study evidence"
    workspace.mkdir(parents=True)
    keys = ROUTES[route_name]["sources"]
    selected = []
    if route_name == "thermal-comparison":
        assert not source_run and source_attempt is None, "Use per-kind run IDs for thermal comparison"
        event_key = source_key(event["workflow_run"], keys) if event else None
        for key in keys:
            selected.append(fetch_one(repo, [key], workspace, event=event if key == event_key else None,
                                      run_id=run_number((kind_runs or {}).get(key))))
        combined = workspace / "source"
        combined.mkdir()
        for item in selected:
            shutil.copy2(workspace / item["metadata"], combined / (item["key"] + "-meta.json"))
            for folder in (workspace / item["source"]).iterdir():
                assert not (combined / folder.name).exists(), "Conflicting comparison artifact paths"
                shutil.copytree(folder, combined / folder.name)
    else:
        selected.append(fetch_one(repo, keys, workspace, event=event, run_id=run_number(source_run), attempt=source_attempt, case=case))
    manifest = dict(schema="ipb-study-publication-evidence-v1", route=route_name, repo=repo, sources=selected)
    dump(workspace / "publication.json", manifest)
    check_current(repo, workspace)
    run = read(workspace / selected[0]["metadata"])
    wa.output("run_id", run["id"])
    wa.output("run_attempt", run["run_attempt"])
    wa.output("metadata", str(workspace / selected[0]["metadata"]))
    selected_source = workspace / selected[0]["source"]
    if case is not None and selected[0]["key"] in CASE_PREFIXES:
        selected_source /= CASE_PREFIXES[selected[0]["key"]] + case
    wa.output("source", str(selected_source))
    wa.output("archive", "studies/" + ROUTES[route_name]["out"] if ROUTES[route_name]["out"] else "")
    wa.output("ready", "true")
    return manifest


def evidence(repo, workspace):
    manifest = read(workspace / "publication.json")
    assert manifest["schema"] == "ipb-study-publication-evidence-v1" and manifest["repo"] == repo
    assert manifest["route"] in ROUTES and manifest["sources"]
    for item in manifest["sources"]:
        assert item["key"] in ROUTES[manifest["route"]]["sources"]
        assert item["metadata"] == item["key"] + "/run-meta.json"
        assert item["source"] == item["key"] + "/source"
        assert item["selection"] == item["key"] + "/artifact-selection.json"
        run = read(workspace / item["metadata"])
        selection = read(workspace / item["selection"])
        wa.check_source(run, repo, {SOURCES[item["key"]]["filename"]: SOURCES[item["key"]]["name"]})
        assert selection["run_id"] == run["id"] and selection["run_attempt"] == run["run_attempt"]
        assert selection["source_commit_sha"] == run["head_sha"]
    return manifest


def check_current(repo, workspace):
    manifest = evidence(repo, workspace)
    for item in manifest["sources"]:
        wa.require_current(read(workspace / item["metadata"]), repo)
    return manifest


def build(repo, workspace, *, browser=False):
    manifest = check_current(repo, workspace)
    name = manifest["route"]
    spec = ROUTES[name]
    assert spec["publisher"], "This route provides report inputs, not a public study archive"
    item = manifest["sources"][0]
    command = [sys.executable, str(ROOT / "femm" / spec["publisher"])]
    if name == "agrawal":
        command += ["--run", str(workspace / item["metadata"]), "--source", str(workspace / item["source"]),
                    "--destination", str(ROOT / "studies" / spec["out"])]
    else:
        command += ["--repo", repo, "--out", str(ROOT / "studies" / spec["out"])]
        if name == "thermal-comparison":
            command += ["--source", str(workspace / "source")]
        else:
            command += ["--run", str(workspace / item["metadata"]), "--source", str(workspace / item["source"])]
    subprocess.run(command, cwd=ROOT, check=True)
    if browser and spec["browser"]:
        run = read(workspace / item["metadata"])
        destination = str(workspace / "browser")
        args = ["node", str(ROOT / "tests" / spec["browser"])]
        if name == "field":
            args += [str(run["id"]), destination, str(run["run_attempt"])]
        elif name == "distributed-thermal":
            args += [destination, str(run["id"])]
        elif name in ("shell-connection", "shell-length", "shell-unequal", "shell-intermediate", "metallic-return",
                       "segmented-return", "thermal-field", "coupled-thermal-field"):
            args += [destination, str(run["id"]), str(run["run_attempt"])]
        else:
            args += [destination]
        subprocess.run(args, cwd=ROOT, check=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("pin", "fetch", "check-current", "build"))
    parser.add_argument("--repo", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--route", choices=ROUTES)
    parser.add_argument("--source-run", default="")
    parser.add_argument("--source-attempt", type=int)
    parser.add_argument("--triangle-run", default="")
    parser.add_argument("--cooling-run", default="")
    parser.add_argument("--exterior-run", default="")
    parser.add_argument("--case")
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    try:
        workspace.relative_to(ROOT)
    except ValueError:
        pass
    else:
        parser.error("Study staging must be outside the checkout (use RUNNER_TEMP)")
    try:
        if args.command == "pin":
            assert args.route, "Missing route"
            pin(args.route, args.repo, workspace, source_run=args.source_run, source_attempt=args.source_attempt, event=event_source())
        elif args.command == "fetch":
            assert args.route, "Missing route"
            fetch(args.route, args.repo, workspace, source_run=args.source_run, source_attempt=args.source_attempt, event=event_source(), case=args.case,
                  kind_runs={"triangle": args.triangle_run, "cooling": args.cooling_run, "exterior": args.exterior_run})
        elif args.command == "check-current":
            check_current(args.repo, workspace)
        else:
            build(args.repo, workspace, browser=args.browser)
    except wa.SupersededAttempt as exc:
        print(str(exc), flush=True)
        wa.output("ready", "false")
        if args.command not in ("pin", "fetch"):
            raise SystemExit(3)


if __name__ == "__main__":
    main()
