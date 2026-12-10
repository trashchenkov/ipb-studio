"""Verify retained 24x576 startup observations. With --zip also replay the OpenFOAM fields."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "femm"))
import kg_courant_log as courant
from openfoam_kg_directional_compare import require, verify_arithmetic

SHA256 = {
    "result": "cc02ac5ec36b96c62443e3e9710313a738d95b462ff144d4ff8315eadd9e2805",
    "source": "4b57b05636515e59ae5db3baedf09f6d76c85fbce97719a2d4d0570f52677748",
    "steps": "a7f2f4a2dd6ed0b5229a4eb0418c6872bdddc4835f01cf1d5df1eb79aaa05579",
    "fields": "503b0805184f9625a1bbabaf3948e6829067463f87bb994e1ad20520d1bc4e96",
}


def read(key):
    data = (HERE / (key + ".json")).read_bytes().replace(b"\r\n", b"\n")
    require(sha256(data).hexdigest() == SHA256[key], "Changed file " + key)
    return json.loads(data)


def offline(result, fields, steps):
    cases = result["cases"]
    require(set(cases) == set(fields) | {"production"} and "production" not in fields, "Wrong field set")
    count = 0
    for name, case in cases.items():
        rows = []
        for log in case["logs"]:
            rows.extend(steps[name + "/" + log["file"]])
        count += len(rows)
        t = 0.
        for end, dt, peak in rows:
            require(dt > 0 and peak >= 0 and math.isclose(t + dt, end, rel_tol=1e-10), name)
            t = end
        unit = fields["dense"][0]["time_s"] / fields["dense"][0]["time_freefall"]
        verify_arithmetic(case["steps"], courant.stats(rows, unit))
        verify_arithmetic(case["end_freefall"], t / unit)
        require(case["above_target"] == sum(r[2] > case["target_Co"] for r in rows), name)
        for snap in fields.get(name, []):
            index, = [i for i, row in enumerate(rows) if math.isclose(row[0], snap["time_s"], rel_tol=1e-10)]
            verify_arithmetic(snap["dt_freefall"], rows[index][1] / unit)
            logged = rows[index + 1][2] if index + 1 < len(rows) else None
            verify_arithmetic(snap["next_logged_max_Courant"], logged)
            if logged:
                verify_arithmetic(snap["relative_difference"], abs(snap["max_Courant"] / logged - 1))
        print(name, len(rows), "steps, max logged Co", max(r[2] for r in rows))
    for label, contrast in result["contrasts"].items():
        a, b = label.split("_to_")
        changes = []
        for wall in ("hot", "cold"):
            key = wall + "_W_per_m"
            change = cases[b]["snapshot"][key] / cases[a]["snapshot"][key] - 1
            changes.append(abs(change))
            verify_arithmetic(contrast[wall + "_flux_change"], change)
        verify_arithmetic(contrast["relative_wall_flux"], max(changes))
    require(count == 205, "Wrong number of steps")


def full(archive, source, result, fields, steps):
    import kg_courant_fields
    import kg_restart_fields
    import openfoam_kg_startup as study
    from workflow_artifacts import extract_checked

    artifact, = source["artifacts"]
    require(archive.stat().st_size == artifact["size_in_bytes"], "Wrong ZIP size")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "angular"
        extract_checked(archive, root, artifact["digest"])
        require(sha256((root / "result.json").read_bytes()).hexdigest() == SHA256["result"], "Different result")
        verify_arithmetic(result, study.evaluate(root))
        for key, history in steps.items():
            require([list(r) for r in courant.parse_log(root / key)[0]] == history, key)
        for name, snapshots in fields.items():
            kg_restart_fields.verify(root / name)
            observed = kg_courant_fields.summarize(root / name)["snapshots"]
            require(len(observed) == len(snapshots), "Wrong snapshot count")
            for saved, computed in zip(snapshots, observed):
                verify_arithmetic(saved, computed)
        for name in ("dense", "sparse"):
            job = json.loads((root / name / "job.json").read_bytes())
            a, b = [study.fine.at_time(root / key, job, .15)[1] for key in (name, name + "_restart")]
            for path in ("T", "U", "p", "p_rgh", "phi", "uniform/time"):
                require((a / path).read_bytes() == (b / path).read_bytes(), "Changed mid-state " + path)
        print("Archive, fields, restart states and all contrasts reproduced.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="Original artifact 16421756121, with CFD Python dependencies")
    args = parser.parse_args()
    source, result, fields, steps = [read(key) for key in ("source", "result", "fields", "steps")]
    offline(result, fields, steps)
    if args.zip:
        full(args.zip, source, result, fields, steps)
