"""Short solver and restart checks. These cases cannot be used as study checkpoints."""
import argparse
import math
from pathlib import Path

import openfoam_kg_directional as study


def smoke(root, level):
    job = study.setup(root, level)
    immutable = study.static_files(root)
    log = study.of.command(root, ["checkMesh"], "checkMesh.log")
    assert "Mesh OK." in log and "Failed" not in log
    stages = []
    saved = {}
    for end in (.15, .30):
        anchor = study.restart.control(root, job, end, interval=.05, purge=0)
        assert (anchor is None) == (end == .15)
        if anchor:
            assert anchor["new_reference_Pa"] == float(pressure[anchor["cell"]])
        study.of.command(root, [study.prop.SOLVER], f"solve-{end}.log")
        assert all(study.temporal.file_hash(p) == h for p, h in saved.items())
        hist, _, _, pressure = study.prop.physical_snapshot(
            root, job, *study.fine.at_time(root, job, end))
        assert hist["mass_relative_error"] < .001 and hist["max_Mach"] < .01
        native = study.prop.native_physical(root, job, hist)
        assert native["passed"]
        study.fine.replay_native(native, study.fine.saved_native(root, job, hist))
        assert immutable == study.static_files(root)
        times = study.of.time_dirs(root)
        assert len(times) == round(end / .05)
        for i, (t, folder) in enumerate(times, 1):
            assert math.isclose(t * job["conditions"]["freefall_m_s"] / study.prop.L, .05 * i, abs_tol=1e-6)
            assert (folder / "uniform/time").is_file()
        saved = {p: study.temporal.file_hash(p) for _, d in times for p in d.rglob("*") if p.is_file()}
        stages.append(dict(end_freefall=end, snapshot=hist, native=native, pressure_anchor=anchor))
    return dict(level=level, job=job, stages=stages, implementation_sha256=study.implementation_hashes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    directory = parser.parse_args().root
    directory.mkdir(parents=True)
    rows = {name: smoke(directory / name, name) for name in study.LEVELS}
    study.gs.dump(directory / "smoke.json", dict(schema="ipb-kg-directional-smoke-v1",
                                                stationary_check_included=False, grids=rows))
    for name, data in rows.items():
        print(name, data["job"]["cells"], "cells, two short intervals, restart and gradients verified")
