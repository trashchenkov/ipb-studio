"""Independent radial and angular refinements of the pinned KG annulus.

This diagnostic leaves the three-grid and fine-time implementations hash-stable.
Each restart is one interval. Replay uses only saved fields and solver logs.
"""
import argparse
import copy
import math
import os
from pathlib import Path
import platform
import shutil
import tempfile

import numpy as np
import scipy
import geometry_study as gs
import openfoam_gap_study as of
import openfoam_kg_dimensional_grid as grid
import openfoam_kg_fine_time as fine
import openfoam_kg_properties as prop
import openfoam_kg_restart_validation as restart
import openfoam_kg_stationary_time as temporal


LEVELS = {"radial": (48, 288), "angular": (24, 576)}
STAGE, MAX_END = grid.STAGE, grid.MAX_END
SCHEMA = "ipb-kg-directional-stage-v1"
CHECKPOINT_SCHEMA = "ipb-kg-directional-checkpoint-v1"
TOP = ("snapshots", "checks", "actual_steps", "native_wall_gradient", "confirmation")
BASELINE = fine.MEDIUM
if not __debug__:
    raise RuntimeError("KG verification requires Python assertions")


def implementation_hashes():
    return {**fine.implementation_hashes(), Path(__file__).name: temporal.file_hash(Path(__file__))}


def medium():
    return grid.validate_baseline(BASELINE)["branches"]["normal"]["job"]


def validate_job(job, level):
    nr, nt = LEVELS[level]
    ref = medium()
    assert job.keys() == ref.keys()
    for key in ref.keys() - grid.MESH_KEYS:
        assert job[key] == ref[key], f"Physical settings changed: {key}"
    internal = (2 * nr - 1) * nt
    assert (job["radial_intervals"], job["angular_intervals"], job["cells"],
            job["points_2d"], job["internal_faces"]) == (nr, nt, nr * nt, (nr + 1) * nt, internal)
    assert job["patches"] == {
        "hot": {"start": internal, "count": nt},
        "cold": {"start": internal + nt, "count": nt},
        "frontAndBack": {"start": internal + 2 * nt, "count": 2 * nr * nt},
    }
    assert job["depth_virtual_m"] == of.DEPTH == ref["depth_virtual_m"]
    for key in ("area_normalized", "initial_mass_kg_per_m"):
        assert math.isclose(job[key], ref[key], rel_tol=1e-12), key


def verify_mesh(root, job, level):
    validate_job(job, level)
    nr, nt = LEVELS[level]
    xy, cells, _ = prop.annulus(prop.RI, prop.RO, nr, nt // 144)
    with np.load(root / "mesh.npz", allow_pickle=False) as mesh:
        np.testing.assert_allclose(mesh["xy"], xy, rtol=0, atol=1e-15)
        np.testing.assert_array_equal(mesh["tri"], cells)
        area = mesh["cell_area"]
        assert area.shape == (nr * nt,) and np.all(area > 0)
        assert math.isclose(float(area.sum()), job["area_normalized"], rel_tol=1e-13)
        assert np.all(mesh["face_owner_normal_distance"] > 0)
        for name, row, radius in (("hot", 0, prop.RI), ("cold", nr - 1, prop.RO)):
            start = job["patches"][name]["start"]
            np.testing.assert_array_equal(mesh["owners"][start:start + nt], row * nt + np.arange(nt))
            face = 2 * radius * math.sin(math.pi / 144) * of.DEPTH * 144 / nt
            np.testing.assert_allclose(mesh["face_areas"][start:start + nt], face, rtol=1e-12, atol=0)
    return area


def setup(root, level):
    """Remesh the uniform cold start only. No field projection between grids."""
    assert level in LEVELS and not root.exists()
    assert os.environ.get("IPB_OPENFOAM_VERSION") == "2512"
    nr, nt = LEVELS[level]
    job = prop.physical_setup(root, temporal.CASE, initial_pressure_Pa=medium()["initial_pressure_Pa"])
    assert not of.time_dirs(root)
    initial = {p.name: p.read_bytes() for p in (root / "0").iterdir()}
    assert set(initial) == {"U", "T", "p", "p_rgh", "alphat", "nut"}
    assert all("internalField uniform" in of.strip(data.decode()) for data in initial.values())
    job.update(of.mesh(root, *prop.annulus(prop.RI, prop.RO, nr, nt // 144)))
    job.update(radial_intervals=nr, angular_intervals=nt)
    rho = job["initial_pressure_Pa"] / (prop.R * job["conditions"]["Tmean_K"])
    job["initial_mass_kg_per_m"] = job["area_normalized"] * rho
    assert initial == {p.name: p.read_bytes() for p in (root / "0").iterdir()}
    verify_mesh(root, job, level)
    gs.dump(root / "job.json", job)
    return job


def static_files(root):
    """Cold fields, material laws, boundary conditions and mesh never change."""
    files = [root / "mesh.npz", root / "job.json", root / "system/fvSchemes"]
    for directory in ("0", "constant"):
        files.extend(p for p in (root / directory).rglob("*") if p.is_file())
    return {p.relative_to(root).as_posix(): temporal.file_hash(p) for p in sorted(files)}


def state(result):
    last = result["stages"][-1]
    complete = last["confirmation"]["confirmed"]
    end = last["end_freefall"]
    result.update(end_freefall=end, complete=complete,
                  state="converged" if complete else "unresolved" if end == MAX_END else "running")
    result.update({key: last[key] for key in TOP})


def verify_parent(root, result, index, manifest):
    """Check the prefix, original fields, auxiliary restart data and log chain."""
    end = index * STAGE
    stage = result["stages"][index]
    if index == 0:
        assert stage["previous_checkpoint_sha256"] is None
        return
    history = root / "history"
    path = history / f"checkpoint-{end}.json"
    assert temporal.file_hash(path) == stage["previous_checkpoint_sha256"]
    parent = gs.read(path)
    assert parent["schema"] == CHECKPOINT_SCHEMA
    expected = dict(result, stages=result["stages"][:index])
    state(expected)
    assert parent["result"] == expected and not expected["complete"], "Changed or completed parent"
    replaced = {"system/controlDict", "system/fvSolution", "checkMesh.log",
                "native-gradient.log", "checkpoint-field.npz"}
    for key, digest in parent["manifest"].items():
        if key not in replaced:
            assert manifest[key] == digest, f"Parent data changed: {key}"
    assert manifest[f"history/field-{end}.npz"] == parent["manifest"]["checkpoint-field.npz"]


def replay_confirmation(saved, expected):
    assert saved.keys() == expected.keys()
    for key, value in expected.items():
        if isinstance(value, dict):
            grid.replay_diagnostics(saved[key], value)
        elif value is None or isinstance(value, bool):
            assert saved[key] is value, key
        else:
            assert math.isclose(saved[key], value, rel_tol=1e-9, abs_tol=1e-12), key


def control_text(job, end):
    with tempfile.TemporaryDirectory() as tmp:
        restart.control(Path(tmp), job, end, purge=0)
        return (Path(tmp) / "system/controlDict").read_text()


def replay(root):
    """Check the whole trajectory, including early windows and pressure references."""
    assert not root.is_symlink()
    checkpoint = gs.read(root / "checkpoint.json")
    assert checkpoint["schema"] == CHECKPOINT_SCHEMA
    manifest = grid.checkpoint_manifest(root)
    assert checkpoint["manifest"] == manifest, "Checkpoint file digest mismatch"
    result = checkpoint["result"]
    assert result["schema"] == SCHEMA and result["level"] in LEVELS
    assert result["implementation_sha256"] == implementation_hashes(), "Checkpoint code differs"
    assert result["baseline_result_sha256"] == grid.BASELINE_SHA256
    assert (result["source_run_id"], result["source_run_attempt"], result["source_commit_sha"]) == (
        grid.SOURCE_RUN, 1, grid.SOURCE_SHA)
    assert result["polygon_chords"] == 144
    assert result["cold_inputs_sha256"] == static_files(root), "Cold setup changed"
    job = result["job"]
    assert job == gs.read(root / "job.json")
    area = verify_mesh(root, job, result["level"])
    stages = result["stages"]
    assert 0 < len(stages) <= MAX_END // STAGE
    end = STAGE * len(stages)
    assert [s["end_freefall"] for s in stages] == list(range(STAGE, end + 1, STAGE))
    assert type(result["complete"]) is bool
    expected = dict(result)
    state(expected)
    assert result == expected, "Inconsistent final state"
    assert {p.name for p in root.glob("solve-*.log")} == {f"solve-{s['end_freefall']}.log" for s in stages}
    assert len(of.time_dirs(root)) == end // 10, "Missing or unexpected saved time"
    assert (root / "system/controlDict").read_text() == control_text(job, end)
    initial = result["initial_fvsolution"]
    reference = fine.pressure_value(initial)
    assert math.isclose(reference, job["initial_pressure_Pa"], rel_tol=1e-14)
    previous, prior_fields = None, None
    for index, stage in enumerate(stages):
        t = stage["end_freefall"]
        verify_parent(root, result, index, manifest)
        if index:
            fine.validate_anchor(root, result, stage, t - STAGE)
            assert stage["pressure_anchor"]["previous_reference_Pa"] == reference
            reference = stage["pressure_anchor"]["new_reference_Pa"]
        else:
            assert stage["pressure_anchor"] is None
        hist, checks, fields = fine.assess_at(root, job, t)
        grid.replay_snapshots(stage["snapshots"], hist)
        grid.replay_diagnostics(stage["checks"], checks)
        assert stage["solver_log_sha256"] == manifest[f"solve-{t}.log"]
        grid.replay_diagnostics(stage["actual_steps"], fine.actual_steps(root, job, t))
        native = fine.saved_native(root, job, hist[-1])
        fine.replay_native(stage["native_wall_gradient"], native)
        assert native["passed"]
        current = dict(end_freefall=t, snapshots=hist, checks=checks, native_wall_gradient=native)
        confirmed = grid.confirmation(previous, current, area, prior_fields, fields, job)
        replay_confirmation(stage["confirmation"], confirmed)
        assert not confirmed["confirmed"] or t == end, "Advanced beyond stationarity"
        field = "checkpoint-field.npz" if t == end else f"history/field-{t}.npz"
        fine.assert_fields_equal(fine.read_fields(root / field), fields)
        previous, prior_fields = current, fields
    fv = initial if len(stages) == 1 else fine.expected_fvsolution(initial, reference)
    assert (root / "system/fvSolution").read_text() == fv, "Pressure or solver configuration changed"
    return result


def advance(root, level, end, out):
    """Advance only one consecutive 30 t* block and retain its complete parent."""
    assert os.environ.get("IPB_OPENFOAM_VERSION") == "2512"
    assert platform.python_version_tuple()[:2] == ("3", "12")
    assert np.__version__ == "2.2.6" and scipy.__version__ == "1.15.3"
    assert level in LEVELS and type(end) is int and end in range(STAGE, MAX_END + 1, STAGE)
    assert not out.exists() and not root.is_symlink()
    assert not (out.resolve() == root.resolve() or root.resolve() in out.resolve().parents)
    parent, previous, prior_fields = None, None, None
    if root.exists():
        result = copy.deepcopy(replay(root))
        assert result["level"] == level and not result["complete"]
        assert end == result["end_freefall"] + STAGE, "Not the next stage"
        job = result["job"]
        previous = result["stages"][-1]
        prior_fields = fine.read_fields(root / "checkpoint-field.npz")
        parent = temporal.file_hash(root / "checkpoint.json")
        history = root / "history"
        history.mkdir(exist_ok=True)
        for name, source in ((f"checkpoint-{end - STAGE}.json", "checkpoint.json"),
                             (f"field-{end - STAGE}.npz", "checkpoint-field.npz")):
            assert not (history / name).exists()
            shutil.copy2(root / source, history / name)
    else:
        assert end == STAGE, "First stage must start from rest"
        job = setup(root, level)
        result = dict(schema=SCHEMA, level=level, polygon_chords=144, job=job, stages=[],
                      source_run_id=grid.SOURCE_RUN, source_run_attempt=1, source_commit_sha=grid.SOURCE_SHA,
                      baseline_result_sha256=grid.BASELINE_SHA256, implementation_sha256=implementation_hashes(),
                      initial_fvsolution=(root / "system/fvSolution").read_text(),
                      cold_inputs_sha256=static_files(root))
    mesh_log = of.command(root, ["checkMesh"], "checkMesh.log")
    assert "Mesh OK." in mesh_log and "Failed" not in mesh_log
    anchor = restart.control(root, job, end, purge=0)
    assert (anchor is None) == (end == STAGE)
    log = f"solve-{end}.log"
    of.command(root, [prop.SOLVER], log)
    hist, checks, fields = fine.assess_at(root, job, end)
    native = prop.native_physical(root, job, hist[-1])
    assert native["passed"], "Native wall gradient mismatch"
    current = dict(end_freefall=end, snapshots=hist, checks=checks, native_wall_gradient=native,
                   actual_steps=fine.actual_steps(root, job, end), pressure_anchor=anchor,
                   solver_log_sha256=temporal.file_hash(root / log), previous_checkpoint_sha256=parent)
    area = verify_mesh(root, job, level)
    current["confirmation"] = grid.confirmation(previous, current, area, prior_fields, fields, job)
    result["stages"].append(current)
    state(result)
    np.savez_compressed(root / "checkpoint-field.npz", **fields)
    gs.dump(root / "checkpoint.json", dict(schema=CHECKPOINT_SCHEMA, result=result,
                                          manifest=grid.checkpoint_manifest(root)))
    assert replay(root) == result
    out.mkdir(parents=True)
    gs.dump(out / "result.json", result)
    shutil.copy2(root / "checkpoint-field.npz", out / "field.npz")
    report = grid.stage_report(result)
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print(report, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("advance", "replay"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--level", choices=LEVELS)
    parser.add_argument("--end", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command == "replay":
        assert args.level is args.end is args.out is None
        print(grid.stage_report(replay(args.root)))
    else:
        assert args.level and args.end and args.out
        advance(args.root, args.level, args.end, args.out)


if __name__ == "__main__":
    main()
