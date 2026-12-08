#!/usr/bin/env python3
"""Actual-step sensitivity of the pressure-matched stationary KG solution.

Both branches restart from exactly the same saved fields and gas mass.
This tests a stationary solution, not the accuracy of a transient trajectory.
No mesh, constitutive property, pressure target or experimental tolerance is fit.
"""
import argparse
import hashlib
import math
import os
from pathlib import Path
import re

import numpy as np
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_grid_study as grid
import openfoam_kg_pressure_sensitivity as pressure
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_time_check as timecheck

SOURCE_RUN = 48114650856
SOURCE_SHA = "25dd17253e3aee613c705402a2ed62ea91567788"
REPOSITORY = "trashchenkov/ipb-studio"
CASE = "air-95600-variable"
BRANCHES = {"normal": (.25, .05), "refined": (.125, .025)}
EXTENSIONS = (60., 120., 180.)
WINDOW = 20.
BASELINE_FLUX_TOL = .0005  # Existing stationary wall/mean drift criterion.
STEP_RATIO_TOL = .8
FLUX_KEYS = ("keq_hot", "keq_cold", "keq_mean")


def validate_metadata(meta):
    grid.verify_run(meta, SOURCE_RUN, SOURCE_SHA,
                    "IPB KG mean-pressure sensitivity", REPOSITORY)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def case_hashes(root, folder):
    """All copied solver inputs, including every saved field and uniform/time."""
    files = [root / "job.json", root / "mesh.npz"]
    for directory in (root / "constant", root / "system", folder):
        files.extend(p for p in directory.rglob("*") if p.is_file())
    return {p.relative_to(root).as_posix(): file_hash(p) for p in sorted(files)}


def actual_steps(root, job, end_star):
    unit = prop.L / job["conditions"]["freefall_m_s"]
    result = timecheck.read_steps(root, window=WINDOW * unit)
    assert math.isclose(result["end_time"] / unit, end_star, abs_tol=1e-6), "Step-log endpoint mismatch"
    # Logs of each new branch must cover the entire comparison window.
    first = math.inf
    for path in root.glob("solve-*.log"):
        pending_dt = None
        with path.open(errors="replace") as stream:
            for line in stream:
                step = re.fullmatch(r"\s*deltaT\s*=\s*([0-9.eE+-]+)\s*", line)
                if step:
                    pending_dt = float(step[1])
                    continue
                match = re.fullmatch(r"\s*Time\s*=\s*([0-9.eE+-]+)\s*", line)
                if match and pending_dt is not None:
                    first = min(first, float(match[1]))
                    pending_dt = None
    assert first <= (end_star - WINDOW) * unit, "Incomplete actual-step window"
    return dict(result, window_freefall=WINDOW,
                median_dt_freefall=result["median_dt"] / unit)


def validate_source(raw, baseline, metadata):
    validate_metadata(gs.read(metadata))
    source = gs.read(baseline / "result.json")
    job = source["job"]
    assert source["schema"] == "ipb-kg-pressure-sensitivity-v1"
    assert source["source_run"] == pressure.SOURCE_RUN
    assert gs.read(raw / "job.json") == job
    assert (job["case"], job["solver"], job["openfoam_version"], job["transport"]) == (
        CASE, prop.SOLVER, "2512", "sutherland")
    assert job["conditions"] == prop.conditions("air-95600")
    assert (job["radial_intervals"], job["angular_intervals"], job["cells"],
            job["radial_grading_beta"]) == (24, 288, 6912, 1.5)
    expected_pressure = pressure.pressure_for_target(
        prop.P0, source["baseline"]["Ra_based_on_mean_pressure"])
    assert math.isclose(job["initial_pressure_Pa"], expected_pressure, rel_tol=1e-12)
    assert source["target_Ra"] == pressure.TARGET_RA and source["Ra_tolerance"] == pressure.RA_TOL
    assert source["comparison_tolerance"] == prop.kg.EXPERIMENT_TOL
    assert source["checks"]["accepted"] and source["native_wall_gradient"]["passed"]
    hist, checks, temp, velocity, absolute_pressure = prop.assess_physical(raw, job)
    assert checks["accepted"], "Source stationary checks failed on replay"
    assert math.isclose(hist[-1]["time_freefall"], 480., abs_tol=1e-6)
    assert len(hist) == len(source["snapshots"]) == 3
    for computed, saved in zip(hist, source["snapshots"]):
        assert computed.keys() == saved.keys()
        for key in computed:
            assert math.isclose(computed[key], saved[key], rel_tol=1e-8, abs_tol=1e-9), key
    with np.load(baseline / "field.npz", allow_pickle=False) as data:
        for key, values in (("T_K", temp), ("U_m_s", velocity), ("p_Pa", absolute_pressure)):
            np.testing.assert_array_equal(values, data[key], err_msg=key)
    xy, cells, _ = prop.annulus(prop.RI, prop.RO, 24, 2)
    with np.load(raw / "mesh.npz", allow_pickle=False) as mesh:
        np.testing.assert_allclose(mesh["xy"], xy, rtol=0, atol=1e-15)
        np.testing.assert_array_equal(mesh["tri"], cells)
    last = hist[-1]
    error = abs(last["keq_mean"] / job["conditions"]["reference"]["keq"] - 1)
    assert math.isclose(error, source["comparison_error"], rel_tol=1e-9)
    assert source["comparison_passed"] and source["Ra_matched"]
    assert error < prop.kg.EXPERIMENT_TOL
    assert abs(last["Ra_based_on_mean_pressure"] / pressure.TARGET_RA - 1) < pressure.RA_TOL
    for wall in ("hot", "cold"):
        assert abs(source["native_wall_gradient"]["flux_W_per_m"][wall] /
                   last[wall + "_W_per_m"] - 1) < 1e-5
    steps = actual_steps(raw, job, 480.)
    folder = of.time_dirs(raw)[-1][1]
    return source, folder, steps


def branch_control(root, job, end_star, name):
    anchor = restart.control(root, job, end_star)
    assert anchor is not None, "Stationary control must restart from saved positive time"
    co, dt_star = BRANCHES[name]
    unit = prop.L / job["conditions"]["freefall_m_s"]
    path = root / "system/controlDict"
    text = path.read_text()
    for key, value in (("maxCo", co), ("maxDeltaT", dt_star * unit)):
        text, count = re.subn(r"(?m)^(\s*" + key + r"\s+)[^;]+;",
                             lambda m: m[1] + format(value, ".17g") + ";", text)
        assert count == 1, key
    of.put(path, text)
    return anchor


def field_reproduction(area, reference, continued, delta_T):
    """Stationary continuation at different times, on exactly the same mesh."""
    area = np.asarray(area, dtype=float)
    assert area.ndim == 1 and np.all(np.isfinite(area)) and np.all(area > 0)
    assert math.isfinite(delta_T) and delta_T > 0
    for key, shape in (("T_K", area.shape), ("p_Pa", area.shape), ("U_m_s", (len(area), 3))):
        assert reference[key].shape == continued[key].shape == shape
        assert np.all(np.isfinite(reference[key])) and np.all(np.isfinite(continued[key]))
    velocity = restart.norm(area, continued["U_m_s"] - reference["U_m_s"]) / max(
        restart.norm(area, reference["U_m_s"]), 1e-12)
    temperature = restart.norm(area, continued["T_K"] - reference["T_K"]) / delta_T
    absolute_pressure = restart.norm(area, continued["p_Pa"] - reference["p_Pa"]) / max(
        restart.norm(area, reference["p_Pa"]), 1.)
    return dict(relative_velocity_L2=velocity, temperature_RMS_over_deltaT=temperature,
                relative_pressure_L2=absolute_pressure,
                passed=velocity < restart.U_TOL and temperature < restart.T_TOL and
                absolute_pressure < restart.P_TOL)


def compare(source, branches):
    assert set(branches) == set(BRANCHES)
    job = source["job"]
    base = source["snapshots"][-1]
    normal, refined = (branches[name] for name in BRANCHES)
    endpoints = []
    numerical = True
    for name, branch in branches.items():
        assert branch["job"] == job, "Physical input changed"
        assert tuple(branch["time_limits"]) == BRANCHES[name]
        end = branch["snapshots"][-1]["time_freefall"]
        assert end >= base["time_freefall"] + EXTENSIONS[0] - 1e-6
        endpoints.append(end)
        steps = branch["actual_steps"]
        unit = prop.L / job["conditions"]["freefall_m_s"]
        assert math.isclose(steps["end_time"] / unit, end, abs_tol=1e-6)
        assert math.isclose(steps["window"], WINDOW * unit, rel_tol=1e-12)
        assert steps["samples"] >= 10 and math.isfinite(steps["median_dt"]) and steps["median_dt"] > 0
        numerical &= branch["checks"]["accepted"] and branch["native_wall_gradient"]["passed"]
    assert math.isclose(*endpoints, abs_tol=1e-6), "Branches end at different physical times"
    a, b = normal["snapshots"][-1], refined["snapshots"][-1]
    baseline_change = {key: abs(a[key] / base[key] - 1) for key in FLUX_KEYS}
    flux_change = {key: abs(b[key] / a[key] - 1) for key in FLUX_KEYS}
    pressure_change = abs(a["mean_pressure_Pa"] / base["mean_pressure_Pa"] - 1)
    mass_change = abs(a["mass_kg_per_m"] / base["mass_kg_per_m"] - 1)
    reproduced = (max(baseline_change.values()) < BASELINE_FLUX_TOL and
                  pressure_change < restart.P_TOL and mass_change < .001 and
                  normal["source_field_reproduction"]["passed"])
    step_ratio = refined["actual_steps"]["median_dt"] / normal["actual_steps"]["median_dt"]
    time_pass = bool(numerical and reproduced and step_ratio <= STEP_RATIO_TOL and
                     max(flux_change.values()) < prop.kg.TIME_TOL)
    reference = job["conditions"]["reference"]["keq"]
    errors = {name: abs(h["keq_mean"] / reference - 1)
              for name, h in (("source", base), ("normal", a), ("refined", b))}
    ra_errors = {name: abs(h["Ra_based_on_mean_pressure"] / pressure.TARGET_RA - 1)
                 for name, h in (("source", base), ("normal", a), ("refined", b))}
    reference_pass = all(x < prop.kg.EXPERIMENT_TOL for x in errors.values())
    ra_pass = all(x < pressure.RA_TOL for x in ra_errors.values())
    # Report the small distance to the predeclared experimental threshold.
    # Observed changes are diagnostics, not a discretization-error bound.
    margin = (prop.kg.EXPERIMENT_TOL - errors["source"]) * reference
    shift = max(abs(h["keq_mean"] - base["keq_mean"]) for h in (a, b))
    excursion = max(abs(h["keq_mean"] - branch["snapshots"][-1]["keq_mean"])
                    for branch in branches.values() for h in branch["snapshots"])
    guard = bool(reference_pass and margin > shift + excursion)
    return dict(normal_to_source_relative_flux=baseline_change,
                normal_to_source_relative_pressure=pressure_change,
                normal_to_source_relative_mass=mass_change,
                source_reproduced=reproduced, refined_to_normal_relative_flux=flux_change,
                median_step_ratio=step_ratio, actual_step_reduced=step_ratio <= STEP_RATIO_TOL,
                temporal_screen_passed=time_pass, reference_errors=errors,
                reference_screen_passed=reference_pass, Ra_relative_errors=ra_errors, Ra_matched=ra_pass,
                source_threshold_margin_keq=margin,
                source_threshold_margin_relative_to_keq=margin / base["keq_mean"],
                maximum_mean_shift_from_source_keq=shift,
                maximum_stationary_mean_excursion_keq=excursion,
                observed_threshold_guard_passed=guard,
                stationary_time_check_passed=bool(time_pass and reference_pass and ra_pass and guard))


def report_text(result):
    c = result["comparison"]
    fields = result["branches"]["normal"]["source_field_reproduction"]
    rows = [("source", result["source"], result["source_actual_steps"])]
    rows += [(name, branch, branch["actual_steps"]) for name, branch in result["branches"].items()]
    lines = ["# KG pressure-matched stationary time-step sensitivity", "",
             f"Source run {SOURCE_RUN}, commit {SOURCE_SHA}; unchanged 6912-cell grid, gas mass and wall temperatures.",
             "Both branches start from the identical stationary state at t*=480. This is not transient-trajectory validation.", "",
             "| Branch | Final t* | Actual median dt* | keq/k | Error % | Mean p Pa | Mass error | Stationary |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for name, row, steps in rows:
        h = row["snapshots"][-1]
        lines.append(f"| {name} | {h['time_freefall']:.6g} | {steps['median_dt_freefall']:.9g} | "
                     f"{h['keq_mean']:.10g} | {100*c['reference_errors'][name]:.7g} | "
                     f"{h['mean_pressure_Pa']:.10g} | {h['mass_relative_error']:.5g} | {row['checks']['accepted']} |")
    lines += ["", f"Actual median step ratio: {c['median_step_ratio']:.9g}; required <= {STEP_RATIO_TOL}.",
              f"Normal/source maximum wall or mean change: {100*max(c['normal_to_source_relative_flux'].values()):.7g}% "
              f"(limit {100*BASELINE_FLUX_TOL}%); source reproduced: {c['source_reproduced']}.",
              f"Normal/source stationary fields: relative velocity L2 {fields['relative_velocity_L2']:.7g}, "
              f"temperature RMS / deltaT {fields['temperature_RMS_over_deltaT']:.7g}, "
              f"relative pressure L2 {fields['relative_pressure_L2']:.7g}; pass: {fields['passed']}.",
              f"Refined/normal maximum wall or mean change: {100*max(c['refined_to_normal_relative_flux'].values()):.7g}% "
              f"(limit {100*prop.kg.TIME_TOL}%); temporal screen: {c['temporal_screen_passed']}.",
              f"Original experimental tolerance remains {100*prop.kg.EXPERIMENT_TOL}%; all comparisons pass: {c['reference_screen_passed']}.",
              f"Source distance to that threshold: {c['source_threshold_margin_keq']:.9g} in keq/k "
              f"({100*c['source_threshold_margin_relative_to_keq']:.7g}% of the source result).",
              f"Maximum mean shift: {c['maximum_mean_shift_from_source_keq']:.9g}; "
              f"within-window excursion: {c['maximum_stationary_mean_excursion_keq']:.9g}; observed threshold guard: {c['observed_threshold_guard_passed']}.",
              f"Stationary time-step check: {c['stationary_time_check_passed']}.", "",
              "Observed shifts are not uncertainty bounds. The dimensional model still requires its own spatial refinement.",
              "Diagnostic mass/pressure matching does not establish the experimental pressure. No IPB operating-Ra or coupled heat-transfer validation is implied."]
    return "\n".join(lines) + "\n"


def run(raw, baseline, metadata, root, out):
    assert os.environ.get("IPB_OPENFOAM_VERSION") == "2512"
    source, folder, source_steps = validate_source(raw, baseline, metadata)
    job = source["job"]
    original_hashes = case_hashes(raw, folder)
    root.mkdir(parents=True, exist_ok=False)
    out.mkdir(parents=True, exist_ok=False)
    branches = {}
    for name in BRANCHES:
        dest = root / name
        restart.copy_case(raw, folder, dest)
        assert case_hashes(dest, dest / folder.name) == original_hashes, "Restart copy changed input"
        mesh_log = of.command(dest, ["checkMesh"], "checkMesh.log")
        assert "Mesh OK." in mesh_log and "Failed" not in mesh_log
        branches[name] = dict(job=job, time_limits=list(BRANCHES[name]), pressure_anchors=[], stages=[])
    for extension in EXTENSIONS:
        end = source["snapshots"][-1]["time_freefall"] + extension
        for name, branch in branches.items():
            dest = root / name
            branch["pressure_anchors"].append(branch_control(dest, job, end, name))
            of.command(dest, [prop.SOLVER], f"solve-{end:g}.log")
            hist, checks, temp, velocity, absolute_pressure = prop.assess_physical(dest, job)
            assert math.isclose(hist[-1]["time_freefall"], end, abs_tol=1e-6)
            branch["stages"].append(dict(end_freefall=end, snapshots=hist, checks=checks))
            branch.update(snapshots=hist, checks=checks)
            gs.dump(dest / "stage-history.json", branch)
            np.savez_compressed(out / (name + "-field.npz"), T_K=temp, U_m_s=velocity, p_Pa=absolute_pressure)
            print(name, end, checks, flush=True)
        # Both branches always reach the same physical endpoint.
        if all(b["checks"]["accepted"] for b in branches.values()):
            break
    for name, branch in branches.items():
        dest = root / name
        branch["actual_steps"] = actual_steps(dest, job, end)
        branch["native_wall_gradient"] = prop.native_physical(dest, job, branch["snapshots"][-1])
    with np.load(raw / "mesh.npz", allow_pickle=False) as mesh, \
            np.load(baseline / "field.npz", allow_pickle=False) as initial, \
            np.load(out / "normal-field.npz", allow_pickle=False) as continued:
        branches["normal"]["source_field_reproduction"] = field_reproduction(
            mesh["cell_area"], initial, continued, job["conditions"]["delta_T_K"])
    assert case_hashes(raw, folder) == original_hashes, "Original archive was modified"
    result = dict(schema="ipb-kg-stationary-time-check-v1", source_run_id=SOURCE_RUN,
                  source_commit_sha=SOURCE_SHA, source_result_sha256=file_hash(baseline / "result.json"),
                  copied_input_sha256=original_hashes, source=source, source_actual_steps=source_steps,
                  branches=branches, comparison=compare(source, branches),
                  scope="stationary solution at the same grid and gas mass",
                  spatial_check_included=False, transient_accuracy_checked=False,
                  tolerances=dict(experiment=prop.kg.EXPERIMENT_TOL, time=prop.kg.TIME_TOL,
                                  baseline_flux=BASELINE_FLUX_TOL, median_step_ratio=STEP_RATIO_TOL))
    gs.dump(out / "result.json", result)
    report = report_text(result)
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print(report, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("raw", "baseline", "metadata", "root", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    run(args.raw, args.baseline, args.metadata, args.root, args.out)
