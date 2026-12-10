"""Recompute KG wall fluxes on common polygon chords from retained cell temperatures."""
import argparse
import ast
import hashlib
import io
import json
import math
from pathlib import Path
import struct
from zipfile import ZipFile

FIXTURE = Path(__file__).with_name("wall-rows.json")
FIXTURE_SHA256 = "fed4d2076d20c533240f96e47580664cbeeb20cdc69d91163b49672beb641f97"
PAIRS = (("coarse", "medium"), ("medium", "fine"), ("fine", "normal"), ("normal", "refined"),
         ("medium", "normal"), ("medium", "refined"), ("medium", "medium_refined"),
         ("coarse", "medium_refined"), ("medium_refined", "fine"),
         ("medium_refined", "normal"), ("medium_refined", "refined"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked(data, expected, label):
    require(hashlib.sha256(data).hexdigest() == expected, f"{label} SHA-256 mismatch")
    return data


def verify_archive(directory, source):
    """Optional byte comparison against the exact five report ZIPs. No extraction to disk."""
    path = Path(directory) / f"{source['artifact_id']}.zip"
    archive = checked(path.read_bytes(), source["zip_sha256"], path.name)
    with ZipFile(io.BytesIO(archive)) as z:
        checked(z.read(source["result_member"]), source["result_sha256"], "result")
        field = checked(z.read(source["field_member"]), source["field_sha256"], "field")
    with ZipFile(io.BytesIO(field)) as z:
        data = z.read("T_K.npy")
    # Only the NPY v1 little-endian float64 vectors in these hash-pinned NPZ files.
    n, m = source["nt"], source["nr"] * source["nt"]
    require(data[:8] == b"\x93NUMPY\x01\x00", "unexpected NPY format")
    start = 10 + int.from_bytes(data[8:10], "little")
    header = ast.literal_eval(data[10:start].decode("ascii").strip())
    require(header == {"descr": "<f8", "shape": (m,), "fortran_order": False}
            and len(data) == start + 8 * m, "unexpected temperature vector")
    for wall, offset in (("hot", 0), ("hot_second", n), ("cold", m - n), ("cold_second", m - 2*n)):
        row = struct.pack(f"<{n}d", *source[wall + "_row_K"])
        require(row == data[start + 8 * offset:start + 8 * (offset + n)], wall + " row differs")


def quadratic_slope(t, t1, t2, d1, d2):
    """Negative derivative into the gas for a quadratic through (0,t), (d1,t1), (d2,t2)."""
    require(0 < d1 < d2, "invalid wall distances")
    return (d2 * (t - t1) / d1 - d1 * (t - t2) / d2) / (d2 - d1)


def wall_flux(case, source):
    """Replay the original wall flux and probe a separate, nonconservative reconstruction."""
    ri, ro = case["radii_m"]
    beta, nr, nt = case["radial_grading_beta"], source["nr"], source["nt"]
    count = case["chords"]
    require(count == 144 and nt == nr * 12 and nr in (12, 24, 48), "unexpected grid")
    alpha, split = math.pi / count, nt // count

    def radius(i):
        fraction = (1 + math.tanh(beta * (2 * i / nr - 1)) / math.tanh(beta)) / 2
        return ri + (ro - ri) * fraction

    def conductivity(t):
        r = case["gas_constant_J_kgK"]
        mu = case["sutherland_As"] * math.sqrt(t) / (1 + case["sutherland_Ts_K"] / t)
        return mu * (1.32 * (case["cp_J_kgK"] - r) + 1.77 * r)

    ref = 2 * math.pi * conductivity(case["Tmean_K"]) * case["delta_T_K"] / math.log(ro / ri)
    require(math.isclose(ref, case["reference_conduction_W_per_m"], rel_tol=1e-13), "conduction")
    def distance(a, b):
        return abs(b - a) * math.cos(alpha) * (a + 2 * b) / (3 * (a + b))

    totals, chords, probe = {}, {}, {}
    for wall, a, b, c, sign in (("hot", ri, radius(1), radius(2), 1),
                                ("cold", ro, radius(nr - 1), radius(nr - 2), -1)):
        t = case["T" + wall + "_K"]
        row, second = source[wall + "_row_K"], source[wall + "_second_row_K"]
        require(len(row) == len(second) == nt and
                all(case["Tcold_K"] < x < case["Thot_K"] for x in row + second), wall)
        # Trapezoid centroid to the wall along its normal. b is the next radius into the fluid.
        d1 = distance(a, b)
        d2 = abs(b - a) * math.cos(alpha) + distance(b, c)
        width = 2 * a * math.sin(alpha) / split
        q = [sign * conductivity(t) * (t - x) * width / d1 for x in row]
        totals[wall + "_W_per_m"] = math.fsum(q)
        chords[wall] = [math.fsum(q[i:i + split]) / ref for i in range(0, nt, split)]
        totals["keq_" + wall] = math.fsum(chords[wall])
        # Compare chord averages: the two rows can be offset along the same flat face.
        # Equal face widths and a linear slope operator commute with averaging.
        slopes = [quadratic_slope(t, x, y, d1, d2) for x, y in zip(row, second)]
        probe["keq_" + wall] = sign * conductivity(t) * width * math.fsum(slopes) / ref
    chords["mean"] = [(a + b) / 2 for a, b in zip(chords["hot"], chords["cold"])]
    totals["keq_mean"] = math.fsum(chords["mean"])
    for key, value in totals.items():
        require(math.isclose(value, source["expected"][key], rel_tol=2e-10), key + " differs")
    probe["keq_mean"] = (probe["keq_hot"] + probe["keq_cold"]) / 2
    for result in (totals, probe):
        hot, cold = result["keq_hot"], result["keq_cold"]
        result["wall_balance_relative"] = abs(hot - cold) / max(hot, cold)
    return totals, chords, probe


def sectors(before, after):
    """Signed differences. Pair chords across the y axis, starting at the top (+y)."""
    require(len(before) == len(after) == 144, "expected 144 chords")
    delta = [b - a for a, b in zip(before, after)]
    folded = [delta[36 + j] + delta[(35 - j) % 144] for j in range(72)]
    bands = [math.fsum(folded[i:i + 12]) for i in range(0, 72, 12)]
    return dict(net=math.fsum(delta), l1=math.fsum(map(abs, delta)), signed_30deg_from_top=bands,
                upper_cap_by_half_angle={str(a): math.fsum(folded[:a * 2 // 5]) for a in (15, 30, 45, 60)},
                rest_outside_30deg=math.fsum(folded[12:]))


def replay(fixture=FIXTURE, archives=None):
    data = Path(fixture).read_text(encoding="utf-8").encode("utf-8")
    document = json.loads(checked(data, FIXTURE_SHA256, "wall rows"))
    totals, profiles, probe = {}, {}, {}
    for name, source in document["sources"].items():
        if archives is not None:
            verify_archive(archives, source)
        totals[name], profiles[name], probe[name] = wall_flux(document["case"], source)
    pairs = {a + "_to_" + b: {"walls": {w: sectors(profiles[a][w], profiles[b][w])
                                       for w in ("hot", "cold", "mean")}} for a, b in PAIRS}
    return dict(sources=totals, pairs=pairs, quadratic_diagnostic_only=probe,
                archives_verified=archives is not None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    parser.add_argument("--archives", type=Path, help="Folder containing the original <artifact_id>.zip files")
    args = parser.parse_args()
    print(json.dumps(replay(args.fixture, args.archives), indent=2, allow_nan=False))
