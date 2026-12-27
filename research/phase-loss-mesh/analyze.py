"""Verify the paired FEMM mesh study and regenerate the summary (Python 3.10+)."""
import argparse
import cmath
import csv
import json
from itertools import combinations
import math
import sys
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
NARROW = ("45631607104", "45609880997")
WIDE = "45607323529"
SOURCES = (*NARROW, WIDE)
PITCH = dict(zip(SOURCES, (1600, 1616.2, 1727.2)))
METAL = ("2", "1", "0.75", "0.5")
CASES = (*METAL, "arc1.5", "arc0.75", "air2")
ORIGINS = {
    "52112392582": "c52585d9f28a230e115345952a0bc469e5046788",
    "52111821611": "03c4206180612321d80dd2634db9491d62fa3f11",
    "52112051117": "4fb3aa9e08e80507ad7ad4c8e15ab3dadc91b64c",
}


def require(valid, label):
    if not valid:
        raise ValueError(label)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=D)


def regions(data):
    raw = data["regions"]
    by_key = {(r["region"], r["phase"]): r for r in raw}
    require(len(raw) == 6 and set(by_key) == {(m, p) for m in ("main", "shell") for p in "ABC"},
            "expected one conductor and one shell per phase")
    return by_key


def check(row, archive, tag):
    """Check all independent inputs, phase sequence, total shell current and mesh."""
    source = row["source_run"]
    run = "52111821611" if tag in METAL else "52112051117"
    if source == WIDE:
        run = "52112392582"
    require(row["commit"] == ORIGINS[run] and row["run"] == run and row["attempt"] == "1",
            "unexpected calculation origin")
    ref = archive["job"]
    require(ref["geometry"]["phase_pitch_mm"] == D(str(PITCH[source])), "unexpected pitch")
    settings = dict(ref["solver"], mesh_mm=D(tag) if tag in METAL else 1,
                    external_probe_points_mm=[[0, 1500]])
    if tag == "air2":
        settings["external_air_mesh_mm"] = 125
    require(row["job"] == dict(ref, solver=settings), "operating conditions differ from archive")
    nodes, elements = (int(row["mesh"][k]) for k in ("nodes", "elements"))
    require(elements > nodes > 0, "missing or invalid mesh counts")
    actual, original = regions(row), regions(archive["result"])
    angle = float(tag[3:]) if tag.startswith("arc") else 3.0
    step = math.radians(angle)
    geometry = ref["geometry"]
    current = ref["electrical"]["phase_current_rms_A"]
    require(current == 20000 and ref["electrical"]["mode"] == "bonded", "wrong case")
    balance = 0.0
    for part, key in (("main", "conductor"), ("shell", "shell")):
        d = float(geometry[key + "_outer_diameter_mm"])
        t = float(geometry[key + "_wall_mm"])
        area = math.pi*t*(d-t)*math.sin(step)/step  # two inscribed regular polygons
        net = 0j
        for phase, deg in zip("ABC", (0, -120, 120)):
            r = actual[part, phase]
            require(math.isclose(float(r["area_mm2"]), area, rel_tol=1e-6), "wrong polygon area")
            require(r["P_W_per_m"] > 0 and math.isfinite(r["P_W_per_m"]), "invalid loss")
            if tag == "1":
                require(r["P_W_per_m"] == original[part, phase]["P_W_per_m"], "1 mm replay mismatch")
            i = complex(float(r["I_re_peak_A"]), float(r["I_im_peak_A"]))/math.sqrt(2)
            if part == "main":
                require(abs(i - cmath.rect(current, math.radians(deg))) < 0.05, "wrong imposed current")
            net += i
        require(abs(net) < 0.05, "current imbalance")
        balance = max(balance, abs(net))

    watts = {p: actual["main", p]["P_W_per_m"] + actual["shell", p]["P_W_per_m"] for p in "ABC"}
    # Circuit voltage and current use peak phasors. The model depth is one metre.
    circuits = row["circuits"]
    require(len(circuits) == 4 and {c["circuit"] for c in circuits} ==
            {"phase_1", "phase_2", "phase_3", "bonded_shells"}, "missing circuit")
    input_power = sum(c["V_re_V"]*c["I_re_peak_A"] + c["V_im_V"]*c["I_im_peak_A"]
                      for c in circuits) / D(2)
    power_residual = input_power - sum(watts.values())
    require(abs(power_residual) < D("0.001"), "input power and block losses disagree")
    phase = max(watts, key=watts.get)
    return dict(nodes=nodes, elements=elements, peak_phase=phase,
                power_residual_W_m=power_residual,
                P_A=watts["A"], P_B=watts["B"], P_C=watts["C"], P_max=watts[phase],
                main_at_max=actual["main", phase]["P_W_per_m"],
                shell_at_max=actual["shell", phase]["P_W_per_m"],
                max_current_residual_A_rms=round(balance, 9))


def compare_pairs(archive, results, tag):
    """Enumerate all entry thresholds; an infeasible pair cannot win on width."""
    widths, caps = {}, {}
    for source in SOURCES:
        g = archive[source]["job"]["geometry"]
        r = results[tag, source]
        widths[source] = 2*g["phase_pitch_mm"] + g["shell_outer_diameter_mm"]
        require(widths[source] <= 5000 and g["phase_pitch_mm"]-g["shell_outer_diameter_mm"] >= 100,
                "fixed dimensions violated")
        require(r["P_A"]+r["P_B"]+r["P_C"] <= 2880, "fixed total loss violated")
        caps[source] = r["P_max"]
    scores = {}
    for pair in combinations(SOURCES, 2):
        worst = D(0)
        for limit in sorted(set(caps.values())):
            feasible = {k for k in SOURCES if caps[k] <= limit}
            kept = feasible.intersection(pair)
            if not kept:
                break
            worst = max(worst, min(map(widths.get, kept)) - min(map(widths.get, feasible)))
        else:
            scores[pair] = worst
    value = min(scores.values())
    winners = ["+".join(str(PITCH[k]) for k in pair) for pair in scores if scores[pair] == value]
    return dict(preferred_pitches_mm=" | ".join(winners), worst_excess_width_mm=value)


def summarize(raw):
    archive = {key: load(HERE.parents[1] / "results" / f"run-{key}.json") for key in SOURCES}
    keys = [(tag, source) for tag in CASES for source in (SOURCES if tag in METAL else NARROW)]
    results = {}
    require(len({r["job_id"] for r in raw}) == len(raw), "duplicate job")
    for row in raw:
        tag = row.get("variant", str(row["job"]["solver"]["mesh_mm"]))
        source = row["source_run"]
        require((tag, source) in keys and (tag, source) not in results, "wrong or duplicate case")
        results[tag, source] = check(row, archive[source], tag)
    require(set(results) == set(keys), "incomplete matrix")
    for source in SOURCES:
        sizes = [results[t, source]["elements"] for t in METAL]
        require(all(a < b for a, b in zip(sizes, sizes[1:])), "element count did not increase")
    for tag in CASES:
        left, right = (results[tag, source] for source in NARROW)
        wide = results.get((tag, WIDE))
        comparison = compare_pairs(archive, results, tag) if wide else {}
        diff = left["P_max"] - right["P_max"]
        yield dict(case=tag, h_mm=tag if tag in METAL else "1",
                   arc_deg=tag[3:] if tag.startswith("arc") else "3",
                   air_mm="17.5/22.5/125" if tag == "air2" else "35/45/250",
                   **{f"{k}_{pitch}": v for pitch, result in zip(("1600", "1616p2", "1727p2"), (left, right, wide or {}))
                      for k, v in result.items()},
                   delta_W_m=diff, delta_main_W_m=left["main_at_max"]-right["main_at_max"],
                   delta_shell_W_m=left["shell_at_max"]-right["shell_at_max"],
                   equal_opposite_shift_to_tie_W_m=abs(diff)/2, **comparison)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="print paired results as CSV (losses in W/m)")
    args = parser.parse_args()
    rows = list(summarize(load(HERE / "cases.json")))
    if args.csv:
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    else:
        print("Case       Pmax(1600)  Pmax(1616.2)     delta    main       shell   [W/m]")
        for r in rows:
            print(f"{r['case']:9} {r['P_max_1600']:11.7f} {r['P_max_1616p2']:12.7f} "
                  f"{r['delta_W_m']:11.7f} {r['delta_main_W_m']:10.7f} {r['delta_shell_W_m']:10.7f}")


if __name__ == "__main__":
    main()
