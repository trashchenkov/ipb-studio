"""Read KG OpenFOAM logs without modifying solver inputs or acceptance criteria.

Each logged Courant maximum describes the field before the next deltaT/Time
pair. It is not a recomputation with the newly selected step size.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median


REFERENCE = .25
WINDOW = 20.
COURANT = re.compile(r"Courant Number mean:\s*(\S+)\s+max:\s*(\S+)")
STEP = re.compile(r"(deltaT|Time)\s*=\s*(\S+)")


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"Expected a finite positive value, got {value!r}")
    return number


def parse_log(path):
    """Return (end seconds, selected dt seconds, preceding Co max) per step."""
    digest = hashlib.sha256()
    rows = []
    startup = peak = dt = None
    started = False
    with path.open("rb") as stream:
        for line_no, raw in enumerate(stream, 1):
            digest.update(raw)
            line = raw.strip()
            if not line.startswith((b"Courant Number", b"deltaT", b"Time", b"Starting time loop")):
                continue
            line = line.decode("ascii")
            where = f"{path.name}:{line_no}"
            if line == "Starting time loop":
                if started or rows or dt is not None:
                    raise ValueError(f"{where}: unexpected time loop")
                started, startup, peak = True, peak, None
            elif line.startswith("Courant Number"):
                match = COURANT.fullmatch(line)
                if not match or dt is not None:
                    raise ValueError(f"{where}: malformed or misplaced Courant record")
                mean, current = map(float, match.groups())
                if not (math.isfinite(current) and 0 <= mean <= current):
                    raise ValueError(f"{where}: invalid Courant values")
                if peak is not None:
                    # Headerless extracts can include the extra pre-loop reading.
                    if started or rows or startup is not None:
                        raise ValueError(f"{where}: ambiguous Courant readings")
                    startup = peak
                peak = current
            elif re.match(r"(deltaT|Time)\s*=", line):
                match = STEP.fullmatch(line)
                if not match or peak is None:
                    raise ValueError(f"{where}: malformed step or missing Courant reading")
                value = positive(match[2])
                if match[1] == "deltaT":
                    if dt is not None:
                        raise ValueError(f"{where}: duplicate deltaT")
                    dt = value
                else:
                    if dt is None:
                        raise ValueError(f"{where}: missing deltaT")
                    rows.append((value, dt, peak))
                    dt = peak = None
    if not rows or peak is not None or dt is not None:
        raise ValueError(f"{path.name}: empty or incomplete step history")
    return rows, startup, digest.hexdigest()


def stats(rows, unit):
    steps = [dt / unit for _, dt, _ in rows]
    peaks = [peak for _, _, peak in rows]
    return dict(samples=len(rows), max_logged_Courant=max(peaks),
                steps_above_reference=sum(peak > REFERENCE for peak in peaks),
                min_dt_freefall=min(steps), median_dt_freefall=median(steps),
                max_dt_freefall=max(steps), final_dt_freefall=steps[-1])


def summarize(root):
    root = Path(root)
    raw = (root / "job.json").read_bytes()
    conditions = json.loads(raw)["conditions"]
    unit = positive(conditions["gap_m"]) / positive(conditions["freefall_m_s"])
    logs = sorted(root.glob("solve-*.log"), key=lambda p: positive(p.stem[6:]))
    if not logs:
        raise ValueError(f"{root}: no solve-*.log files")
    all_rows, summaries = [], []
    previous = None
    for path in logs:
        rows, startup, sha = parse_log(path)
        for t, dt, _ in rows:
            # Allow printed time rounding, never count overlapping or missing steps.
            if previous is not None and (t <= previous or not math.isclose(
                    previous + dt, t, rel_tol=1e-10, abs_tol=unit * 1e-9)):
                raise ValueError(f"{path.name}: discontinuous step history at {t}")
            previous = t
        all_rows.extend(rows)
        summaries.append(dict(file=path.name, sha256=sha, excluded_initial_Courant=startup,
                              end_freefall=rows[-1][0] / unit, **stats(rows, unit)))
    start = (all_rows[0][0] - all_rows[0][1]) / unit
    end = all_rows[-1][0] / unit
    if start < -1e-8:
        raise ValueError("Step history begins before time zero")
    window = [row for row in all_rows if row[0] > all_rows[-1][0] - WINDOW * unit]
    return dict(job_sha256=hashlib.sha256(raw).hexdigest(), seconds_per_freefall=unit,
                start_freefall=start, end_freefall=end, logs=summaries,
                full_history=stats(all_rows, unit),
                last_20_freefall=dict(full_window=end - start >= WINDOW - 1e-8, **stats(window, unit)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, action="append", required=True,
                        help="Directory with job.json and solve-*.log. Repeat for distinct case names.")
    parser.add_argument("--out", type=Path, help="Write a new JSON file instead of stdout.")
    args = parser.parse_args()
    roots = {path.resolve().name: path for path in args.root}
    if len(roots) != len(args.root):
        parser.error("Duplicate case directory name")
    result = dict(schema="ipb-kg-courant-log-v1", diagnostic_only=True,
                  sampling="last logged maximum before each deltaT/Time pair",
                  reference_Courant=REFERENCE, cases={k: summarize(p) for k, p in roots.items()})
    text = json.dumps(result, indent=2, allow_nan=False)
    if args.out:
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
