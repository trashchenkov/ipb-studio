#!/usr/bin/env python3
"""Reproducible Agrawal 31.1 reference and fixed-temperature FEMM mesh study.

Production runs execute the existing FEMM runner; tests inject a command runner
and explicitly synthetic CSV fixtures. Verification never changes the evidence.
"""
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from datetime import datetime, timezone

from agrawal_reference import calculate_reference, build_femm_job
from agrawal_report import render_html, render_markdown

ROOT = Path(__file__).resolve().parents[1]
MESHES = (4, 2, 1)
CASE_FILES = ("job.json", "ipb_result.json", "case_bonded.lua", "RESULTS.md",
              "results_bonded.csv", "circuits_bonded.csv", "forces_bonded.csv", "field_bonded.csv")
MANIFEST_SCHEMA = "ipb-agrawal-study-manifest-v1"
STUDY_SCHEMA = "ipb-agrawal-study-v1"
CONVERGENCE_LIMIT = 0.01
LOSS_FLOOR_W_PER_M = 1.0


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_json(value):
    if isinstance(value, float):
        require(math.isfinite(value), "Non-finite JSON number")
    elif isinstance(value, dict):
        for item in value.values():
            checked_json(item)
    elif isinstance(value, list):
        for item in value:
            checked_json(item)
    return value


def read_json(file):
    return checked_json(json.loads(Path(file).read_text(encoding="utf-8-sig")))


def write_text(file, value):
    file = Path(file)
    temporary = file.with_name(file.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(value)
    temporary.replace(file)


def write_json(file, value):
    write_text(file, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def exact_equal(actual, expected):
    """Exact JSON values; equivalent int/float values are allowed, bool is not numeric."""
    if type(actual) is bool or type(expected) is bool:
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)):
        return type(actual) in (int, float) and math.isfinite(actual) and actual == expected
    if isinstance(expected, dict):
        return isinstance(actual, dict) and actual.keys() == expected.keys() and all(exact_equal(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(exact_equal(a, b) for a, b in zip(actual, expected))
    return type(actual) is type(expected) and actual == expected


def compare_derived(actual, expected, location="study"):
    """Only arithmetic replay tolerates a few ULPs between Windows and Linux."""
    if isinstance(expected, float):
        require(type(actual) in (int, float) and math.isfinite(actual), "Invalid derived number: " + location)
        require(abs(actual - expected) <= 8 * max(math.ulp(actual), math.ulp(expected)), "Derived value mismatch: " + location)
    elif isinstance(expected, dict):
        require(isinstance(actual, dict) and actual.keys() == expected.keys(), "Object mismatch: " + location)
        for key, value in expected.items():
            compare_derived(actual[key], value, location + "." + key)
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(actual) == len(expected), "Array mismatch: " + location)
        for i, (a, b) in enumerate(zip(actual, expected)):
            compare_derived(a, b, location + "[" + str(i) + "]")
    else:
        require(exact_equal(actual, expected), "Value mismatch: " + location)


def provenance(source_sha, run_id):
    require(isinstance(source_sha, str) and re.fullmatch(r"[0-9a-fA-F]{40}", source_sha), "source_sha must be a full 40-character Git commit SHA")
    require(isinstance(run_id, str) and re.fullmatch(r"[1-9][0-9]*", run_id), "run_id must be a positive decimal string")
    return source_sha.lower(), run_id


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def checked_reference():
    reference = calculate_reference()
    require(reference.get("arithmetic_passed") is True, "Book reference arithmetic no longer reproduces the printed values within its stated tolerances")
    return reference


def verify_reference(saved, current):
    require(isinstance(saved, dict) and saved.keys() == current.keys(), "Reference schema mismatch")
    for key in ("schema", "source", "inputs", "assumptions", "electromagnetic_targets"):
        require(exact_equal(saved[key], current[key]), "Reference source data mismatch: " + key)
    compare_derived(saved["high_precision_geometry"], current["high_precision_geometry"], "reference.geometry")
    require(len(saved["rows"]) == len(current["rows"]), "Reference row count mismatch")
    for row, expected in zip(saved["rows"], current["rows"]):
        require(row.keys() == expected.keys(), "Reference row fields mismatch")
        for key in row:
            if key not in ("calculated_value", "absolute_difference", "passed"):
                require(exact_equal(row[key], expected[key]), "Reference printed data mismatch: " + key)
        compare_derived(row["calculated_value"], expected["calculated_value"], "reference." + row["id"])
        # Comparing ULPs of a small residual would amplify harmless rounding
        # in its much larger operands. Recompute it from the saved operands.
        difference = abs(row["calculated_value"] - row["book_value"])
        compare_derived(row["absolute_difference"], difference, "reference.difference")
        require(row["passed"] is (difference <= row["tolerance"]), "Reference row verdict mismatch")
    require(saved["arithmetic_passed"] is all(row["passed"] for row in saved["rows"]), "Reference arithmetic verdict mismatch")
    require(saved["arithmetic_passed"] is True, "Saved reference arithmetic failed")
    def balances(value_key):
        values = {row["id"]: row[value_key] for row in saved["rows"]}
        pc, ps, sun = (values[key + "_W_per_ft"] for key in ("conductor_loss", "shell_loss", "solar_heat"))
        rc, co, ci, rs, so = (values[key + "_W_per_ft"] for key in ("conductor_radiation", "conductor_outer_convection", "conductor_inner_convection", "shell_radiation", "shell_convection"))
        closed, shell = rc + co, rs + so
        conductor, generated = closed + ci, pc + ps + sun
        return {"total_generated_W_per_ft": generated, "conductor_dissipation_W_per_ft": conductor,
                "shell_dissipation_W_per_ft": shell, "conductor_deficit_W_per_ft": pc - conductor,
                "overall_deficit_W_per_ft": generated - shell, "closed_tube_conductor_dissipation_W_per_ft": closed,
                "closed_tube_conductor_deficit_W_per_ft": pc - closed}
    totals = balances("book_value")
    for key, value in totals.items():
        compare_derived(saved["totals"].get(key), value, "reference.totals." + key)
    compare_derived(saved["totals"].get("unrounded_term_sums"), balances("calculated_value"), "reference.unrounded_totals")
    for key in set(current["totals"]) - set(totals) - {"unrounded_term_sums"}:
        require(exact_equal(saved["totals"].get(key), current["totals"][key]), "Reference interpretation mismatch: " + key)
    require(saved["totals"].keys() == current["totals"].keys(), "Reference total fields mismatch")


def compare_study(saved, expected):
    require(exact_equal(saved.get("reference"), expected["reference"]), "Study/reference.json mismatch")
    checked = copy.deepcopy(saved)
    require(isinstance(saved.get("cases"), list) and len(saved["cases"]) == len(expected["cases"]), "Study case count mismatch")
    for case, normalized, expected_case in zip(saved["cases"], checked["cases"], expected["cases"]):
        require(isinstance(case.get("regions"), list) and len(case["regions"]) == 6, "Expected six region summaries")
        for row, normalized_row, expected_row in zip(case["regions"], normalized["regions"], expected_case["regions"]):
            for key, value, book in (("current_difference_percent", "current_rms_A", "book_current_rms_A"),
                                     ("loss_difference_percent", "P_W_per_m", "book_loss_W_per_m")):
                compare_derived(row.get(key), percent_difference(row[value], row[book]), key)
                normalized_row[key] = expected_row[key]
        key = "total_loss_difference_percent"
        compare_derived(case.get(key), percent_difference(case["total_loss_W_per_m"], case["book_total_loss_W_per_m"]), key)
        normalized[key] = expected_case[key]
    compare_derived(saved.get("convergence"), convergence(saved["cases"]), "convergence from saved losses")
    checked["convergence"] = expected["convergence"]
    compare_derived(checked, expected)


def fresh_directory(directory):
    directory = Path(directory)
    require(not directory.is_symlink(), "Output directory must not be a symbolic link")
    require(not directory.exists() or directory.is_dir(), "Output path is not a directory")
    require(not directory.exists() or not any(directory.iterdir()), "Output directory is not empty; choose a fresh directory")
    directory.mkdir(parents=True, exist_ok=True)
    return directory.resolve()


def run_command(command, *, cwd, log_path=None, timeout=900):
    # No shell and no interpolated command strings. The Node runner manages
    # its own FEMM timeout; this outer bound also covers a stalled launcher.
    process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               start_new_session=os.name != "nt")
    try:
        output, _ = process.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15, check=False)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        output, _ = process.communicate()
        if log_path:
            Path(log_path).write_bytes(output)
        raise
    if log_path:
        Path(log_path).write_bytes(output)
    require(process.returncode == 0, "Command failed (exit " + str(process.returncode) + "): " +
            str(command[0]) + "\n" + output.decode("utf-8", errors="replace")[-3000:])


def file_hashes(directory):
    hashes = {}
    for name in CASE_FILES:
        file = directory / name
        require(file.is_file() and not file.is_symlink(), "Missing or unsafe evidence file: " + str(file))
        hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest()
    return hashes


def case_record(mesh, directory):
    relative = "cases/mesh-" + str(mesh)
    return {"mesh_mm": mesh, "path": relative, "result_path": relative + "/ipb_result.json", "sha256": file_hashes(directory)}


def verify_case(directory, mesh, command_runner=run_command):
    expected = build_femm_job(mesh)
    job = read_json(directory / "job.json")
    result = read_json(directory / "ipb_result.json")
    require(exact_equal(job, expected), "Unexpected fixed-temperature job at mesh " + str(mesh))
    require(exact_equal(result.get("job"), expected), "Result job mismatch at mesh " + str(mesh))
    require(result.get("schema") == "ipb-femm-result-v2", "Unexpected FEMM result schema")
    require("requested_job" not in result and "thermal" not in result and "thermal" not in result.get("result", {}), "Thermal or requested_job metadata is not permitted in the fixed-temperature study")
    require("fault_case" not in job and "thermal" not in job and "fault_phasors_rms_A" not in job["electrical"], "Fault/coupled jobs are not permitted")
    file_hashes(directory)
    command_runner([sys.executable, str(ROOT / "femm/process.py"), "--dir", str(directory), "--check-only"], cwd=ROOT, timeout=120)
    return result


def percent_difference(value, reference):
    return 100 * (value - reference) / reference if reference else None


def summarize_case(mesh, result, reference):
    targets = reference["electromagnetic_targets"]
    precision = reference["high_precision_geometry"]
    rows = []
    for phase in "ABC":
        for region, material in (("main", "conductor"), ("shell", "shell")):
            raw = next(r for r in result["result"]["regions"] if r["region"] == region and r["phase"] == phase)
            current = math.hypot(raw["I_re_peak_A"], raw["I_im_peak_A"]) / math.sqrt(2)
            resistance = precision[material]["Rdc_at_temperature_ohm_per_m"]
            ratio = raw["P_W_per_m"] / (current * current * resistance) if current > 0 else None
            book_current = result["job"]["electrical"]["phase_current_rms_A"] if region == "main" else targets["shell_current_rms_A"]
            book_loss = targets[material + "_loss_W_per_m"]
            rows.append({"phase": phase, "region": region, "P_W_per_m": raw["P_W_per_m"],
                         "current_rms_A": current, "Rdc_ohm_per_m": resistance,
                         "effective_skin_ratio": ratio, "book_skin_ratio": targets[material + "_skin_effect_ratio"],
                         "book_loss_W_per_m": book_loss, "book_current_rms_A": book_current,
                         "loss_difference_percent": percent_difference(raw["P_W_per_m"], book_loss),
                         "current_difference_percent": percent_difference(current, book_current)})
    total = sum(row["P_W_per_m"] for row in rows)
    return {"mesh_mm": mesh, "shell_mesh_mm": min(mesh, 2), "path": "cases/mesh-" + str(mesh),
            "result_path": "cases/mesh-" + str(mesh) + "/ipb_result.json", "regions": rows,
            "total_loss_W_per_m": total, "book_total_loss_W_per_m": targets["total_loss_three_phase_W_per_m"],
            "total_loss_difference_percent": percent_difference(total, targets["total_loss_three_phase_W_per_m"])}


def convergence(cases):
    coarse = next(case for case in cases if case["mesh_mm"] == 2)
    fine = next(case for case in cases if case["mesh_mm"] == 1)
    rows = []
    pairs = [("total", "Суммарные потери", coarse["total_loss_W_per_m"], fine["total_loss_W_per_m"])]
    for phase in "ABC":
        for region in ("main", "shell"):
            a = next(row for row in coarse["regions"] if row["phase"] == phase and row["region"] == region)
            b = next(row for row in fine["regions"] if row["phase"] == phase and row["region"] == region)
            label = ("Проводник " if region == "main" else "Оболочка ") + phase
            pairs.append((region + "_" + phase, label, a["P_W_per_m"], b["P_W_per_m"]))
    for key, label, p2, p1 in pairs:
        change = abs(p1 - p2) / max(abs(p1), abs(p2), LOSS_FLOOR_W_PER_M)
        rows.append({"id": key, "label_ru": label, "coarse_W_per_m": p2, "fine_W_per_m": p1,
                     "relative_change": change, "passed": change <= CONVERGENCE_LIMIT})
    return {"from_mesh_mm": 2, "to_mesh_mm": 1, "criterion_relative": CONVERGENCE_LIMIT,
            "loss_reference_floor_W_per_m": LOSS_FLOOR_W_PER_M,
            "definition": "abs(P1-P2)/max(abs(P1),abs(P2),1 W/m)",
            "passed": all(row["passed"] for row in rows), "rows": rows}


def build_study(reference, results=None, manifest=None):
    cases = [summarize_case(mesh, results[mesh], reference) for mesh in MESHES] if results else []
    value = {"schema": STUDY_SCHEMA, "status": "completed" if results else "not_run", "reference": reference,
             "settings": {"temperature_mode": "prescribed", "conductor_C": 105, "shell_C": 95,
                          "shell_connection": "bonded", "frequency_hz": 50, "phase_current_rms_A": 20000,
                          "meshes_mm": list(MESHES), "shell_mesh_rule": "min(mesh_mm,2)",
                          "air_mesh_mm": {"inside_conductor": 35, "coaxial_gap": 45, "outside": 250},
                          "arc_max_degrees": 3, "outer_radius_mm": 12000},
             "cases": cases, "convergence": convergence(cases) if cases else None}
    if manifest:
        for key in ("source_sha", "run_id", "started_at", "finished_at"):
            value[key] = manifest[key]
    return value


def write_reports(directory, study):
    write_json(directory / "study.json", study)
    write_text(directory / "report.md", render_markdown(study))
    write_text(directory / "report.html", render_html(study))


def reference_only(directory):
    directory = fresh_directory(directory)
    reference = checked_reference()
    write_json(directory / "reference.json", reference)
    study = build_study(reference)
    write_reports(directory, study)
    return study


def run_study(directory, femm_exe, source_sha, run_id, *, command_runner=run_command):
    source_sha, run_id = provenance(source_sha, run_id)
    directory = fresh_directory(directory)
    manifest = {"schema": MANIFEST_SCHEMA, "status": "running", "source_sha": source_sha, "run_id": run_id,
                "planned_meshes_mm": list(MESHES), "completed_cases": [], "started_at": now()}
    write_json(directory / "manifest.json", manifest)
    try:
        reference = checked_reference()
        write_json(directory / "reference.json", reference)
        results = {}
        for mesh in MESHES:
            case = directory / "cases" / ("mesh-" + str(mesh))
            case.mkdir(parents=True)
            write_json(case / "job.json", build_femm_job(mesh))
            command_runner(["node", str(ROOT / "femm/run.js"), "--job", str(case / "job.json"),
                            "--outdir", str(case), "--femm-exe", str(femm_exe), "--python", sys.executable],
                           cwd=ROOT, log_path=case / "runner.log", timeout=900)
            results[mesh] = verify_case(case, mesh, command_runner)
            manifest["completed_cases"].append(case_record(mesh, case))
            write_json(directory / "manifest.json", manifest)
        manifest.update(status="completed", finished_at=now())
        study = build_study(reference, results, manifest)
        write_reports(directory, study)
        # Publication requires this final marker and successful independent
        # verification; a finished set of cases is distinct from its mesh gate.
        write_json(directory / "manifest.json", manifest)
        return study
    except BaseException as error:
        for name in ("study.json", "report.md", "report.html"):
            for suffix in ("", ".tmp"):
                file = directory / (name + suffix)
                if file.exists():
                    file.unlink()
        manifest.update(status="failed", finished_at=now(), error={"type": type(error).__name__, "message": str(error) or type(error).__name__})
        write_json(directory / "manifest.json", manifest)
        raise


def verify_study(directory, *, source_sha=None, run_id=None, command_runner=run_command):
    directory = Path(directory)
    require(directory.is_dir() and not directory.is_symlink(), "Study directory is missing or unsafe")
    require(not any(p.is_symlink() for p in directory.rglob("*")), "Study evidence must not contain symbolic links")
    manifest = read_json(directory / "manifest.json")
    require(isinstance(manifest, dict) and manifest.get("schema") == MANIFEST_SCHEMA and manifest.get("status") == "completed", "Study is not completed")
    provenance(manifest.get("source_sha"), manifest.get("run_id"))
    if source_sha is not None or run_id is not None:
        expected_sha, expected_id = provenance(source_sha, run_id)
        require(manifest["source_sha"] == expected_sha and manifest["run_id"] == expected_id, "Study provenance does not match the requested GitHub run")
    for key in ("started_at", "finished_at"):
        require(isinstance(manifest.get(key), str) and manifest[key].endswith("Z"), "Missing UTC study timestamp: " + key)
        datetime.fromisoformat(manifest[key].replace("Z", "+00:00"))
    require(manifest["finished_at"] >= manifest["started_at"], "Study timestamps are reversed")
    require(exact_equal(manifest.get("planned_meshes_mm"), list(MESHES)), "Unexpected planned mesh set")
    completed = manifest.get("completed_cases")
    require(isinstance(completed, list) and len(completed) == len(MESHES), "Study must contain all three completed cases")
    require((directory / "cases").is_dir(), "Missing cases directory")
    require({p.name for p in (directory / "cases").iterdir()} == {"mesh-" + str(m) for m in MESHES}, "Unexpected or incomplete case directories")
    results = {}
    for mesh, saved in zip(MESHES, completed):
        case = directory / "cases" / ("mesh-" + str(mesh))
        require(exact_equal(saved, case_record(mesh, case)), "Unsafe case paths, changed files or incomplete manifest at mesh " + str(mesh))
        results[mesh] = verify_case(case, mesh, command_runner)
    reference = read_json(directory / "reference.json")
    verify_reference(reference, checked_reference())
    expected = build_study(reference, results, manifest)
    saved = read_json(directory / "study.json")
    compare_study(saved, expected)
    # Render from verified saved numbers to retain the producing platform's
    # final decimal rounding, while rejecting any changes to the actual report.
    require((directory / "report.md").read_text(encoding="utf-8") == render_markdown(saved), "Markdown report does not match verified study data")
    require((directory / "report.html").read_text(encoding="utf-8") == render_html(saved), "HTML report does not match verified study data")
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--outdir", required=True, type=Path)
    run.add_argument("--femm-exe", required=True)
    run.add_argument("--source-sha", required=True)
    run.add_argument("--run-id", required=True)
    reference = commands.add_parser("reference")
    reference.add_argument("--outdir", required=True, type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("--dir", "--outdir", dest="directory", required=True, type=Path)
    verify.add_argument("--source-sha")
    verify.add_argument("--run-id")
    args = parser.parse_args()
    if args.command == "run":
        result = run_study(args.outdir, args.femm_exe, args.source_sha, args.run_id)
    elif args.command == "reference":
        result = reference_only(args.outdir)
    else:
        result = verify_study(args.directory, source_sha=args.source_sha, run_id=args.run_id)
    print("Agrawal 31.1: " + result["status"] + ("; mesh loss criterion: " + ("PASS" if result["convergence"]["passed"] else "FAIL") if result["convergence"] else "; FEMM not run"))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
