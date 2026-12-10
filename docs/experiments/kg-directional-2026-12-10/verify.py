"""Recompute the four logged step histories offline. Optionally verify their source ZIP."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "femm"))
from kg_courant_log import summarize

ZIP_SHA = "1bca51cfb87090fc436b9f43fa76e9bb522ae67063c6c29e09c6688b2a7b0146"
STEPS_SHA = "3619e58d7605dab30b9105e82e6fcf6c514c2e83f6852b89e2b41f803b1ac247"
LEVELS = ("radial", "angular")
FILES = ("solve-0.15.log", "solve-0.3.log")


def check(ok, label):
    if not ok:
        raise ValueError(label)


def fixture(name):
    return (HERE / name).read_bytes().replace(b"\r\n", b"\n")


def verify(work, archive):
    replay = json.loads(fixture("replay.json"))
    source = replay["artifact"]
    check(source["id"] == 16418845095 and source["digest"] == "sha256:" + ZIP_SHA, "Wrong artifact")
    raw, lines = fixture("smoke.json"), fixture("steps.json")
    check(sha256(raw).hexdigest() == replay["smoke_sha256"], "Changed smoke summary")
    check(sha256(lines).hexdigest() == STEPS_SHA, "Changed log extracts")
    smoke, excerpts = json.loads(raw), json.loads(lines)
    check(set(excerpts) == {f"{level}/{name}" for level in LEVELS for name in FILES}, "Wrong log set")
    check(not smoke["stationary_check_included"] and not replay["stationary_check_included"], "Wrong scope")
    expected = json.loads(fixture("courant.json"))
    check(expected["diagnostic_only"] and expected["reference_Courant"] == .25, "Wrong Courant reference")
    if archive:
        check(archive.read("smoke.json") == raw, "Different smoke summary in ZIP")
    for level in LEVELS:
        root = work / level
        root.mkdir()
        grid = smoke["grids"][level]
        job = (json.dumps(grid["job"], ensure_ascii=False, indent=2) + "\n").encode()
        (root / "job.json").write_bytes(job)
        if archive:
            check(archive.read(level + "/job.json") == job, "Different job in ZIP")
        reference = expected["cases"][level]
        audit = replay["grids"][level]
        anchor = grid["stages"][1]["pressure_anchor"]
        check(anchor["new_reference_Pa"] == anchor["saved_cell_pressure_Pa"] == audit["restart_pressure_Pa"],
              "Different pressure reference")
        for i, name in enumerate(FILES):
            key = f"{level}/{name}"
            info = reference["logs"][i]
            stage = audit["stages"][i]
            check(info["file"] == name and info["sha256"] == stage["solve_log_sha256"], key)
            check(info["samples"] == stage["steps"] and info["max_logged_Courant"] == stage["max_logged_Courant"], key)
            if archive:
                data = archive.read(key)
                check(sha256(data).hexdigest() == info["sha256"], key)
                kept = ("Courant Number", "Starting time loop", "deltaT =", "Time =")
                check([s for s in data.decode().splitlines() if s.startswith(kept)] == excerpts[key], key)
            else:
                data = ("\n".join(excerpts[key]) + "\n").encode()
            (root / name).write_bytes(data)
        result = summarize(root)
        if not archive:
            # An extract has a different digest from the complete solver log.
            for row in (result, reference):
                for log in row["logs"]:
                    del log["sha256"]
        check(result == reference, "Different step statistics for " + level)
        history = result["full_history"]
        print(level, history["samples"], "steps,", history["steps_above_reference"],
              "above 0.25, max logged Co", history["max_logged_Courant"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="Original GitHub artifact 16418845095")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if args.zip:
            data = args.zip.read_bytes()
            check(sha256(data).hexdigest() == ZIP_SHA, "Wrong ZIP digest")
            with ZipFile(io.BytesIO(data)) as archive:
                verify(Path(tmp), archive)
            print("Original ZIP and all four log extracts verified.")
        else:
            verify(Path(tmp), None)
            print("Committed extracts verified without the original ZIP.")
