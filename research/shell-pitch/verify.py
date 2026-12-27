"""Recompute the four phase-loss budgets from FEMM CSV files, without FEMM."""
import cmath
import csv
import json
import math
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
PITCH = (1600, 1727.2)
MODES = ("bonded", "isolated")


def check(ok, where):
    if not ok:
        raise ValueError(where)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def peak(row, symbol):
    unit = "peak_A" if symbol == "I" else "V"
    return complex(float(row[f"{symbol}_re_{unit}"]), float(row[f"{symbol}_im_{unit}"]))


def evaluate(mode, pitch):
    path = HERE / f"{mode}-{pitch}"
    job = json.loads((path / "job.json").read_text(encoding="utf-8"))
    g, e, s = job["geometry"], job["electrical"], job["solver"]
    check(g["phase_pitch_mm"] == pitch and e["mode"] == mode, path)
    check(e["phase_current_rms_A"] == 20000 and e["frequency_hz"] == 50, path)
    check(s["mesh_mm"] == 1 and s["outer_radius_mm"] == 12000, path)
    mesh, = rows(path / f"mesh_{mode}.csv")
    raw = rows(path / f"results_{mode}.csv")
    metal = {(r["region"], int(r["phase"])): r for r in raw}
    check(len(raw) == len(metal) == 6, f"Region count in {path}")
    phase = []
    shells = []
    for k in (1, 2, 3):
        bus = metal["main", k]
        shell = metal["shell", k]
        target = 20000 * cmath.exp(-2j * math.pi * (k - 1) / 3)
        check(abs(peak(bus, "I") / math.sqrt(2) - target) < .001, f"Main current in {path}")
        shells.append(peak(shell, "I") / math.sqrt(2))
        losses = [Decimal(r["P_W_per_m"]) for r in (bus, shell)]
        check(all(p.is_finite() and p > 0 for p in losses), f"Invalid loss in {path}")
        phase.append(sum(losses))
    residual = abs(sum(shells)) if mode == "bonded" else max(map(abs, shells))
    check(residual < .001, f"Shell current constraint in {path}")

    # FEMM exports peak phasors. The planar problem represents one metre.
    circuits = rows(path / f"circuits_{mode}.csv")
    expected = {f"phase_{k}" for k in (1, 2, 3)}
    expected |= {"bonded_shells"} if mode == "bonded" else {f"isolated_shell_{k}" for k in (1, 2, 3)}
    check(len(circuits) == len(expected) and {r["circuit"] for r in circuits} == expected, path)
    source = sum((peak(r, "V") * peak(r, "I").conjugate()).real / 2 for r in circuits)
    error = source - float(sum(phase))
    check(abs(error) < .001, f"Power balance in {path}")
    return job, mesh, phase, error, residual


def main():
    cases = {(mode, pitch): evaluate(mode, pitch) for mode in MODES for pitch in PITCH}
    # The two isolated jobs must match exactly after restoring the pitch.
    reference = cases["isolated", PITCH[1]][0]
    check(reference["geometry"] == dict(
        conductor_outer_diameter_mm=951.5, conductor_wall_mm=10.9,
        shell_outer_diameter_mm=1498.6, shell_wall_mm=6.86,
        phase_pitch_mm=1727.2, display_length_m=8), "Not the circular row")
    check(reference["materials"] == dict(
        rho20_ohm_m=2.826e-8, alpha_per_K=0.00403, conductor_C=105, shell_C=95),
        "Wrong metal properties")
    check(len(reference["solver"]["external_probe_points_mm"]) == 72, "Expected 72 probes")
    for (mode, pitch), (job, mesh, phase, error, residual) in cases.items():
        check(mesh == cases["isolated", pitch][1], "Different mesh counts at the same pitch")
        normalized = json.loads(json.dumps(job))
        normalized["geometry"]["phase_pitch_mm"] = PITCH[1]
        normalized["electrical"]["mode"] = "isolated"
        if mode == "bonded" and pitch == 1600:
            # One field sample instead of 72, taken only after mi_loadsolution().
            probes = normalized["solver"]
            check(probes["external_probe_points_mm"] == [[0, 1500]], "Unexpected monitor")
            probes["external_probe_points_mm"] = reference["solver"]["external_probe_points_mm"]
        check(normalized == reference, f"Other input difference in {mode} at {pitch}")
        peak_phase = "ABC"[phase.index(max(phase))]
        print(f"{mode} {pitch} mm | A B C:", *(f"{p:.7f}" for p in phase),
              f"| sum {sum(phase):.7f} | max {peak_phase} {max(phase):.7f}",
              f"| power residual {error:+.8f} W/m | shell residual {residual:.3g} A")
    for mode in MODES:
        left, right = (cases[mode, pitch][2] for pitch in PITCH)
        print(f"{mode} | 1727.2 minus 1600 mm | sum {sum(right)-sum(left):+.7f}",
              f"| max {max(right)-max(left):+.7f} W/m")


if __name__ == "__main__":
    main()
