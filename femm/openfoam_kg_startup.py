"""Bounded KG angular-grid startup controls. Never a source for a production restart."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import tempfile

import kg_courant_log as courant
import openfoam_kg_directional as study


if not __debug__:
    raise RuntimeError("Startup verification requires Python assertions")

# Write spacing in free-fall units, pressure-preserving restart, tighter time controls.
PLAN = {
    "dense": (.05, False, False),
    "dense_restart": (.05, True, False),
    "sparse": (.15, False, False),
    "sparse_restart": (.15, True, False),
    "production": (10., False, False),
    "refined": (.05, False, True),
}
END = .30
MID = .15
of, prop, fine = study.of, study.prop, study.fine


def configure(root, job, key, end):
    interval, restart, refined = PLAN[key]
    assert end == END or (restart and end == MID)
    anchor = study.restart.control(root, job, end, interval=interval, purge=0)
    if refined:
        path = root / "system/controlDict"
        data = path.read_text()
        for term in ("maxCo", "maxDeltaT"):
            data, n = re.subn(r"(?m)^(" + term + r"\s+)([^;]+);",
                              lambda m: m[1] + format(float(m[2]) / 2, ".17g") + ";", data)
            assert n == 1
        of.put(path, data)
    return anchor


def time_value(text, key):
    values = re.findall(r"(?m)^\s*" + key + r"\s+([^;\s]+)\s*;", text)
    if len(values) != 1:
        raise ValueError(f"Missing or ambiguous {key} in uniform/time")
    return values[0]


def check_history(root, key, job):
    interval, restart, refined = PLAN[key]
    c = job["conditions"]
    unit = c["gap_m"] / c["freefall_m_s"]
    ends = (MID, END) if restart else (END,)
    logs = [root / f"solve-{end}.log" for end in ends]
    assert set(root.glob("solve-*.log")) == set(logs), "Missing or unexpected solver log"
    rows = []
    for end, log in zip(ends, logs):
        part, _, _ = courant.parse_log(log)
        rows.extend(part)
        # With no write at the requested stop time the last step need not land exactly on it.
        tolerance = part[-1][1] / unit if key == "production" else 1e-8
        assert abs(rows[-1][0] / unit - end) <= tolerance, "Unexpected end of solver segment"
    summary = courant.summarize(root)
    assert abs(summary["start_freefall"]) < 1e-8, "Not a cold start"
    times = of.time_dirs(root)
    assert len(times) == round(END / interval), "Unexpected saved times"
    for i, (t, folder) in enumerate(times, 1):
        assert abs(t / unit - i * interval) < 1e-8
        metadata = folder / "uniform/time"
        assert metadata.is_file(), "Missing uniform/time"
        text = metadata.read_text()
        index = int(time_value(text, "index"))
        assert 0 < index <= len(rows)
        logged, dt, _ = rows[index - 1]
        for time in (t, float(time_value(text, "value"))):
            assert math.isclose(logged, time, rel_tol=1e-10, abs_tol=unit * 1e-10), "Wrong time index or value"
        assert math.isclose(dt, float(time_value(text, "deltaT")), rel_tol=1e-10), "Wrong saved deltaT"
    limit = .125 if refined else .25
    return dict(write_interval=interval, restarted=restart, target_Co=limit,
                end_freefall=summary["end_freefall"], steps=summary["full_history"],
                above_target=sum(co > limit for _, _, co in rows),
                logs=summary["logs"])


def solve(root, job, key):
    for end in ((MID, END) if PLAN[key][1] else (END,)):
        saved = {p: study.temporal.file_hash(p) for _, folder in of.time_dirs(root)
                 for p in folder.rglob("*") if p.is_file()}
        anchor = configure(root, job, key, end)
        assert (anchor is not None) == bool(saved)
        of.command(root, [prop.SOLVER], f"solve-{end}.log")
        assert all(study.temporal.file_hash(p) == digest for p, digest in saved.items())
        if key != "production":
            snapshot, *_ = prop.physical_snapshot(root, job, *fine.at_time(root, job, end))
            assert prop.native_physical(root, job, snapshot)["passed"]


def inspect(root, job, key, initial_fv):
    assert study.gs.read(root / "job.json") == job
    row = check_history(root, key, job)
    with tempfile.TemporaryDirectory() as scratch:
        configure(Path(scratch), job, key, END)
        assert (root / "system/controlDict").read_bytes() == (Path(scratch) / "system/controlDict").read_bytes()
    fv = initial_fv
    if PLAN[key][1]:
        _, _, _, p = prop.physical_snapshot(root, job, *fine.at_time(root, job, MID))
        cell = int(re.search(r"\bpRefCell\s+(\d+)\s*;", fv)[1])
        row["restart_pressure_Pa"] = float(p[cell])
        fv = fine.expected_fvsolution(fv, row["restart_pressure_Pa"])
    assert (root / "system/fvSolution").read_text() == fv, "Different solver or reference pressure"
    for t, folder in of.time_dirs(root):
        snapshot, *_ = prop.physical_snapshot(root, job, t, folder)
        assert snapshot["mass_relative_error"] < .001 and snapshot["max_Mach"] < .01
        if math.isclose(snapshot["time_freefall"], END, abs_tol=1e-8):
            row["snapshot"] = snapshot
            row["native"] = fine.saved_native(root, job, snapshot)
            assert row["native"]["passed"]
    assert ("snapshot" in row) == (key != "production")
    return row


def evaluate(root):
    cold = root / "initial"
    job = study.gs.read(cold / "job.json")
    study.verify_mesh(cold, job, "angular")
    assert not of.time_dirs(cold)
    fixed = study.static_files(cold)
    fv = (cold / "system/fvSolution").read_text()
    rows = {}
    for key in PLAN:
        case = root / key
        assert study.static_files(case) == fixed, "Different initial inputs"
        rows[key] = inspect(case, job, key, fv)
    contrasts = {}
    for a, b in (("dense", "dense_restart"), ("sparse", "sparse_restart"),
                 ("dense", "sparse"), ("dense_restart", "sparse_restart"), ("dense", "refined")):
        metrics = study.restart.compare(root / a, root / b, job, END)
        del metrics["passed"]  # The long-run restart tolerance does not apply to this transient.
        for wall in ("hot", "cold"):
            name = wall + "_W_per_m"
            metrics[wall + "_flux_change"] = rows[b]["snapshot"][name] / rows[a]["snapshot"][name] - 1
        contrasts[a + "_to_" + b] = metrics
    return dict(schema="ipb-kg-angular-startup-v1", diagnostic_only=True, stationary_check_included=False,
                implementation_sha256=study.implementation_hashes(), inputs_sha256=fixed,
                cases=rows, contrasts=contrasts)


def run(root):
    root.mkdir(parents=True, exist_ok=False)
    cold = root / "initial"
    job = study.setup(cold, "angular")
    log = of.command(cold, ["checkMesh"], "checkMesh.log")
    assert "Mesh OK." in log and "Failed" not in log
    for key in PLAN:
        print("Angular startup", key, flush=True)
        case = root / key
        shutil.copytree(cold, case)
        solve(case, job, key)
    study.gs.dump(root / "result.json", evaluate(root))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "replay"])
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.root)
    result = study.gs.read(args.root / "result.json")
    if args.command == "replay":
        # Compare repeated field calculations with the existing numerical tolerances.
        from openfoam_kg_directional_compare import verify_arithmetic
        verify_arithmetic(result, evaluate(args.root))
    for key, row in result["cases"].items():
        data = row["steps"]
        print(key, data["samples"], "steps, max Co", data["max_logged_Courant"],
              "above target", row["above_target"])
