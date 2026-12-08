#!/usr/bin/env python3
"""Nested spatial control of the dimensional, pressure-matched KG air case.

Cold coarse/fine grids retain the same polygon, initial gas mass and physical
properties as the verified medium normal branch. Each bounded solve produces
a hash-checked restart, including saved auxiliary fields and adaptive time.
The diagnostic deliberately does not claim fine-grid temporal validation.
"""
import argparse
import copy
import math
import os
from pathlib import Path
import platform

import numpy as np
import scipy
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_grid_study as grid
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_stationary_time as temporal

SOURCE_RUN = 48159205174
SOURCE_SHA = "a8c8a79fb90afaeca6e75c5ae279d48e0b79a57f"
BASELINE_SHA256 = "707ed00588a05591c6aa291e3aba959e8d58d3f1634c048200669610d4d330ad"
LEVELS = {"coarse": (12, 1), "medium": (24, 2), "fine": (48, 4)}
STAGE = 30
MIN_STEADY = 120
MAX_END = 510
FLUX_KEYS = temporal.FLUX_KEYS
MESH_KEYS = {"cells", "points_2d", "internal_faces", "patches", "area_normalized",
             "depth_virtual_m", "radial_intervals", "angular_intervals", "initial_mass_kg_per_m"}
SCHEMA = "ipb-kg-dimensional-grid-stage-v1"
CHECKPOINT_SCHEMA = "ipb-kg-dimensional-grid-checkpoint-v1"


def validate_baseline(baseline, metadata=None):
    """Use the exact retained numeric report, not a movable latest artifact."""
    assert temporal.file_hash(baseline) == BASELINE_SHA256, "Medium report digest mismatch"
    if metadata is not None:
        grid.verify_run(gs.read(metadata), SOURCE_RUN, SOURCE_SHA,
                        "IPB KG stationary time-step control", temporal.REPOSITORY)
    result = gs.read(baseline)
    assert result["schema"] == "ipb-kg-stationary-time-check-v1"
    assert result["source_run_id"] == temporal.SOURCE_RUN
    assert result["source_commit_sha"] == temporal.SOURCE_SHA
    assert result["comparison"] == temporal.compare(result["source"], result["branches"])
    assert result["comparison"]["stationary_time_check_passed"]
    job = result["branches"]["normal"]["job"]
    assert job["conditions"] == prop.conditions("air-95600")
    assert (job["case"], job["solver"], job["openfoam_version"], job["transport"]) == (
        temporal.CASE, prop.SOLVER, "2512", "sutherland")
    verify_job(job, job, "medium")
    return result


def verify_job(job, medium_job, level):
    """Only spatial metadata and its roundoff-level area/mass may differ."""
    nr, split = LEVELS[level]
    nt = 144 * split
    assert job.keys() == medium_job.keys(), "Physical job schema changed"
    for key in job.keys() - MESH_KEYS:
        assert job[key] == medium_job[key], f"Physical input changed: {key}"
    assert (job["radial_intervals"], job["angular_intervals"], job["cells"],
            job["points_2d"], job["internal_faces"]) == (nr, nt, nr * nt, (nr + 1) * nt, (2 * nr - 1) * nt)
    start = job["internal_faces"]
    assert job["patches"] == {"hot": {"start": start, "count": nt},
                              "cold": {"start": start + nt, "count": nt},
                              "frontAndBack": {"start": start + 2 * nt, "count": 2 * nr * nt}}
    assert job["depth_virtual_m"] == medium_job["depth_virtual_m"] == of.DEPTH
    for key in ("area_normalized", "initial_mass_kg_per_m"):
        assert math.isfinite(job[key]) and job[key] > 0
        assert math.isclose(job[key], medium_job[key], rel_tol=1e-12), key


def verify_mesh(root, job, level):
    nr, split = LEVELS[level]
    xy, cells, _ = prop.annulus(prop.RI, prop.RO, nr, split)
    with np.load(root / "mesh.npz", allow_pickle=False) as data:
        # A checkpoint can move between runner CPU/BLAS implementations.
        # Its stored bytes are hash-checked; regenerated geometry may differ
        # by a few ulps without representing a different physical mesh.
        np.testing.assert_allclose(data["xy"], xy, rtol=0, atol=1e-15)
        np.testing.assert_array_equal(data["tri"], cells)
        area = data["cell_area"].copy()
    assert area.shape == (job["cells"],) and np.all(np.isfinite(area)) and np.all(area > 0)
    assert math.isclose(float(area.sum()), job["area_normalized"], rel_tol=1e-13)
    mass = float(area.sum()) * job["initial_pressure_Pa"] / (prop.R * job["conditions"]["Tmean_K"])
    assert math.isclose(mass, job["initial_mass_kg_per_m"], rel_tol=1e-12)
    return area


def setup(root, level, baseline):
    assert level in ("coarse", "fine")
    medium = baseline["branches"]["normal"]["job"]
    job = prop.physical_setup(root, temporal.CASE, initial_pressure_Pa=medium["initial_pressure_Pa"])
    assert not of.time_dirs(root), "Remeshing is only valid for the fresh uniform cold state"
    initial = {p.name: p.read_text() for p in (root / "0").iterdir() if p.is_file()}
    assert set(initial) == {"U", "T", "p", "p_rgh", "alphat", "nut"}
    assert all("nonuniform" not in of.strip(text) and "internalField uniform" in of.strip(text)
               for text in initial.values()), "Cold setup must be uniform before remeshing"
    nr, split = LEVELS[level]
    xy, cells, walls = prop.annulus(prop.RI, prop.RO, nr, split)
    job.update(of.mesh(root, xy, cells, walls))
    job.update(radial_intervals=nr, angular_intervals=144 * split)
    with np.load(root / "mesh.npz", allow_pickle=False) as data:
        job["initial_mass_kg_per_m"] = float(np.dot(
            data["cell_area"], np.full(job["cells"], medium["initial_pressure_Pa"] /
                                     (prop.R * job["conditions"]["Tmean_K"]))))
    assert initial == {p.name: p.read_text() for p in (root / "0").iterdir() if p.is_file()}
    verify_job(job, medium, level)
    verify_mesh(root, job, level)
    gs.dump(root / "job.json", job)
    return job


def eligible(stage):
    return bool(stage is not None and stage["end_freefall"] >= MIN_STEADY and
                stage["checks"]["accepted"] and stage["native_wall_gradient"]["passed"])


def confirmation(previous, current, area, previous_fields, current_fields, job):
    result = dict(eligible=eligible(current), confirmed=False,
                  relative_flux_change=None, temperature_change_relative=None,
                  velocity_change_relative=None)
    if not result["eligible"] or not eligible(previous):
        return result
    assert math.isclose(current["end_freefall"] - previous["end_freefall"], STAGE, abs_tol=1e-6)
    for fields in (previous_fields, current_fields):
        for key, shape in (("T_K", area.shape), ("p_Pa", area.shape), ("U_m_s", (len(area), 3))):
            assert fields[key].shape == shape and np.all(np.isfinite(fields[key]))
    a, b = previous["snapshots"][-1], current["snapshots"][-1]
    flux = {key: abs(a[key] / b[key] - 1) for key in FLUX_KEYS}
    temp = float(np.max(np.abs(current_fields["T_K"] - previous_fields["T_K"]))) / job["conditions"]["delta_T_K"]
    velocity = restart.norm(area, current_fields["U_m_s"] - previous_fields["U_m_s"]) / max(
        restart.norm(area, current_fields["U_m_s"]), 1e-4 * job["conditions"]["freefall_m_s"])
    result.update(relative_flux_change=flux, temperature_change_relative=temp,
                  velocity_change_relative=velocity,
                  confirmed=bool(max(flux.values()) < .0005 and temp < .005 and velocity < .02))
    return result


def implementation_hashes():
    modules = (Path(__file__), Path(gs.__file__), Path(of.__file__), Path(grid.__file__),
               Path(prop.__file__), Path(restart.__file__), Path(temporal.__file__),
               Path(prop.topo.__file__), Path(prop.diag.__file__), Path(prop.kg.__file__),
               Path(temporal.timecheck.__file__), Path(temporal.pressure.__file__))
    return {p.name: temporal.file_hash(p) for p in modules}


def checkpoint_manifest(root):
    files = list(root.rglob("*"))
    assert not any(p.is_symlink() for p in files), "Symlinks are not valid solver checkpoints"
    return {p.relative_to(root).as_posix(): temporal.file_hash(p) for p in sorted(files)
            if p.is_file() and p != root / "checkpoint.json"}


def replay_snapshots(saved, computed):
    assert len(saved) == len(computed) == 3
    for a, b in zip(saved, computed):
        assert a.keys() == b.keys()
        for key in a:
            assert math.isclose(a[key], b[key], rel_tol=1e-9, abs_tol=1e-10), f"Snapshot replay: {key}"


def replay_diagnostics(saved, computed):
    assert saved.keys() == computed.keys()
    for key in saved:
        if isinstance(saved[key], bool) or isinstance(computed[key], bool):
            assert type(saved[key]) is type(computed[key]) and saved[key] == computed[key], key
        else:
            assert math.isclose(saved[key], computed[key], rel_tol=1e-9, abs_tol=1e-12), key


def validate_result(result, baseline):
    assert result["schema"] == SCHEMA
    level = result["level"]
    assert level in ("coarse", "fine")
    assert result["source_run_id"] == SOURCE_RUN and result["source_commit_sha"] == SOURCE_SHA
    assert result["baseline_result_sha256"] == BASELINE_SHA256
    assert result["implementation_sha256"] == implementation_hashes(), "Checkpoint code differs"
    verify_job(result["job"], baseline["branches"]["normal"]["job"], level)
    stages = result["stages"]
    assert stages and len(stages) <= MAX_END // STAGE
    for index, stage in enumerate(stages, 1):
        assert stage["end_freefall"] == index * STAGE
        assert len(stage["snapshots"]) == 3
        assert math.isclose(stage["snapshots"][-1]["time_freefall"], index * STAGE, abs_tol=1e-6)
        unit = prop.L / result["job"]["conditions"]["freefall_m_s"]
        steps = stage["actual_steps"]
        assert math.isclose(steps["end_time"] / unit, stage["end_freefall"], abs_tol=1e-6)
        assert math.isclose(steps["window"], temporal.WINDOW * unit, rel_tol=1e-12)
        assert steps["window_freefall"] == temporal.WINDOW and steps["samples"] >= 10
        assert all(math.isfinite(steps[key]) and steps[key] > 0 for key in ("median_dt", "min_dt", "max_dt"))
        assert steps["min_dt"] <= steps["median_dt"] <= steps["max_dt"]
        assert math.isclose(steps["median_dt_freefall"], steps["median_dt"] / unit, rel_tol=1e-12)
        c = stage["confirmation"]
        assert c["eligible"] == eligible(stage)
        if c["confirmed"]:
            assert index >= 2 and eligible(stages[index - 2]) and eligible(stage)
            a, b = stages[index - 2]["snapshots"][-1], stage["snapshots"][-1]
            flux = {key: abs(a[key] / b[key] - 1) for key in FLUX_KEYS}
            replay_diagnostics(c["relative_flux_change"], flux)
            assert max(flux.values()) < .0005
            assert c["temperature_change_relative"] < .005 and c["velocity_change_relative"] < .02
            assert index == len(stages), "A confirmed grid should not be advanced again"
    last = stages[-1]
    assert result["end_freefall"] == last["end_freefall"]
    for key in ("snapshots", "checks", "native_wall_gradient", "actual_steps", "confirmation"):
        assert result[key] == last[key]
    assert type(result["complete"]) is bool
    assert result["complete"] == last["confirmation"]["confirmed"]
    if result["complete"]:
        assert len(stages) >= 2 and eligible(stages[-2]) and eligible(last)
        c = last["confirmation"]
        assert c["eligible"] and max(c["relative_flux_change"].values()) < .0005
        assert c["temperature_change_relative"] < .005 and c["velocity_change_relative"] < .02
    expected = "converged" if result["complete"] else "unresolved" if result["end_freefall"] == MAX_END else "running"
    assert result["state"] == expected


def validate_checkpoint(root, level, baseline):
    checkpoint = gs.read(root / "checkpoint.json")
    assert checkpoint["schema"] == CHECKPOINT_SCHEMA
    assert checkpoint["manifest"] == checkpoint_manifest(root), "Checkpoint file digest mismatch"
    result = checkpoint["result"]
    validate_result(result, baseline)
    assert result["level"] == level and gs.read(root / "job.json") == result["job"]
    verify_mesh(root, result["job"], level)
    hist, checks, temp, velocity, absolute_pressure = prop.assess_physical(root, result["job"])
    replay_snapshots(result["snapshots"], hist)
    replay_diagnostics(result["checks"], checks)
    replay_diagnostics(result["actual_steps"], temporal.actual_steps(root, result["job"], result["end_freefall"]))
    with np.load(root / "checkpoint-field.npz", allow_pickle=False) as fields:
        for key, values in (("T_K", temp), ("U_m_s", velocity), ("p_Pa", absolute_pressure)):
            np.testing.assert_array_equal(fields[key], values)
    return checkpoint


def stage_report(result):
    h = result["snapshots"][-1]
    return "\n".join([
        f"# Dimensional KG {result['level']} grid: t*={result['end_freefall']:g}", "",
        f"State: **{result['state']}**; confirmed stationary: {result['complete']}.",
        f"Cells: {result['job']['cells']}; fixed cold pressure: {result['job']['initial_pressure_Pa']:.12g} Pa; "
        f"initial mass: {result['job']['initial_mass_kg_per_m']:.12g} kg/m.", "",
        "| Quantity | Value |", "|---|---:|",
        *[f"| {key} | {h[key]:.12g} |" for key in (*FLUX_KEYS, "mean_pressure_Pa", "mass_kg_per_m",
                                                 "mass_relative_error", "Ra_based_on_mean_pressure")], "",
        f"Last-window stationary screen: {result['checks']['accepted']}; "
        f"native wall-gradient agreement: {result['native_wall_gradient']['passed']}.",
        f"Actual median dt*: {result['actual_steps']['median_dt_freefall']:.10g}; "
        f"samples in the last 20 t*: {result['actual_steps']['samples']}.",
        "Stationarity requires t* >= 120 and two consecutive windows plus direct flux/T/U agreement, 30 t* apart.",
        "An execution pass records a valid checkpoint; it does not imply experimental or grid convergence.",
        "The retained medium time-step check does not establish fine-grid temporal accuracy.", ""])


def run_stage(level, end, baseline_path, metadata, root, out):
    assert os.environ.get("IPB_OPENFOAM_VERSION") == "2512"
    assert platform.python_version_tuple()[:2] == ("3", "12")
    assert np.__version__ == "2.2.6" and scipy.__version__ == "1.15.3"
    assert level in ("coarse", "fine") and end in range(STAGE, MAX_END + 1, STAGE)
    baseline = validate_baseline(baseline_path, metadata)
    out.mkdir(parents=True, exist_ok=False)
    stages, previous, previous_fields, parent_digest = [], None, None, None
    if root.exists():
        checkpoint = validate_checkpoint(root, level, baseline)
        old = checkpoint["result"]
        assert not old["complete"], "Converged grid does not need another cold-study stage"
        assert end == old["end_freefall"] + STAGE, "Only the next checkpoint interval is permitted"
        job, stages = old["job"], copy.deepcopy(old["stages"])
        previous = stages[-1]
        with np.load(root / "checkpoint-field.npz", allow_pickle=False) as data:
            previous_fields = {key: data[key].copy() for key in data.files}
        parent_digest = temporal.file_hash(root / "checkpoint.json")
        # Earlier artifacts retain their complete logs; the stage history retains
        # their hashes and measured statistics. Keep only this stage's solve log.
        for path in root.glob("solve-*.log"):
            path.unlink()
    else:
        assert end == STAGE, "Cold grid must start with the first bounded stage"
        job = setup(root, level, baseline)
    mesh_log = of.command(root, ["checkMesh"], "checkMesh.log")
    assert "Mesh OK." in mesh_log and "Failed" not in mesh_log
    area = verify_mesh(root, job, level)
    anchor = restart.control(root, job, end)
    assert (anchor is None) == (end == STAGE)
    log_path = root / f"solve-{end}.log"
    of.command(root, [prop.SOLVER], log_path.name)
    hist, checks, temp, velocity, absolute_pressure = prop.assess_physical(root, job)
    assert math.isclose(hist[-1]["time_freefall"], end, abs_tol=1e-6)
    native = prop.native_physical(root, job, hist[-1])
    assert native["passed"], "Native wall-gradient control failed"
    steps = temporal.actual_steps(root, job, end)
    fields = dict(T_K=temp, U_m_s=velocity, p_Pa=absolute_pressure)
    current = dict(end_freefall=end, snapshots=hist, checks=checks,
                   native_wall_gradient=native, actual_steps=steps, pressure_anchor=anchor,
                   solver_log_sha256=temporal.file_hash(log_path),
                   previous_checkpoint_sha256=parent_digest)
    current["confirmation"] = confirmation(previous, current, area, previous_fields, fields, job)
    stages.append(current)
    complete = current["confirmation"]["confirmed"]
    result = dict(schema=SCHEMA, level=level, polygon_chords=144, end_freefall=end,
                  source_run_id=SOURCE_RUN, source_commit_sha=SOURCE_SHA,
                  baseline_result_sha256=BASELINE_SHA256, implementation_sha256=implementation_hashes(),
                  job=job, stages=stages, complete=complete,
                  state="converged" if complete else "unresolved" if end == MAX_END else "running",
                  fine_temporal_check_included=False)
    result.update({key: current[key] for key in ("snapshots", "checks", "native_wall_gradient", "actual_steps", "confirmation")})
    validate_result(result, baseline)
    np.savez_compressed(root / "checkpoint-field.npz", **fields)
    checkpoint = dict(schema=CHECKPOINT_SCHEMA, result=result, manifest=checkpoint_manifest(root))
    # An interrupted/mutated case cannot match the preceding checkpoint hashes.
    gs.dump(root / "checkpoint.json", checkpoint)
    gs.dump(out / "result.json", result)
    np.savez_compressed(out / "field.npz", **fields)
    report = stage_report(result)
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print(report, flush=True)
    return result


def excursions(snapshots, final):
    return {key: max(abs(h[key] - final[key]) for h in snapshots) for key in FLUX_KEYS}


def compare_grids(baseline, levels):
    assert set(levels) <= {"coarse", "fine"}
    for level, result in levels.items():
        assert result["level"] == level
        validate_result(result, baseline)
    medium = baseline["branches"]["normal"]
    rows = {"medium": dict(cells=medium["job"]["cells"], complete=True,
                           snapshot=medium["snapshots"][-1], actual_steps=medium["actual_steps"],
                           excursions=excursions(baseline["source"]["snapshots"] + medium["snapshots"],
                                                 medium["snapshots"][-1]))}
    for level, result in levels.items():
        history = [h for stage in result["stages"][-2:] for h in stage["snapshots"]]
        rows[level] = dict(cells=result["job"]["cells"], complete=result["complete"],
                           snapshot=result["snapshots"][-1], actual_steps=result["actual_steps"],
                           excursions=excursions(history, result["snapshots"][-1]))
    reference = medium["job"]["conditions"]["reference"]["keq"]
    for row in rows.values():
        row["reference_error"] = abs(row["snapshot"]["keq_mean"] / reference - 1)
        row["Ra_relative_error"] = abs(row["snapshot"]["Ra_based_on_mean_pressure"] / temporal.pressure.TARGET_RA - 1)
    ready = len(rows) == 3 and all(row["complete"] for row in rows.values())
    result = dict(schema="ipb-kg-dimensional-grid-summary-v1", source_run_id=SOURCE_RUN,
                  baseline_result_sha256=BASELINE_SHA256, rows=rows, all_grids_confirmed=ready,
                  richardson={}, spatial_screen_passed=False, reference_screen_passed=False,
                  Ra_matched=False, threshold_guard_passed=False,
                  medium_temporal_check_passed=baseline["comparison"]["stationary_time_check_passed"],
                  fine_temporal_check_passed=False, full_validation_passed=False,
                  tolerances=dict(experiment=prop.kg.EXPERIMENT_TOL, mesh=prop.kg.MESH_TOL,
                                  gci_fine=.03, Ra=temporal.pressure.RA_TOL))
    if not ready:
        result["reason"] = "All three grids need confirmed numerical stationarity before spatial acceptance"
        return result
    ordered = [rows[level] for level in LEVELS]
    estimates = {key: grid.richardson(*(row["snapshot"][key] for row in ordered),
                                    drift=tuple(row["excursions"][key] for row in ordered))
                 for key in FLUX_KEYS}
    result["richardson"] = estimates
    spatial = all(e["credible"] and e["last_relative_change"] < prop.kg.MESH_TOL and
                  e["gci_fine_relative"] < .03 for e in estimates.values())
    mean = estimates["keq_mean"]
    fine = rows["fine"]["snapshot"]["keq_mean"]
    fine_error = rows["fine"]["reference_error"]
    extrap_error = abs(mean["extrapolated"] / reference - 1) if mean["credible"] else None
    margin = (prop.kg.EXPERIMENT_TOL - fine_error) * reference
    observed_spatial = abs(fine - rows["medium"]["snapshot"]["keq_mean"])
    observed_temporal = abs(baseline["branches"]["refined"]["snapshots"][-1]["keq_mean"] -
                            medium["snapshots"][-1]["keq_mean"])
    stationary = rows["fine"]["excursions"]["keq_mean"]
    gci = mean["gci_fine_relative"] * abs(fine) if mean["credible"] else None
    # The medium temporal shift is only a diagnostic, not a bound for the fine
    # grid. Consequently even a passing conditional guard cannot validate it.
    guard = bool(spatial and margin > observed_spatial + observed_temporal + stationary and
                 margin > gci + observed_temporal + stationary)
    result.update(spatial_screen_passed=bool(spatial),
                  reference_screen_passed=bool(fine_error < prop.kg.EXPERIMENT_TOL and
                                              extrap_error is not None and extrap_error < prop.kg.EXPERIMENT_TOL),
                  Ra_matched=all(row["Ra_relative_error"] < temporal.pressure.RA_TOL for row in ordered),
                  fine_reference_error=fine_error, extrapolated_reference_error=extrap_error,
                  fine_threshold_margin_keq=margin, observed_spatial_mean_shift_keq=observed_spatial,
                  observed_medium_temporal_mean_shift_keq=observed_temporal,
                  fine_stationary_mean_excursion_keq=stationary, conditional_gci_keq=gci,
                  threshold_guard_passed=guard,
                  cross_grid_final_mass_relative_spread=(max(r["snapshot"]["mass_kg_per_m"] for r in ordered) -
                                                        min(r["snapshot"]["mass_kg_per_m"] for r in ordered)) /
                                                        medium["job"]["initial_mass_kg_per_m"],
                  reason="Spatial diagnostic complete; fine-grid actual-step refinement remains untested")
    return result


def summary_report(result):
    lines = ["# Dimensional KG spatial refinement", "",
             "Fixed 144-chord polygon, graded nested meshes, identical cold pressure, temperature and gas mass.",
             f"Medium normal branch: run {SOURCE_RUN}, commit {SOURCE_SHA}.", "",
             "| Grid | Cells | t* | keq/k | Reference error % | Mean p Pa | Ra | Mass error | Confirmed |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for level in LEVELS:
        row = result["rows"].get(level)
        if row is None:
            lines.append(f"| {level} | — | — | — | — | — | — | — | missing |")
            continue
        h = row["snapshot"]
        lines.append(f"| {level} | {row['cells']} | {h['time_freefall']:.6g} | {h['keq_mean']:.10g} | "
                     f"{100*row['reference_error']:.7g} | {h['mean_pressure_Pa']:.10g} | "
                     f"{h['Ra_based_on_mean_pressure']:.8g} | {h['mass_relative_error']:.4g} | {row['complete']} |")
    lines += ["", result["reason"], "",
              f"All grids confirmed: {result['all_grids_confirmed']}; spatial screen: {result['spatial_screen_passed']}; "
              f"fine/extrapolated reference screen: {result['reference_screen_passed']}."]
    if result["richardson"]:
        lines += ["", "| Quantity | Medium/fine change % | Order | Fine GCI % | Credible | Reason |",
                  "|---|---:|---:|---:|---|---|"]
        for key, e in result["richardson"].items():
            p = "—" if e["observed_order"] is None else f"{e['observed_order']:.7g}"
            gci = "—" if e["gci_fine_relative"] is None else f"{100*e['gci_fine_relative']:.7g}"
            lines.append(f"| {key} | {100*e['last_relative_change']:.7g} | {p} | {gci} | {e['credible']} | {e['reason']} |")
        lines += ["", f"Fine distance to the original 5% threshold: {result['fine_threshold_margin_keq']:.9g} keq/k.",
                  f"Observed spatial mean shift: {result['observed_spatial_mean_shift_keq']:.9g}; "
                  f"medium temporal shift: {result['observed_medium_temporal_mean_shift_keq']:.9g}; "
                  f"fine stationary excursion: {result['fine_stationary_mean_excursion_keq']:.9g}.",
                  f"Conditional threshold guard: {result['threshold_guard_passed']}; "
                  f"cross-grid final mass spread: {result['cross_grid_final_mass_relative_spread']:.9g}."]
    failed = [name for name, job in result.get("upstream_jobs", {}).items() if job.get("result") in ("failure", "cancelled")]
    if failed:
        lines += ["", "Failed/cancelled execution jobs: " + ", ".join(failed) + "."]
    lines += ["", "Experimental tolerance remains 5%; spatial change/GCI screens remain 3%. "
              "Coarse experimental agreement is not required for a spatial convergence estimate.",
              "The medium temporal shift and conditional GCI are diagnostics, not statistical bounds or a fine-grid temporal test.",
              "Fine-grid actual-step refinement, experimental pressure certainty, IPB operating-Ra and FEMM coupling are outside this evidence.",
              f"Full spatial/temporal validation: {result['full_validation_passed']}.", ""]
    return "\n".join(lines)


def summarize(baseline_path, root, out, upstream=None):
    baseline = validate_baseline(baseline_path)
    levels = {}
    for path in sorted(root.rglob("result.json")):
        result = gs.read(path)
        validate_result(result, baseline)
        level = result["level"]
        if level not in levels or result["end_freefall"] > levels[level]["end_freefall"]:
            levels[level] = result
        elif result["end_freefall"] == levels[level]["end_freefall"]:
            assert result == levels[level], "Conflicting results for one grid endpoint"
    result = compare_grids(baseline, levels)
    result["upstream_jobs"] = gs.read(upstream) if upstream is not None else {}
    result["selected_stages"] = {level: dict(end_freefall=r["end_freefall"], state=r["state"],
                                            complete=r["complete"]) for level, r in levels.items()}
    out.mkdir(parents=True, exist_ok=False)
    gs.dump(out / "result.json", result)
    report = summary_report(result)
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print(report, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "run-stage", "summarize"):
        sub = subs.add_parser(command)
        sub.add_argument("--baseline", type=Path, required=True)
        if command != "summarize":
            sub.add_argument("--metadata", type=Path, required=True)
        if command != "validate":
            sub.add_argument("--root", type=Path, required=True)
            sub.add_argument("--out", type=Path, required=True)
        if command == "run-stage":
            sub.add_argument("--level", choices=("coarse", "fine"), required=True)
            sub.add_argument("--end", type=int, required=True)
        if command == "summarize":
            sub.add_argument("--upstream", type=Path)
    args = parser.parse_args()
    if args.command == "validate":
        validate_baseline(args.baseline, args.metadata)
        print("Verified immutable medium-grid stationary time-control report", flush=True)
    elif args.command == "summarize":
        summarize(args.baseline, args.root, args.out, args.upstream)
    else:
        try:
            run_stage(args.level, args.end, args.baseline, args.metadata, args.root, args.out)
        except Exception as exc:
            args.out.mkdir(parents=True, exist_ok=True)
            gs.dump(args.out / "failure.json", dict(error=type(exc).__name__, message=str(exc),
                    level=args.level, requested_end_freefall=args.end, checkpoint_validated=False))
            raise


if __name__ == "__main__":
    main()
