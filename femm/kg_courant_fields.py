"""Reconstruct local Courant numbers from saved KG fields, including the final state.

For a perfect gas, Co_i = dt * sum_faces |phi| / (2 * V_i * rho_i).
Use the step ending at the snapshot. The corresponding OpenFOAM maximum,
if present, is printed before the *next* step, including across restarts.
"""
import argparse
import json
import math
from pathlib import Path
import re

import numpy as np

from kg_courant_log import REFERENCE, parse_log, positive


def check(condition, message):
    if not condition:
        raise ValueError(message)


def one(pattern, text, label):
    matches = re.findall(pattern, text)
    check(len(matches) == 1, f"Missing or ambiguous {label}")
    return matches[0]


def scalars(text, key, count):
    kind, values = one(r"\b" + key + r"\s+(uniform|nonuniform)\s+([^;]+);", text, key)
    if kind == "uniform":
        data = np.full(count, float(values))
    else:
        size, raw = one(r"^List<scalar>\s+(\d+)\s*\(([^()]*)\)\s*$", values, key)
        data = np.asarray(raw.split(), dtype=float)
        check(int(size) == count == len(data), f"Wrong {key} length")
    check(np.all(np.isfinite(data)), f"Non-finite {key}")
    return data


def field(path, dimensions, count):
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(), flags=re.S)
    units = one(r"\bdimensions\s*\[([^\]]+)\]\s*;", text, path.name)
    check(tuple(map(int, units.split())) == dimensions, f"Wrong units for {path.name}")
    return scalars(text, "internalField", count), text


def geometry(root, job):
    nr, nt = job["radial_intervals"], job["angular_intervals"]
    n, m = job["cells"], job["internal_faces"]
    check(n == nr * nt and nt >= 3 and m == (2 * nr - 1) * nt, "Wrong annulus dimensions")
    check(job["patches"] == {"hot": {"start": m, "count": nt},
                             "cold": {"start": m + nt, "count": nt},
                             "frontAndBack": {"start": m + 2 * nt, "count": 2 * n}},
          "Wrong annulus patches")
    with np.load(root / "mesh.npz", allow_pickle=False) as mesh:
        owner, neighbour = mesh["owners"], mesh["neighbours"]
        area, centers = mesh["cell_area"], mesh["cell_centers"]
    check(owner.shape == (m + 2 * nt + 2 * n,) and neighbour.shape == (m,)
          and owner.dtype.kind in "iu" and neighbour.dtype.kind in "iu", "Wrong face addressing")
    check(area.shape == (n,) and np.all(area > 0) and
          math.isclose(float(area.sum()), job["area_normalized"], rel_tol=1e-12),
          "Wrong cell areas")
    depth = positive(job["depth_virtual_m"])
    check(centers.shape == (n, 3) and np.all(np.isfinite(centers))
          and np.allclose(centers[:, 2], depth / 2, rtol=1e-12, atol=0), "Wrong cell centers")
    # KG numbers cells by radial layer, then angle. Check all pairs, including
    # the periodic seam, in the exact sorted face order of the mesh writer.
    i, j = owner[:m], neighbour
    check(np.all((0 <= i) & (i < j) & (j < n)) and
          np.all((i[1:] > i[:-1]) | ((i[1:] == i[:-1]) & (j[1:] > j[:-1]))),
          "Unsorted or repeated face pairs")
    angular = i // nt == j // nt
    check(np.all(np.where(angular, (j - i == 1) | (j - i == nt - 1), j - i == nt)),
          "Unexpected cell connectivity")
    check(np.array_equal(owner[m:m + 2 * nt], np.r_[0:nt, n - nt:n]), "Wrong wall owners")
    return area * depth, centers, owner[:m + 2 * nt], neighbour, angular


def reconstruct(folder, job, mesh, dt):
    volumes, centers, owner, neighbour, angular = mesh
    n, m, nt = len(volumes), len(neighbour), job["angular_intervals"]
    pressure, _ = field(folder / "p", (1, -1, -2, 0, 0, 0, 0), n)
    temperature, _ = field(folder / "T", (0, 0, 0, 1, 0, 0, 0), n)
    check(np.all(pressure > 0) and np.all(temperature > 0), "Nonpositive p or T")
    rho = pressure / (positive(job["gas_constant_J_kgK"]) * temperature)
    flux, text = field(folder / "phi", (1, 0, -1, 0, 0, 0, 0), m)
    walls = []
    for patch in ("hot", "cold"):
        body = one(r"\b" + patch + r"\s*\{([^{}]*)\}", text, patch)
        walls.append(scalars(body, "value", nt))
    check(re.search(r"\bfrontAndBack\s*\{\s*type\s+empty\s*;\s*\}", text), "Nonempty axial patch")

    # A shared face contributes to both cells. Wall values contribute only to
    # their owner. The two empty axial faces per cell have no flux entries.
    mass = np.abs(np.concatenate([flux, *walls]))
    total = np.bincount(owner, weights=mass, minlength=n)
    total += np.bincount(neighbour, weights=mass[:m], minlength=n)
    co = dt * total / (2 * volumes * rho)
    check(np.all(np.isfinite(co)), "Invalid Courant number")
    k = int(co.argmax())
    adjacent = angular & ((owner[:m] == k) | (neighbour == k))
    fraction = float(mass[:m][adjacent].sum() / total[k]) if total[k] else None
    x, y = centers[k, :2]
    return dict(max_Courant=float(co[k]), mean_Courant=float(np.average(co, weights=volumes)),
                cells_above_reference=int(np.count_nonzero(co > REFERENCE)), peak_cell=k,
                radial_index=k // nt, angular_index=k % nt, radius_m=math.hypot(x, y),
                angle_deg=math.degrees(math.atan2(y, x)), angular_fraction=fraction)


def summarize(root):
    root = Path(root)
    job = json.loads((root / "job.json").read_bytes())
    check(job["gas_model"] == "perfectGas", "Expected perfect gas")
    c = job["conditions"]
    unit = positive(c["gap_m"]) / positive(c["freefall_m_s"])
    mesh = geometry(root, job)
    rows = []
    for log in sorted(root.glob("solve-*.log"), key=lambda p: positive(p.stem[6:])):
        rows.extend(parse_log(log)[0])
    # Older archives can retain only the last solver interval. A time with
    # no matching next step has no logged comparison, even if more logs exist.
    def near(a, b):
        return math.isclose(a, b, rel_tol=1e-10, abs_tol=unit * 1e-9)

    times = []
    for path in root.iterdir():
        if path.is_dir():
            try:
                t = float(path.name)
            except ValueError:
                continue
            if t > 0:
                times.append((positive(t), path))
    check(times, "No saved positive-time fields")
    snapshots = []
    for t, folder in sorted(times):
        metadata = (folder / "uniform/time").read_text()
        actual = positive(one(r"\bvalue\s+(\S+);", metadata, "time"))
        dt = positive(one(r"\bdeltaT\s+(\S+);", metadata, "deltaT"))
        check(near(t, actual) and not (snapshots and near(t, snapshots[-1]["time_s"])),
              "Wrong or duplicate snapshot time")
        prior = [step for end, step, _ in rows if near(end, actual)]
        check(not prior or (len(prior) == 1 and math.isclose(dt, prior[0], rel_tol=1e-10)),
              "Wrong saved deltaT or duplicate step")
        following = [peak for end, step, peak in rows if near(end - step, actual)]
        check(len(following) <= 1, "Multiple next-step readings")
        logged = following[0] if following else None
        stats = reconstruct(folder, job, mesh, dt)
        delta = abs(stats["max_Courant"] / logged - 1) if logged else None
        snapshots.append(dict(time_s=actual, time_freefall=actual / unit, dt_freefall=dt / unit,
                              next_logged_max_Courant=logged, relative_difference=delta, **stats))
    return dict(schema="ipb-kg-courant-fields-v1", diagnostic_only=True,
                nr=job["radial_intervals"], nt=job["angular_intervals"],
                gas_constant_J_kgK=job["gas_constant_J_kgK"], reference_Courant=REFERENCE,
                snapshots=snapshots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root), allow_nan=False, indent=2))
