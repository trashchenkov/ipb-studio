"""Synthetic fixtures test orchestration/integrity; they are NOT FEMM results."""
import copy
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import agrawal_study as study
from agrawal_reference import calculate_reference
from agrawal_report import render_html

TEST_SHA = "1234567890abcdef1234567890abcdef12345678"
TEST_RUN_ID = "987654321"


def write_csv(file, headers, rows):
    with file.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)


def synthetic_command_runner(*, fail_mesh=None, factors=None):
    """Only the solver command is replaced. Raw CSV validation runs for real."""
    factors = factors or {4: 1.002, 2: 1.0005, 1: 1.0}
    reference = calculate_reference()
    targets = reference["electromagnetic_targets"]
    geometry = reference["high_precision_geometry"]
    def command_runner(command, *, cwd, log_path=None, timeout=900):
        if command[0] != "node":
            return study.run_command(command, cwd=cwd, log_path=log_path, timeout=timeout)
        directory = Path(command[command.index("--outdir") + 1])
        job = study.read_json(directory / "job.json")
        mesh = job["solver"]["mesh_mm"]
        if mesh == fail_mesh:
            raise RuntimeError("synthetic test failure at mesh " + str(mesh))
        (directory / "case_bonded.lua").write_text("-- SYNTHETIC UNIT TEST FIXTURE; NOT A FEMM RUN\n", encoding="utf-8")
        if log_path:
            Path(log_path).write_text("SYNTHETIC UNIT TEST FIXTURE; NOT A FEMM RUN\n", encoding="utf-8")
        regions, circuits, forces = [], [["bonded_shells", 0, 0, 0, 0, 0, 0]], []
        peak = job["electrical"]["phase_current_rms_A"] * math.sqrt(2)
        for phase, angle in enumerate((0, -120, 120), 1):
            real, imag = peak * math.cos(math.radians(angle)), peak * math.sin(math.radians(angle))
            circuits.append(["phase_" + str(phase), real, imag, 1, 0, 0, 0])
            for region, material in (("main", "conductor"), ("shell", "shell")):
                ratio = 1 if region == "main" else -targets["shell_current_ratio"]
                loss = targets[material + "_loss_W_per_m"] * factors[mesh] * (1 + (phase - 1) * .002)
                regions.append([region, phase, real * ratio, imag * ratio, loss, geometry[material]["cross_section_area_m2"]])
                forces.append([region, phase] + [0] * 12)
        write_csv(directory / "results_bonded.csv", ["region", "phase", "I_re_peak_A", "I_im_peak_A", "P_W_per_m", "area_m2"], regions)
        write_csv(directory / "circuits_bonded.csv", ["circuit", "I_re_peak_A", "I_im_peak_A", "V_re_V", "V_im_V", "flux_re", "flux_im"], circuits)
        force_names = ["Fx_dc_N_per_m", "Fy_dc_N_per_m", "Fx_2f_re_N_per_m", "Fx_2f_im_N_per_m", "Fy_2f_re_N_per_m", "Fy_2f_im_N_per_m",
                       "Fx_wst_dc_N_per_m", "Fy_wst_dc_N_per_m", "Fx_wst_2f_re_N_per_m", "Fx_wst_2f_im_N_per_m", "Fy_wst_2f_re_N_per_m", "Fy_wst_2f_im_N_per_m"]
        write_csv(directory / "forces_bonded.csv", ["region", "phase"] + force_names, forces)
        write_csv(directory / "field_bonded.csv", ["x_mm", "y_mm", "Bx_re_T", "Bx_im_T", "By_re_T", "By_im_T"],
                  ([x, y, .0001 * (1 + x / 120), .00002, -.0002 * (1 + y / 60), .00003]
                   for y in range(61) for x in range(121)))
        study.run_command([sys.executable, str(ROOT / "femm/process.py"), "--dir", str(directory)], cwd=ROOT, timeout=120)
        (directory / "RESULTS.md").write_text("# SYNTHETIC UNIT TEST DATA — NOT FEMM RESULTS\n", encoding="utf-8")
    return command_runner


def make_synthetic_study(directory, *, factors=None):
    """Reusable local fixture for publisher tests; never evidence of a FEMM run."""
    return study.run_study(directory, "synthetic-femm-unused", TEST_SHA, TEST_RUN_ID,
                           command_runner=synthetic_command_runner(factors=factors))


def hashes(directory):
    return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.rglob("*") if p.is_file()}


def rehash_case(directory, mesh):
    manifest = study.read_json(directory / "manifest.json")
    position = list(study.MESHES).index(mesh)
    manifest["completed_cases"][position] = study.case_record(mesh, directory / "cases" / ("mesh-" + str(mesh)))
    study.write_json(directory / "manifest.json", manifest)


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def fixture(self, name="study", **kwargs):
        directory = self.root / name
        make_synthetic_study(directory, **kwargs)
        return directory

    def test_three_case_fixture_verifies_without_changing_any_evidence(self):
        directory = self.fixture()
        before = hashes(directory)
        result = study.verify_study(directory, source_sha=TEST_SHA, run_id=TEST_RUN_ID)
        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["convergence"]["passed"])
        self.assertEqual([case["mesh_mm"] for case in result["cases"]], [4, 2, 1])
        self.assertEqual([case["shell_mesh_mm"] for case in result["cases"]], [2, 2, 1])
        self.assertEqual(len(result["convergence"]["rows"]), 7)
        self.assertEqual(before, hashes(directory))
        html = (directory / "report.html").read_text(encoding="utf-8")
        self.assertIn("cases/mesh-1/ipb_result.json", html)
        self.assertIn("Это не результат расчёта стационарного нагрева", html)

    def test_completed_series_can_fail_the_mesh_criterion_and_still_verify_honestly(self):
        directory = self.fixture(factors={4: 1.3, 2: 1.2, 1: 1.0})
        result = study.verify_study(directory)
        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["convergence"]["passed"])
        self.assertIn("не выполнен", (directory / "report.md").read_text(encoding="utf-8"))

    def test_regional_criterion_detects_redistribution_even_when_total_loss_is_unchanged(self):
        cases = [{"mesh_mm": mesh, "total_loss_W_per_m": 600,
                  "regions": [{"phase": ph, "region": region, "P_W_per_m": 100.0}
                              for ph in "ABC" for region in ("main", "shell")]} for mesh in (2, 1)]
        cases[0]["regions"][0]["P_W_per_m"] += 10
        cases[0]["regions"][1]["P_W_per_m"] -= 10
        verdict = study.convergence(cases)
        self.assertTrue(verdict["rows"][0]["passed"])
        self.assertFalse(verdict["passed"])
        cases[0]["regions"][0]["P_W_per_m"] = 0
        cases[1]["regions"][0]["P_W_per_m"] = .001
        self.assertAlmostEqual(study.convergence(cases)["rows"][1]["relative_change"], .001)

    def test_partial_failure_records_completed_cases_without_a_completed_report(self):
        directory = self.root / "failed"
        with self.assertRaisesRegex(RuntimeError, "mesh 2"):
            study.run_study(directory, "unused", TEST_SHA, TEST_RUN_ID,
                            command_runner=synthetic_command_runner(fail_mesh=2))
        manifest = study.read_json(directory / "manifest.json")
        self.assertEqual(manifest["status"], "failed")
        self.assertEqual([c["mesh_mm"] for c in manifest["completed_cases"]], [4])
        for name in ("study.json", "report.md", "report.html"):
            self.assertFalse((directory / name).exists())
        with self.assertRaisesRegex(ValueError, "not completed"):
            study.verify_study(directory)

    def test_reuse_of_nonempty_directory_preserves_prior_results(self):
        directory = self.fixture()
        before = hashes(directory)
        with self.assertRaisesRegex(ValueError, "not empty"):
            study.run_study(directory, "unused", TEST_SHA, TEST_RUN_ID,
                            command_runner=lambda *args, **kwargs: self.fail("Must not start a solver"))
        self.assertEqual(before, hashes(directory))

    def test_missing_case_and_unsafe_manifest_paths_cannot_verify(self):
        directory = self.fixture()
        manifest = study.read_json(directory / "manifest.json")
        manifest["completed_cases"][0]["path"] = "../../outside"
        study.write_json(directory / "manifest.json", manifest)
        with self.assertRaisesRegex(ValueError, "Unsafe case paths"):
            study.verify_study(directory)
        rehash_case(directory, 4)
        shutil.rmtree(directory / "cases/mesh-1")
        with self.assertRaisesRegex(ValueError, "incomplete case"):
            study.verify_study(directory)

    def test_raw_csv_corruption_is_detected_even_if_manifest_hashes_are_updated(self):
        directory = self.fixture()
        file = directory / "cases/mesh-2/results_bonded.csv"
        with file.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.reader(stream))
        rows[1][4] = str(float(rows[1][4]) + 1)
        write_csv(file, rows[0], rows[1:])
        rehash_case(directory, 2)
        with self.assertRaisesRegex(ValueError, "does not match raw FEMM"):
            study.verify_study(directory)

    def test_job_or_thermal_metadata_changes_are_rejected_with_fresh_hashes(self):
        directory = self.fixture()
        case = directory / "cases/mesh-4"
        result = study.read_json(case / "ipb_result.json")
        result["result"]["thermal"] = {"converged": True}
        study.write_json(case / "ipb_result.json", result)
        rehash_case(directory, 4)
        with self.assertRaisesRegex(ValueError, "Thermal"):
            study.verify_study(directory)
        del result["result"]["thermal"]
        result["job"]["materials"]["conductor_C"] += 1
        study.write_json(case / "ipb_result.json", result)
        study.write_json(case / "job.json", result["job"])
        rehash_case(directory, 4)
        with self.assertRaisesRegex(ValueError, "fixed-temperature job"):
            study.verify_study(directory)

    def test_provenance_and_human_readable_report_must_match_verified_data(self):
        directory = self.fixture()
        with self.assertRaisesRegex(ValueError, "provenance"):
            study.verify_study(directory, source_sha="f" * 40, run_id=TEST_RUN_ID)
        with self.assertRaisesRegex(ValueError, "provenance"):
            study.verify_study(directory, source_sha=TEST_SHA, run_id="1")
        report = directory / "report.html"
        report.write_text(report.read_text(encoding="utf-8").replace("105 °C", "115 °C"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "HTML report"):
            study.verify_study(directory)

    def test_reference_only_never_claims_a_femm_run_and_shows_the_book_heat_deficits(self):
        directory = self.root / "reference"
        result = study.reference_only(directory)
        self.assertEqual(result["status"], "not_run")
        self.assertEqual(result["cases"], [])
        self.assertIsNone(result["convergence"])
        self.assertNotIn("source_sha", result)
        self.assertNotIn("run_id", result)
        self.assertFalse((directory / "manifest.json").exists())
        html = (directory / "report.html").read_text(encoding="utf-8")
        for value in ("не запускался", "13.05", "34.98", "169.94", "2.873e-08", "48 °C", "31/945"):
            self.assertIn(value, html)
        altered = copy.deepcopy(result)
        altered["reference"]["rows"][0]["label_ru"] = '<script>alert("not executable")</script>'
        self.assertNotIn('<script>', render_html(altered))
        self.assertIn('&lt;script&gt;', render_html(altered))

    def test_failed_reference_arithmetic_stops_reference_and_solver_work(self):
        bad = calculate_reference()
        bad["arithmetic_passed"] = False
        with patch.object(study, "calculate_reference", return_value=bad):
            with self.assertRaisesRegex(ValueError, "arithmetic"):
                study.reference_only(self.root / "bad-reference")
            with self.assertRaisesRegex(ValueError, "arithmetic"):
                study.run_study(self.root / "bad-study", "unused", TEST_SHA, TEST_RUN_ID,
                                command_runner=lambda *args, **kwargs: self.fail("Must not start a solver"))
        self.assertFalse((self.root / "bad-study/study.json").exists())

    def test_reference_roundoff_uses_operands_not_the_ulp_of_a_cancellation_residual(self):
        original = calculate_reference()
        def change_radiation(value):
            changed = copy.deepcopy(original)
            rows = {row["id"]: row for row in changed["rows"]}
            radiation = rows["shell_radiation_W_per_ft"]
            radiation["calculated_value"] = value
            radiation["absolute_difference"] = abs(value - radiation["book_value"])
            radiation["passed"] = radiation["absolute_difference"] <= radiation["tolerance"]
            total = value + rows["shell_convection_W_per_ft"]["calculated_value"]
            # The printed-total row uses printed rounded terms. Only the
            # separately labelled unrounded total follows this primary drift.
            terms = changed["totals"]["unrounded_term_sums"]
            terms["shell_dissipation_W_per_ft"] = total
            terms["overall_deficit_W_per_ft"] = terms["total_generated_W_per_ft"] - total
            changed["arithmetic_passed"] = all(row["passed"] for row in changed["rows"])
            return changed
        value = next(row["calculated_value"] for row in original["rows"] if row["id"] == "shell_radiation_W_per_ft")
        study.verify_reference(change_radiation(math.nextafter(value, math.inf)), original)
        with self.assertRaisesRegex(ValueError, "Derived value mismatch"):
            study.verify_reference(change_radiation(value * 1.000001), original)
        for field in ("book_value", "tolerance", "rho20"):
            with self.subTest(field=field):
                changed = copy.deepcopy(original)
                if field == "rho20":
                    materials = changed["inputs"]["given"]["materials"]
                    materials["rho20_ohm_m"] = math.nextafter(materials["rho20_ohm_m"], math.inf)
                else:
                    changed["rows"][0][field] = math.nextafter(changed["rows"][0][field], math.inf)
                with self.assertRaisesRegex(ValueError, "(printed|source) data mismatch"):
                    study.verify_reference(changed, original)

    def test_current_roundoff_preserves_derived_percent_but_not_a_material_current_edit(self):
        directory = self.fixture()
        original = study.read_json(directory / "study.json")
        def change_current(value):
            changed = copy.deepcopy(original)
            row = changed["cases"][0]["regions"][0]
            row["current_rms_A"] = value
            row["current_difference_percent"] = study.percent_difference(value, row["book_current_rms_A"])
            row["effective_skin_ratio"] = row["P_W_per_m"] / (value * value * row["Rdc_ohm_per_m"])
            return changed
        value = original["cases"][0]["regions"][0]["current_rms_A"]
        changed = change_current(math.nextafter(value, math.inf))
        study.write_reports(directory, changed)
        study.verify_study(directory)
        with self.assertRaisesRegex(ValueError, "Derived value mismatch"):
            study.compare_study(change_current(value * 1.000001), original)


if __name__ == "__main__":
    unittest.main()
