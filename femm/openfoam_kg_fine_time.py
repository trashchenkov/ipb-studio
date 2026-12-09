#!/usr/bin/env python3
"""Bounded actual-step control from the immutable dimensional fine KG field.

The original 180 t* field is never replaced by a later, better-settled source.
The old numerical modules remain unchanged because the source checkpoint pins
their hashes.  Each branch advances by 30 t*, retaining all fields and logs for
solver-free replay. Numerical, experimental and spatial conclusions are separate.
"""
import argparse
import copy
import hashlib
import math
import os
from pathlib import Path
import platform
import re
import shutil
import tempfile

import numpy as np
import scipy
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_dimensional_grid as dimensional
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_stationary_time as temporal
from source_provenance import source_url

ROOT = Path(__file__).resolve().parents[1]
MEDIUM = ROOT / "docs/experiments/kg-stationary-time-48159205174/result.json"
SOURCE_RESULT = ROOT / "docs/experiments/kg-dimensional-grid-48167647936/fine-180/result.json"
SOURCE_RUN = 48167647936
SOURCE_ATTEMPT = 1
SOURCE_SHA = "719b950519d249666c1b2236625a4d3b55531ecb"
SOURCE_ARTIFACT = 16261551171
SOURCE_ZIP_SHA256 = "ef679856638321e786cdc8c76e4c2ed40c0b6b9a27a88e927009d48c9d4f6684"
SOURCE_RESULT_SHA256 = "7f16df41464f686a93486c178ac9c7b80d8d4619d5064982bf22e3646db03676"
SOURCE_CHECKPOINT_SHA256 = "c26c377fb9a027f573032e488b799c4543a76f7933535378e5bea70946d22aea"
SOURCE_NAME = "IPB KG dimensional three-grid convergence"
SOURCE_PATH = ".github/workflows/openfoam-kg-dimensional-grid.yml"
SOURCE_CREATED_AT = "2026-12-08T21:39:21Z"
START = 180
STAGE = 30
MIN_END = 240
MAX_END = 360
SCHEMA = "ipb-kg-fine-time-branch-v1"
CHECKPOINT_SCHEMA = "ipb-kg-fine-time-checkpoint-v1"


def implementation_hashes():
    return dict(dimensional.implementation_hashes(),
                **{Path(__file__).name: temporal.file_hash(Path(__file__))})


def validate_metadata(meta):
    dimensional.grid.verify_run(meta, SOURCE_RUN, SOURCE_SHA, SOURCE_NAME, temporal.REPOSITORY)
    assert meta["run_attempt"] == SOURCE_ATTEMPT, "Wrong producing attempt"
    assert meta["path"].split("@", 1)[0] == SOURCE_PATH, "Wrong producing workflow path"
    assert isinstance(meta["created_at"], str) and re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", meta["created_at"]), "Missing API source timestamp"
    assert meta["created_at"] == SOURCE_CREATED_AT, "Wrong API source timestamp"
    return dict(run_id=SOURCE_RUN, run_attempt=SOURCE_ATTEMPT, commit_sha=SOURCE_SHA,
                workflow=SOURCE_NAME, workflow_path=SOURCE_PATH,
                created_at=meta["created_at"],
                run_url=source_url(meta, repo=temporal.REPOSITORY),
                checkpoint_artifact_id=SOURCE_ARTIFACT,
                checkpoint_artifact_sha256=SOURCE_ZIP_SHA256,
                checkpoint_sha256=SOURCE_CHECKPOINT_SHA256,
                result_sha256=SOURCE_RESULT_SHA256)


def frozen_source():
    assert temporal.file_hash(SOURCE_RESULT) == SOURCE_RESULT_SHA256, "Retained fine report changed"
    source = gs.read(SOURCE_RESULT)
    dimensional.validate_result(source, dimensional.validate_baseline(MEDIUM))
    assert source["level"] == "fine" and source["job"]["cells"] == 27648
    assert source["end_freefall"] == START and source["complete"] and source["state"] == "converged"
    assert source["stages"][-2]["end_freefall"] == START - STAGE
    return source


def at_time(root, job, end):
    unit = prop.L / job["conditions"]["freefall_m_s"]
    matches = [(t, p) for t, p in of.time_dirs(root) if math.isclose(t / unit, end, abs_tol=1e-6)]
    assert len(matches) == 1, f"Missing or ambiguous saved time {end}"
    return matches[0]


def assess_at(root, job, end):
    """Replay the same three-snapshot criteria as the pinned physical assessor.

    Explicit times allow earlier stages to be checked without hiding later
    folders or invoking a solver. Tests compare this with assess_physical.
    """
    snaps = [prop.physical_snapshot(root, job, *at_time(root, job, t))
             for t in (end - 20, end - 10, end)]
    h, temperature, velocity, pressure = snaps[-1]
    c = job["conditions"]
    with np.load(root / "mesh.npz", allow_pickle=False) as data:
        area = data["cell_area"]
    drift = max(abs(x[key] / h[key] - 1) for x, _, _, _ in snaps
                for key in ("hot_W_per_m", "cold_W_per_m", "keq_mean"))
    dtemp = max(float(np.max(abs(temperature - t))) / c["delta_T_K"] for _, t, _, _ in snaps)
    du = max(restart.norm(area, velocity - u) /
             max(restart.norm(area, velocity), 1e-4 * c["freefall_m_s"])
             for _, _, u, _ in snaps)
    balance = max(x["wall_balance_relative"] for x, _, _, _ in snaps)
    mass = max(x["mass_relative_error"] for x, _, _, _ in snaps)
    bounded = all(c["Tcold_K"] - .005 * c["delta_T_K"] <= x["temperature_min_K"] <=
                  x["temperature_max_K"] <= c["Thot_K"] + .005 * c["delta_T_K"]
                  for x, _, _, _ in snaps)
    low_mach = all(x["max_Mach"] < .01 for x, _, _, _ in snaps)
    velocity_ok = du < .02 if job["g_m_s2"] else (
        max(x["max_velocity_m_s"] for x, _, _, _ in snaps) < .005 * c["freefall_m_s"])
    checks = dict(wall_or_mean_drift=drift, temperature_change_relative=dtemp,
                  velocity_change_relative=du, max_wall_balance_relative=balance,
                  max_mass_relative_error=mass, bounded_temperature=bounded,
                  low_Mach=low_mach, velocity_screen=velocity_ok)
    checks["accepted"] = bool(drift < .0005 and dtemp < .005 and velocity_ok and
                               balance < .001 and mass < .001 and bounded and low_mach)
    return [x[0] for x in snaps], checks, dict(T_K=temperature, U_m_s=velocity, p_Pa=pressure)


def saved_native(root, job, snapshot):
    """Independent integral of already saved grad(T); never postProcess."""
    _, folder = at_time(root, job, snapshot["time_freefall"])
    text = of.strip((folder / "grad(T)").read_text())
    with np.load(root / "mesh.npz", allow_pickle=False) as mesh:
        normals, areas = mesh["face_normals"], mesh["face_areas"]
    c, flux = job["conditions"], {}
    for patch, wall, sign in (("hot", c["Thot_K"], 1), ("cold", c["Tcold_K"], -1)):
        p = job["patches"][patch]
        a, b = p["start"], p["start"] + p["count"]
        gradient = of.boundary_values(text, patch, p["count"], 3)
        flux[patch] = float(sign * prop.conductivity(wall, job) *
                            np.dot(np.sum(gradient * normals[a:b], axis=1), areas[a:b]) / of.DEPTH)
    error = max(abs(flux[key] / snapshot[key + "_W_per_m"] - 1) for key in flux)
    return dict(status="compared", flux_W_per_m=flux, max_relative_difference=error, passed=error < 1e-5)


def replay_native(saved, computed):
    assert saved["status"] == computed["status"] == "compared"
    dimensional.replay_diagnostics(saved["flux_W_per_m"], computed["flux_W_per_m"])
    dimensional.replay_diagnostics({k: saved[k] for k in ("max_relative_difference", "passed")},
                                  {k: computed[k] for k in ("max_relative_difference", "passed")})


def actual_steps(root, job, end):
    path = root / f"solve-{end:g}.log"
    assert path.is_file(), "Missing stage actual-step log"

    class OneLog:
        def glob(self, pattern):
            assert pattern == "solve-*.log"
            return [path]

    return temporal.actual_steps(OneLog(), job, end)


def field_from(root, job, end):
    _, temperature, velocity, pressure = prop.physical_snapshot(root, job, *at_time(root, job, end))
    return dict(T_K=temperature, U_m_s=velocity, p_Pa=pressure)


def read_fields(path):
    with np.load(path, allow_pickle=False) as data:
        assert set(data.files) == {"T_K", "U_m_s", "p_Pa"}
        return {key: data[key].copy() for key in data.files}


def assert_fields_equal(saved, computed):
    assert saved.keys() == computed.keys()
    for key in saved:
        np.testing.assert_array_equal(saved[key], computed[key], err_msg=key)


def validate_source(root, metadata):
    producer = validate_metadata(metadata)
    assert temporal.file_hash(root / "checkpoint.json") == SOURCE_CHECKPOINT_SHA256, "Wrong source checkpoint"
    baseline = dimensional.validate_baseline(MEDIUM)
    checkpoint = dimensional.validate_checkpoint(root, "fine", baseline)
    source = frozen_source()
    assert checkpoint["result"] == source, "Source differs from retained fine report"
    for stage in source["stages"][-2:]:
        hist, checks, _ = assess_at(root, source["job"], stage["end_freefall"])
        dimensional.replay_snapshots(stage["snapshots"], hist)
        dimensional.replay_diagnostics(stage["checks"], checks)
        replay_native(stage["native_wall_gradient"], saved_native(root, source["job"], hist[-1]))
    return source, producer


def manifest(root):
    return dimensional.checkpoint_manifest(root)


def stage_report(result):
    stage = result["stages"][-1] if result["stages"] else result["source"]
    final = stage["snapshots"][-1]
    return "\n".join([
        f"# KG fine actual-step branch: {result['branch']} at t*={result['end_freefall']}", "",
        f"Original producing source: {result['producer']['run_url']}; unchanged t*=180, 27648 cells.",
        f"End time: {result['end_freefall']}; comparison ready: {result['comparison_ready']}.",
        f"keq/k: {final['keq_mean']:.12g}; mass relative error: {final['mass_relative_error']:.7g}.",
        f"Stationary last-window screen: {stage['checks']['accepted']}.",
        "A completed branch is replayable numerical evidence, not a successful temporal or spatial validation.",
    ]) + "\n"


def write_checkpoint(root, out, result, fields):
    np.savez_compressed(root / "checkpoint-field.npz", **fields)
    gs.dump(root / "checkpoint.json", dict(schema=CHECKPOINT_SCHEMA, result=result, manifest=manifest(root)))
    out.mkdir(parents=True, exist_ok=False)
    gs.dump(out / "result.json", result)
    shutil.copy2(root / "checkpoint-field.npz", out / "field.npz")
    (out / "REPORT.md").write_text(stage_report(result), encoding="utf-8")


def prepare(source_root, metadata_path, branch, root, out):
    assert branch in temporal.BRANCHES
    assert not root.exists() and not out.exists(), "Refusing to overwrite a branch or report"
    source, producer = validate_source(source_root, gs.read(metadata_path))
    _, folder = at_time(source_root, source["job"], START)
    original_hashes = temporal.case_hashes(source_root, folder)
    restart.copy_case(source_root, folder, root)
    assert temporal.case_hashes(root, root / folder.name) == original_hashes, "Restart copy changed input"
    shutil.copy2(source_root / "checkpoint-field.npz", root / "source-field.npz")
    # This fixed digest anchors the source input map even during offline replay
    # of a later branch checkpoint; the editable result cannot remove a field.
    shutil.copy2(source_root / "checkpoint.json", root / "source-checkpoint.json")
    result = dict(schema=SCHEMA, branch=branch, start_freefall=START, end_freefall=START,
                  time_limits=list(temporal.BRANCHES[branch]), producer=producer,
                  implementation_sha256=implementation_hashes(), source=source,
                  source_input_sha256=original_hashes, source_time_folder=folder.name,
                  source_field_sha256=temporal.file_hash(root / "source-field.npz"),
                  initial_fvsolution=(source_root / "system/fvSolution").read_text(),
                  job=copy.deepcopy(source["job"]), stages=[], state="prepared", comparison_ready=False)
    write_checkpoint(root, out, result, read_fields(root / "source-field.npz"))
    replay(root)
    assert temporal.case_hashes(source_root, folder) == original_hashes, "Original source was modified"
    return result


def pressure_value(text):
    values = re.findall(r"\bpRefValue\s+([+\-0-9.eE]+)\s*;", text)
    assert len(values) == 1, "Ambiguous pressure reference"
    return float(values[0])


def expected_fvsolution(initial, value):
    text, count = re.subn(r"(\bpRefValue\s+)[+\-0-9.eE]+\s*;",
                         lambda m: m[1] + format(value, ".17g") + ";", initial)
    assert count == 1
    return text


def expected_control(job, end, branch):
    """Construct the entire pinned control dictionary without touching a case."""
    with tempfile.TemporaryDirectory(prefix="kg-fine-control-") as directory:
        root = Path(directory)
        restart.control(root, job, end, purge=0)
        text = (root / "system/controlDict").read_text()
    unit = prop.L / job["conditions"]["freefall_m_s"]
    co, dt_star = temporal.BRANCHES[branch]
    for key, value in (("maxCo", co), ("maxDeltaT", dt_star * unit)):
        text, count = re.subn(r"(?m)^(\s*" + key + r"\s+)[^;]+;",
                             lambda m: m[1] + format(value, ".17g") + ";", text)
        assert count == 1
    return text


def validate_structure(root, result):
    assert result["schema"] == SCHEMA and result["branch"] in temporal.BRANCHES
    assert result["source"] == frozen_source()
    assert result["job"] == result["source"]["job"], "Physical job changed"
    assert gs.read(root / "job.json") == result["job"]
    assert result["implementation_sha256"] == implementation_hashes(), "Temporal code differs"
    assert tuple(result["time_limits"]) == temporal.BRANCHES[result["branch"]]
    producer = result["producer"]
    assert (producer["run_id"], producer["run_attempt"], producer["commit_sha"],
            producer["checkpoint_artifact_id"], producer["checkpoint_artifact_sha256"],
            producer["checkpoint_sha256"], producer["result_sha256"]) == (
                SOURCE_RUN, SOURCE_ATTEMPT, SOURCE_SHA, SOURCE_ARTIFACT, SOURCE_ZIP_SHA256,
                SOURCE_CHECKPOINT_SHA256, SOURCE_RESULT_SHA256)
    assert producer["workflow"] == SOURCE_NAME and producer["workflow_path"] == SOURCE_PATH
    assert producer["created_at"] == SOURCE_CREATED_AT
    assert producer["run_url"] == f"https://github.com/{temporal.REPOSITORY}/actions/runs/{SOURCE_RUN}/attempts/1"
    assert result["start_freefall"] == START
    stages = result["stages"]
    assert len(stages) <= (MAX_END - START) // STAGE
    assert [s["end_freefall"] for s in stages] == list(range(START + STAGE, START + STAGE * (len(stages) + 1), STAGE))
    end = START + STAGE * len(stages)
    assert result["end_freefall"] == end
    assert type(result["comparison_ready"]) is bool and result["comparison_ready"] == (end >= MIN_END)
    assert result["state"] == ("prepared" if not stages else "advanced")
    assert temporal.file_hash(root / "source-field.npz") == result["source_field_sha256"]
    assert temporal.file_hash(root / "source-checkpoint.json") == SOURCE_CHECKPOINT_SHA256, "Original checkpoint anchor changed"
    origin = gs.read(root / "source-checkpoint.json")
    assert origin["schema"] == dimensional.CHECKPOINT_SCHEMA and origin["result"] == result["source"]
    assert result["source_field_sha256"] == origin["manifest"]["checkpoint-field.npz"]
    source_folder = root / result["source_time_folder"]
    _, actual_source_folder = at_time(root, result["job"], START)
    assert source_folder == actual_source_folder
    expected_inputs = {path: digest for path, digest in origin["manifest"].items()
                       if path in ("job.json", "mesh.npz") or
                       path.startswith(("constant/", "system/", result["source_time_folder"] + "/"))}
    assert result["source_input_sha256"] == expected_inputs, "Original solver input manifest changed"
    assert hashlib.sha256(result["initial_fvsolution"].encode()).hexdigest() == expected_inputs["system/fvSolution"]
    for path, digest in result["source_input_sha256"].items():
        assert path and not Path(path).is_absolute() and ".." not in Path(path).parts
        if stages and path in ("system/controlDict", "system/fvSolution"):
            continue
        assert temporal.file_hash(root / path) == digest, f"Original solver input changed: {path}"
    if stages:
        expected = expected_fvsolution(result["initial_fvsolution"], stages[-1]["pressure_anchor"]["new_reference_Pa"])
        assert (root / "system/fvSolution").read_text() == expected, "Non-reference solver setting changed"
        assert (root / "system/controlDict").read_text() == expected_control(
            result["job"], end, result["branch"]), "Time-control dictionary changed"
    assert {p.name for p in root.glob("solve-*.log")} == {f"solve-{s['end_freefall']:g}.log" for s in stages}
    return dimensional.verify_mesh(root, result["job"], "fine")


def validate_anchor(root, result, stage, previous):
    anchor, job = stage["pressure_anchor"], result["job"]
    t, folder = at_time(root, job, previous)
    cells = re.findall(r"\bpRefCell\s+(\d+)\s*;", result["initial_fvsolution"])
    assert len(cells) == 1
    cell = int(cells[0])
    values = of.parse_value(of.strip((folder / "p").read_text()), "internalField", job["cells"], 1)[:, 0]
    assert 0 <= cell < job["cells"] and np.all(np.isfinite(values))
    assert anchor["cell"] == cell and math.isclose(anchor["time_s"], t, abs_tol=1e-10)
    assert anchor["saved_cell_pressure_Pa"] == anchor["new_reference_Pa"] == float(values[cell])


def validate_parent(root, result, stage, index, previous):
    path = root / "history" / f"checkpoint-{previous:g}.json"
    assert temporal.file_hash(path) == stage["previous_checkpoint_sha256"], "Previous checkpoint link changed"
    parent = gs.read(path)
    assert parent["schema"] == CHECKPOINT_SCHEMA
    expected = copy.deepcopy(result)
    expected.update(stages=result["stages"][:index], end_freefall=previous,
                    state="prepared" if index == 0 else "advanced", comparison_ready=previous >= MIN_END)
    assert parent["result"] == expected, "Previous result is not the unchanged branch prefix"
    # Those runtime outputs are intentionally replaced by the next stage. The
    # original fields, historical logs and all physical inputs remain present.
    replaced = {"system/controlDict", "system/fvSolution", "checkMesh.log",
                "checkpoint-field.npz", "native-gradient.log"}
    for relative, digest in parent["manifest"].items():
        assert relative and not Path(relative).is_absolute() and ".." not in Path(relative).parts
        if relative not in replaced:
            assert temporal.file_hash(root / relative) == digest, f"Previous retained file changed: {relative}"
    fields = root / "history" / f"field-{previous:g}.npz"
    assert temporal.file_hash(fields) == parent["manifest"]["checkpoint-field.npz"]
    assert_fields_equal(read_fields(fields), field_from(root, result["job"], previous))


def replay(root):
    """Validate every file, retained stage, native gradient and initial field."""
    checkpoint = gs.read(root / "checkpoint.json")
    assert checkpoint["schema"] == CHECKPOINT_SCHEMA
    assert checkpoint["manifest"] == manifest(root), "Temporal checkpoint file digest mismatch"
    result = checkpoint["result"]
    validate_structure(root, result)
    job = result["job"]
    source_fields = field_from(root, job, START)
    assert_fields_equal(read_fields(root / "source-field.npz"), source_fields)
    previous_reference = pressure_value(result["initial_fvsolution"])
    previous = START
    for index, stage in enumerate(result["stages"]):
        end = stage["end_freefall"]
        hist, checks, fields = assess_at(root, job, end)
        dimensional.replay_snapshots(stage["snapshots"], hist)
        dimensional.replay_diagnostics(stage["checks"], checks)
        dimensional.replay_diagnostics(stage["actual_steps"], actual_steps(root, job, end))
        replay_native(stage["native_wall_gradient"], saved_native(root, job, hist[-1]))
        assert stage["solver_log_sha256"] == temporal.file_hash(root / f"solve-{end:g}.log")
        validate_anchor(root, result, stage, previous)
        assert stage["pressure_anchor"]["previous_reference_Pa"] == previous_reference
        validate_parent(root, result, stage, index, previous)
        previous_reference = stage["pressure_anchor"]["new_reference_Pa"]
        previous = end
    final_fields = field_from(root, job, result["end_freefall"])
    assert_fields_equal(read_fields(root / "checkpoint-field.npz"), final_fields)
    return result


def advance(root, end, out, branch=None):
    assert os.environ.get("IPB_OPENFOAM_VERSION") == "2512"
    assert platform.python_version_tuple()[:2] == ("3", "12")
    assert np.__version__ == "2.2.6" and scipy.__version__ == "1.15.3"
    assert not out.exists(), "Refusing to overwrite a stage report"
    old = replay(root)
    if branch is not None:
        assert old["branch"] == branch, "Wrong branch checkpoint"
    assert end == old["end_freefall"] + STAGE and end <= MAX_END, "Only the next bounded stage is permitted"
    parent = temporal.file_hash(root / "checkpoint.json")
    result = copy.deepcopy(old)
    history = root / "history"
    history.mkdir(exist_ok=True)
    for name, original in ((f"checkpoint-{old['end_freefall']:g}.json", "checkpoint.json"),
                           (f"field-{old['end_freefall']:g}.npz", "checkpoint-field.npz")):
        assert not (history / name).exists(), "Refusing to overwrite retained parent checkpoint"
        shutil.copy2(root / original, history / name)
    mesh_log = of.command(root, ["checkMesh"], "checkMesh.log")
    assert "Mesh OK." in mesh_log and "Failed" not in mesh_log
    anchor = temporal.branch_control(root, result["job"], end, result["branch"])
    # Every preceding field is required for stage-by-stage offline replay.
    path = root / "system/controlDict"
    text, count = re.subn(r"(?m)^(\s*purgeWrite\s+)[^;]+;", r"\g<1>0;", path.read_text())
    assert count == 1
    of.put(path, text)
    of.command(root, [prop.SOLVER], f"solve-{end:g}.log")
    hist, checks, temp, velocity, pressure = prop.assess_physical(root, result["job"])
    assert math.isclose(hist[-1]["time_freefall"], end, abs_tol=1e-6)
    native = prop.native_physical(root, result["job"], hist[-1])
    assert native["status"] == "compared", "Native gradient output unavailable"
    # A completed solve may fail a scientific criterion; preserve that evidence.
    current = dict(end_freefall=end, snapshots=hist, checks=checks,
                   native_wall_gradient=native, actual_steps=actual_steps(root, result["job"], end),
                   pressure_anchor=anchor, solver_log_sha256=temporal.file_hash(root / f"solve-{end:g}.log"),
                   previous_checkpoint_sha256=parent)
    result["stages"].append(current)
    result.update(end_freefall=end, state="advanced", comparison_ready=end >= MIN_END)
    write_checkpoint(root, out, result, dict(T_K=temp, U_m_s=velocity, p_Pa=pressure))
    replay(root)
    print(stage_report(result), flush=True)
    return result


def compare_values(source, branches):
    """The old criteria plus the excursions of BOTH source confirmation windows."""
    result = temporal.compare(source, branches)
    base = source["snapshots"][-1]
    source_excursion = max(abs(h["keq_mean"] - base["keq_mean"])
                           for stage in source["stages"][-2:] for h in stage["snapshots"])
    branch_excursion = result["maximum_stationary_mean_excursion_keq"]
    excursion = max(source_excursion, branch_excursion)
    guard = bool(result["reference_screen_passed"] and
                 result["source_threshold_margin_keq"] > result["maximum_mean_shift_from_source_keq"] + excursion)
    result.update(source_confirmation_mean_excursion_keq=source_excursion,
                  branch_stationary_mean_excursion_keq=branch_excursion,
                  maximum_stationary_mean_excursion_keq=excursion,
                  observed_threshold_guard_passed=guard,
                  stationary_time_check_passed=bool(result["temporal_screen_passed"] and
                                                   result["reference_screen_passed"] and
                                                   result["Ra_matched"] and guard))
    return result


def compare(normal_root, refined_root, out):
    assert not out.exists(), "Refusing to overwrite a comparison"
    inputs = {"normal": replay(normal_root), "refined": replay(refined_root)}
    normal, refined = inputs.values()
    for key in ("source", "producer", "job", "source_input_sha256", "source_field_sha256", "start_freefall"):
        assert normal[key] == refined[key], f"Branches have different source: {key}"
    assert normal["end_freefall"] == refined["end_freefall"] >= MIN_END
    branches = {}
    for name, item in inputs.items():
        assert item["branch"] == name and item["comparison_ready"]
        stage = item["stages"][-1]
        branches[name] = dict(job=item["job"], time_limits=item["time_limits"],
                              **{k: stage[k] for k in ("snapshots", "checks", "actual_steps", "native_wall_gradient")})
    with np.load(normal_root / "mesh.npz", allow_pickle=False) as mesh:
        area = mesh["cell_area"].copy()
    initial = read_fields(normal_root / "source-field.npz")
    normal_fields = read_fields(normal_root / "checkpoint-field.npz")
    refined_fields = read_fields(refined_root / "checkpoint-field.npz")
    delta = normal["job"]["conditions"]["delta_T_K"]
    branches["normal"]["source_field_reproduction"] = temporal.field_reproduction(area, initial, normal_fields, delta)
    field_difference = temporal.field_reproduction(area, normal_fields, refined_fields, delta)
    comparison = compare_values(normal["source"], branches)
    result = dict(schema="ipb-kg-fine-time-comparison-v1", producer=normal["producer"],
                  source=normal["source"], source_input_sha256=normal["source_input_sha256"],
                  source_actual_steps=normal["source"]["actual_steps"],
                  implementation_sha256=implementation_hashes(), branches=branches,
                  branch_checkpoint_sha256={"normal": temporal.file_hash(normal_root / "checkpoint.json"),
                                            "refined": temporal.file_hash(refined_root / "checkpoint.json")},
                  refined_to_normal_fields=field_difference, comparison=comparison,
                  fine_temporal_check_passed=comparison["stationary_time_check_passed"],
                  spatial_check_included=False, full_validation_passed=False,
                  transient_accuracy_checked=False,
                  scope="stationary fine-grid actual-step control from the exact retained t*=180 field")
    out.mkdir(parents=True, exist_ok=False)
    gs.dump(out / "result.json", result)
    lines = ["# KG dimensional fine-grid actual-step control", "",
             f"Immutable source: {normal['producer']['run_url']}; t*=180; 27648 cells.",
             "Both branches preserve the same initial fields, gas mass, geometry and physical model.", "",
             "| Branch | Final t* | Median actual dt* | keq/k | Reference error % | Stationary |",
             "|---|---:|---:|---:|---:|---|"]
    rows = [("source", normal["source"], normal["source"]["actual_steps"])]
    rows += [(name, b, b["actual_steps"]) for name, b in branches.items()]
    for name, row, steps in rows:
        h = row["snapshots"][-1]
        lines.append(f"| {name} | {h['time_freefall']:.9g} | {steps['median_dt_freefall']:.12g} | "
                     f"{h['keq_mean']:.12g} | {100*comparison['reference_errors'][name]:.9g} | {row['checks']['accepted']} |")
    fields = branches["normal"]["source_field_reproduction"]
    lines += ["", f"Original source reproduced by normal continuation: {comparison['source_reproduced']}.",
              f"Normal/source velocity L2: {fields['relative_velocity_L2']:.9g}; "
              f"T RMS / deltaT: {fields['temperature_RMS_over_deltaT']:.9g}; pressure L2: {fields['relative_pressure_L2']:.9g}.",
              f"Actual median step ratio: {comparison['median_step_ratio']:.9g} (required <=0.8).",
              f"Maximum refined/normal wall or mean flux change: {100*max(comparison['refined_to_normal_relative_flux'].values()):.9g}% (required <1%).",
              f"Numerical temporal screen: {comparison['temporal_screen_passed']}.",
              f"Original experimental 5% screen: {comparison['reference_screen_passed']}; Rayleigh target: {comparison['Ra_matched']}.",
              f"Source mean excursion over both confirmation windows: {comparison['source_confirmation_mean_excursion_keq']:.12g}.",
              f"Observed threshold headroom guard: {comparison['observed_threshold_guard_passed']}.",
              f"Fine stationary time-step check: {result['fine_temporal_check_passed']}.", "",
              "A failed source-reproduction screen leaves residual settling unresolved; the source is not replaced and tolerances are not enlarged.",
              "The observed temporal shifts are not uncertainty bounds. The nonmonotonic spatial sequence remains unresolved; full validation is false.",
              "This is not transient-trajectory accuracy, IPB operating-Rayleigh validation or FEMM/CFD coupling."]
    report = "\n".join(lines) + "\n"
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print(report, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("prepare", "advance", "replay", "compare"))
    for name in ("source", "metadata", "root", "out", "normal", "refined"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--branch", choices=tuple(temporal.BRANCHES))
    parser.add_argument("--end", type=int)
    args = parser.parse_args()
    if args.task == "prepare":
        assert all((args.source, args.metadata, args.branch, args.root, args.out))
        prepare(args.source, args.metadata, args.branch, args.root, args.out)
    elif args.task == "advance":
        assert all((args.root, args.end, args.out))
        advance(args.root, args.end, args.out, args.branch)
    elif args.task == "replay":
        assert args.root
        result = replay(args.root)
        if args.branch is not None:
            assert result["branch"] == args.branch, "Wrong branch checkpoint"
        print(f"Verified {result['branch']} checkpoint at t*={result['end_freefall']}; no solver or postprocessor invoked.")
    else:
        assert all((args.normal, args.refined, args.out))
        compare(args.normal, args.refined, args.out)


if __name__ == "__main__":
    main()
