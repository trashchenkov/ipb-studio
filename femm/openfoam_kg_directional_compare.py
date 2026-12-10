#!/usr/bin/env python3
"""Compare independent radial and angular KG refinement using four stationary snapshots."""
import argparse
import hashlib
import json
import math
from pathlib import Path

EXPERIMENTS = Path(__file__).resolve().parents[1] / "docs" / "experiments"
FIXTURE = EXPERIMENTS / "kg-wall-flux-2026-12-10" / "wall-rows.json"
FIXTURE_SHA256 = "fed4d2076d20c533240f96e47580664cbeeb20cdc69d91163b49672beb641f97"
SUMMARY = EXPERIMENTS / "kg-dimensional-grid-48167647936" / "summary" / "result.json"
SUMMARY_SHA256 = "6a845df9e94f8086efb6a487cfaacd7ab991a7fe08606db37dcbddc3a43c677e"
GRIDS = {"medium": (24, 288), "radial": (48, 288), "angular": (24, 576), "fine": (48, 576)}
WALLS = ("hot", "cold", "mean")
REGIONS = ("whole", "upper_30_deg", "outside_30_deg")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(path, digest):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == digest, f"Digest mismatch for {path.name}")
    return json.loads(raw)


def partition(case, nr, nt, temperatures, snapshot):
    """First-row formula from the wall-flux replay with independent interval counts.

    Each of the 144 straight polygon edges has nt/144 equal subfaces.
    Chords 24 through 47 span 60° to 120° from +x, i.e. ±30° around +y.
    """
    require((nr, nt) in GRIDS.values() and case["chords"] == 144, "Unexpected geometry")
    ri, ro = case["radii_m"]
    beta = case["radial_grading_beta"]
    split = nt // 144
    alpha = math.pi / 144
    reference = case["reference_conduction_W_per_m"]
    profiles = {}
    for wall, radius, i, sign in (("hot", ri, 1, 1), ("cold", ro, nr - 1, -1)):
        row = temperatures[wall + "_row_K"]
        require(len(row) == nt and all(math.isfinite(t) and t > 0 for t in row), "Invalid wall row")
        boundary = case["T" + wall + "_K"]
        gas = case["gas_constant_J_kgK"]
        mu = case["sutherland_As"] * math.sqrt(boundary) / (1 + case["sutherland_Ts_K"] / boundary)
        conductivity = mu * (1.32 * (case["cp_J_kgK"] - gas) + 1.77 * gas)
        fraction = (1 + math.tanh(beta * (2 * i / nr - 1)) / math.tanh(beta)) / 2
        adjacent = ri + (ro - ri) * fraction
        distance = (abs(adjacent - radius) * math.cos(alpha) * (radius + 2 * adjacent)
                    / (3 * (radius + adjacent)))
        width = 2 * radius * math.sin(alpha) / split
        q = [sign * conductivity * (boundary - value) * width / distance for value in row]
        require(math.isclose(math.fsum(q), snapshot[wall + "_W_per_m"], rel_tol=2e-10),
                "Wall flux mismatch for " + wall)
        profiles[wall] = [math.fsum(q[j:j + split]) / reference for j in range(0, nt, split)]
    profiles["mean"] = [(h + c) / 2 for h, c in zip(profiles["hot"], profiles["cold"])]
    result = {}
    for wall, profile in profiles.items():
        total = math.fsum(profile)
        require(math.isclose(total, snapshot["keq_" + wall], rel_tol=2e-10), "K mismatch for " + wall)
        result[wall] = dict(whole=total, upper_30_deg=math.fsum(profile[24:48]),
                            outside_30_deg=math.fsum(profile[:24] + profile[48:]))
    return result


def retained_rows(case, sources):
    stored = pinned(SUMMARY, SUMMARY_SHA256)["rows"]
    rows = {}
    for level in ("medium", "fine"):
        source, saved = sources[level], stored[level]
        nr, nt = GRIDS[level]
        require((source["nr"], source["nt"]) == (nr, nt) and saved["cells"] == nr * nt,
                "Wrong retained grid")
        require(saved["complete"] and math.isclose(source["freefall"], saved["snapshot"]["time_freefall"]),
                "Unconfirmed retained endpoint")
        origin = {k: source[k] for k in ("run_id", "run_attempt", "commit_sha", "artifact_id",
                                          "zip_sha256", "field_sha256", "result_sha256")}
        rows[level] = dict(nr=nr, nt=nt, state="converged", complete=True, origin=origin,
                           end_freefall=source["freefall"], actual_steps=saved["actual_steps"],
                           snapshot=saved["snapshot"],
                           flux=partition(case, nr, nt, source, saved["snapshot"]))
    return rows


def checkpoint_row(case, root, level, result):
    import numpy as np

    job = result["job"]
    nr, nt = GRIDS[level]
    require(result["level"] == level and (job["radial_intervals"], job["angular_intervals"]) == (nr, nt),
            "Wrong directional checkpoint for " + level)
    require(result["state"] in ("running", "converged", "unresolved")
            and result["complete"] is (result["state"] == "converged"), "Inconsistent completion flag")
    snapshot = result["snapshots"][-1]
    require(math.isclose(snapshot["time_freefall"], result["end_freefall"], abs_tol=1e-6),
            "Snapshot endpoint mismatch")
    field = root / "checkpoint-field.npz"
    origin = dict(checkpoint_sha256=sha(root / "checkpoint.json"), field_sha256=sha(field))
    with np.load(field, allow_pickle=False) as data:
        values = data["T_K"]
        require(values.shape == (nr * nt,), "Wrong temperature field shape")
        # Retain the two wall-adjacent rows so the partitions can be audited after ZIP expiry.
        temperatures = dict(hot_row_K=values[:nt].tolist(), cold_row_K=values[-nt:].tolist())
    return dict(nr=nr, nt=nt, state=result["state"], complete=result["complete"], origin=origin,
                end_freefall=result["end_freefall"], actual_steps=result["actual_steps"],
                snapshot=snapshot, temperatures=temperatures,
                flux=partition(case, nr, nt, temperatures, snapshot))


def contrast(medium, radial, angular, fine):
    """Signed K increments at both resolutions of the other axis."""
    return dict(radial_at_nt288=radial - medium, radial_at_nt576=fine - angular,
                angular_at_nr24=angular - medium, angular_at_nr48=fine - radial,
                interaction=math.fsum((fine, -radial, -angular, medium)), total=fine - medium)


def analysis(rows):
    ready = all(rows[name]["complete"] for name in GRIDS)
    effects = {}
    if ready:
        for wall in WALLS:
            effects[wall] = {
                region: contrast(**{name: rows[name]["flux"][wall][region] for name in GRIDS})
                for region in REGIONS
            }
    return dict(schema="ipb-kg-directional-comparison-v1", all_grids_confirmed=ready,
                retained_rows_sha256=FIXTURE_SHA256, retained_summary_sha256=SUMMARY_SHA256,
                comparison_code_sha256=sha(Path(__file__)), rows=rows, effects=effects,
                mixed_grid_time_refinement_included=False, full_validation_passed=False)


def verify_arithmetic(saved, computed):
    if isinstance(computed, dict):
        require(isinstance(saved, dict) and saved.keys() == computed.keys(), "Summary fields differ")
        for key, value in computed.items():
            verify_arithmetic(saved[key], value)
    elif isinstance(computed, float):
        require(type(saved) in (int, float) and math.isclose(saved, computed, rel_tol=2e-10, abs_tol=1e-12),
                "Summary arithmetic differs")
    else:
        require(type(saved) is type(computed) and saved == computed, "Summary value differs")


def verify_summary(path):
    """Check stored arithmetic only. The original checkpoints are required for solver replay."""
    saved = json.loads(path.read_bytes())
    fixture = pinned(FIXTURE, FIXTURE_SHA256)
    rows = retained_rows(fixture["case"], fixture["sources"])
    for level in ("radial", "angular"):
        row = saved["rows"][level]
        require((row["nr"], row["nt"]) == GRIDS[level], "Wrong mixed grid")
        require(row["state"] in ("running", "converged", "unresolved")
                and row["complete"] is (row["state"] == "converged"), "Inconsistent completion flag")
        flux = partition(fixture["case"], row["nr"], row["nt"], row["temperatures"], row["snapshot"])
        rows[level] = dict(row, flux=flux)
    verify_arithmetic(saved, analysis(rows))


def report(summary):
    lines = ["# KG directional grid diagnostic", "",
             "The four meshes share the same 144-chord boundary. K is the wall heat rate divided "
             "by the reference conduction rate. The mean is the half-sum of the two wall values.", "",
             "| Grid | nr × nt | State | t* | Median Δt* | Samples | K mean |",
             "|---|---|---|---:|---:|---:|---:|"]
    for name in GRIDS:
        row = summary["rows"][name]
        steps = row["actual_steps"]
        lines.append(f"| {name} | {row['nr']} × {row['nt']} | {row['state']} | {row['end_freefall']:g} | "
                     f"{steps['median_dt_freefall']:.10g} | {steps['samples']} | "
                     f"{row['snapshot']['keq_mean']:.10g} |")
    if summary["all_grids_confirmed"]:
        lines.extend(["", "Positive values indicate an increase in K under refinement. The upper sector "
                      "extends ±30° from +y. Each region contributes to the whole-perimeter K.",
                      "R and A respectively denote radial and angular increments at the indicated fixed resolution. "
                      "Interaction is R(576) − R(288), equivalently A(48) − A(24). "
                      "Total is R(288) + A(24) + interaction.", "",
                      "| Wall | Region | R(288) | R(576) | A(24) | A(48) | Interaction | Total |",
                      "|---|---|---:|---:|---:|---:|---:|---:|"])
        for wall, regions in summary["effects"].items():
            for region, effects in regions.items():
                lines.append(f"| {wall} | {region} | " + " | ".join(f"{v:+.9g}" for v in effects.values()) + " |")
    else:
        lines.extend(["", "At least one grid lacks confirmed stationarity. Directional contrasts are withheld."])
    lines.extend(["", "This comparison uses observed time steps. It does not establish time-step independence "
                  "on the mixed meshes, spatial convergence, GCI or experimental validation.", ""])
    return "\n".join(lines)


def compare(radial, angular, out):
    import openfoam_kg_directional as study

    require(all(root.resolve() not in out.resolve().parents for root in (radial, angular)),
            "Keep comparison output outside the checkpoint trees")
    fixture = pinned(FIXTURE, FIXTURE_SHA256)
    rows = retained_rows(fixture["case"], fixture["sources"])
    for level, path in (("radial", radial), ("angular", angular)):
        rows[level] = checkpoint_row(fixture["case"], path, level, study.replay(path))
    result = analysis(rows)
    document = json.dumps(result, indent=2, allow_nan=False) + "\n"
    markdown = report(result)
    out.mkdir(parents=True, exist_ok=False)
    (out / "result.json").write_text(document, encoding="utf-8")
    (out / "REPORT.md").write_text(markdown, encoding="utf-8")
    print(markdown, flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-summary", type=Path, help=verify_summary.__doc__)
    for name in ("radial", "angular", "out"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    paths = (args.radial, args.angular, args.out)
    if args.verify_summary and not any(paths):
        verify_summary(args.verify_summary)
        print("Stored wall partitions and directional arithmetic verified. No solver checkpoints checked.")
    elif not args.verify_summary and all(paths):
        compare(*paths)
    else:
        parser.error("Supply --radial, --angular and --out together or use --verify-summary alone")
