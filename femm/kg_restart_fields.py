"""Check saved restart fields of a complete KG directional trajectory from t=0.

The checkpoint manifest protects bytes after creation. This separate check
validates the required OpenFOAM v2512 ASCII payload before it is reused.
"""
import argparse
import json
import math
from pathlib import Path
import re

from kg_courant_log import parse_log, positive


# Field class, physical dimensions, wall patch type in the closed KG annulus.
FIELDS = {
    "T": ("volScalarField", "[0 0 0 1 0 0 0]", "fixedValue"),
    "U": ("volVectorField", "[0 1 -1 0 0 0 0]", "fixedValue"),
    "p": ("volScalarField", "[1 -1 -2 0 0 0 0]", "calculated"),
    "p_rgh": ("volScalarField", "[1 -1 -2 0 0 0 0]", "fixedFluxPressure"),
    "phi": ("surfaceScalarField", "[1 0 -1 0 0 0 0]", "calculated"),
}
NUMBER = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][-+]?[0-9]+)?")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or linked {path}")
    return path.read_text(encoding="utf-8")


def text(path):
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", read(path), flags=re.S)


def entry(data, key):
    found = re.findall(r"\b" + key + r"\s+([^;]+);", data)
    require(len(found) == 1, f"Expected one {key} entry")
    return found[0].strip()


def header(path, kind, location):
    data = text(path)
    match = re.match(r"\s*FoamFile\s*\{([^{}]*)\}", data)
    require(match, "Missing FoamFile header")
    meta = match[1]
    for key, expected in (("format", "ascii"), ("object", path.name), ("class", kind),
                          ("location", f'"{location}"')):
        require(entry(meta, key) == expected, f"Unexpected {key} in FoamFile")
    return data[match.end():]


def field_values(value, count, vector):
    """Check both declared length and every emitted scalar/vector component."""
    kind = "vector" if vector else "scalar"
    if re.match(r"uniform\s", value):
        raw, count = value[7:].strip(), 1
    else:
        match = re.fullmatch(r"nonuniform\s+List<" + kind + r">\s+(\d+)\s*\((.*)\)", value, re.S)
        require(match and int(match[1]) == count, f"Expected {count} {kind} entries")
        raw = match[2].strip()
    if vector:
        require(raw.startswith("(") and raw.endswith(")"), "Expected vectors")
        rows = re.split(r"\)\s*\(", raw[1:-1])
        require(len(rows) == count, "Wrong vector count")
        values = [row.split() for row in rows]
        require(all(len(row) == 3 for row in values), "Expected three vector components")
        scalars = (item for row in values for item in row)
    else:
        scalars = raw.split()
        require(len(scalars) == count, "Wrong scalar count")
    require(all(NUMBER.fullmatch(v) and math.isfinite(float(v)) for v in scalars),
            "Invalid or non-finite field value")


def check_field(folder, name, job):
    kind, dims, wall_type = FIELDS[name]
    body = header(folder / name, kind, folder.name)
    count = job["internal_faces" if name == "phi" else "cells"]
    require(" ".join(entry(body, "dimensions").split()) == dims, "Wrong dimensions")
    field_values(entry(body, "internalField"), count, name == "U")
    boundary = re.search(r"\bboundaryField\s*\{(.*)\}\s*$", body, re.S)
    require(boundary, "Missing boundaryField")
    for key in ("hot", "cold", "frontAndBack"):
        patches = re.findall(r"\b" + key + r"\s*\{([^{}]*)\}", boundary[1])
        require(len(patches) == 1, f"Missing or duplicate {key} patch")
        patch = patches[0]
        expected = "empty" if key == "frontAndBack" else wall_type
        require(entry(patch, "type") == expected, f"Unexpected {key} patch type")
        if expected != "empty":
            size = job["patches"][key]["count"]
            field_values(entry(patch, "value"), size, name == "U")
            if name == "p_rgh":
                field_values(entry(patch, "gradient"), size, False)


def steps(root, unit):
    """The index in uniform/time counts steps across all successive solves."""
    rows = []
    for log in sorted(root.glob("solve-*.log"), key=lambda p: positive(p.stem[6:])):
        require(not log.is_symlink(), f"Linked log {log}")
        batch, _, _ = parse_log(log)
        for t, dt, _ in batch:
            previous = rows[-1][0] if rows else 0.
            require(t > previous and math.isclose(t, previous + dt, rel_tol=1e-10, abs_tol=unit * 1e-9),
                    f"{log}: discontinuous step history at {t}")
            rows.append((t, dt))
        require(math.isclose(rows[-1][0] / unit, positive(log.stem[6:]), rel_tol=1e-9),
                f"{log}: endpoint does not agree with log name")
    require(rows, f"No solve logs in {root}")
    return rows


def check_time(folder, rows, expected):
    require(not (folder / "uniform").is_symlink(), f"Linked uniform directory in {folder}")
    meta = header(folder / "uniform/time", "dictionary", folder.name + "/uniform")
    require(entry(meta, "name") == f'"{folder.name}"', "Wrong time name")
    t = positive(entry(meta, "value"))
    index = entry(meta, "index")
    require(re.fullmatch(r"[0-9]+", index), "Invalid step index")
    index = int(index)
    require(1 <= index <= len(rows), "Invalid step index")
    logged_time, logged_dt = rows[index - 1]
    # Directory names and log times have a lower precision than uniform/time.
    for source, value in (("directory", float(folder.name)), ("write interval", expected),
                          ("step index", logged_time)):
        require(math.isclose(t, value, rel_tol=1e-10), f"Time differs from {source}")
    dt = positive(entry(meta, "deltaT"))
    require(math.isclose(dt, logged_dt, rel_tol=1e-10), "deltaT differs from solver log")
    # Preserve deltaT0 for inspection without assuming it equals the preceding log step.
    return dict(time_s=t, index=index, deltaT=dt, deltaT0=positive(entry(meta, "deltaT0")))


def verify(root):
    root = Path(root)
    require(not root.is_symlink(), f"Linked case {root}")
    job = json.loads(read(root / "job.json"))
    for key in ("cells", "internal_faces"):
        require(type(job[key]) is int and job[key] > 0, f"Invalid {key}")
    c = job["conditions"]
    unit = positive(c["gap_m"]) / positive(c["freefall_m_s"])
    rows = steps(root, unit)
    control = text(root / "system/controlDict")
    period = positive(entry(control, "writeInterval"))
    end = positive(entry(control, "endTime"))
    require(math.isclose(end, rows[-1][0], rel_tol=1e-10), "Last logged time differs from endTime")
    times = sorted((float(p.name), p) for p in root.iterdir()
                   if p.is_dir() and NUMBER.fullmatch(p.name) and float(p.name) > 0)
    require(times and math.isclose(len(times) * period, end, rel_tol=1e-10),
            "Missing or unexpected saved time directories")
    snapshots = []
    for i, (_, folder) in enumerate(times, 1):
        require(not folder.is_symlink(), f"Linked time directory {folder}")
        current = "uniform/time"
        try:
            snapshot = check_time(folder, rows, i * period)
            for current in FIELDS:
                check_field(folder, current, job)
        except ValueError as exc:
            raise ValueError(f"{folder / current}: {exc}") from exc
        snapshots.append(snapshot)
    require(snapshots[-1]["index"] == len(rows), "Missing final solver step")
    return dict(schema="ipb-kg-restart-fields-v1", cells=job["cells"], internal_faces=job["internal_faces"],
                steps=len(rows), saved_times=len(snapshots), end_freefall=end / unit, snapshots=snapshots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="Write a new JSON file instead of stdout")
    args = parser.parse_args()
    result = json.dumps(verify(args.root), indent=2, allow_nan=False)
    if args.out:
        with args.out.open("x", encoding="utf-8") as output:
            output.write(result + "\n")
    else:
        print(result)
