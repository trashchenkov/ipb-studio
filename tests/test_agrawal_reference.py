"""Book-number, unit and fixed-temperature contract checks for Agrawal 31.1."""

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("agrawal_reference", ROOT / "femm/agrawal_reference.py")
REFERENCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REFERENCE)


class AgrawalReferenceTests(unittest.TestCase):
    def test_eight_heat_terms_match_independently_checked_book_arithmetic(self):
        report = REFERENCE.calculate_reference()
        rows = {row["id"]: row for row in report["rows"]}
        # Independent calculations from the printed substitutions on pp. 31/946-948.
        checks = {
            "conductor_loss_W_per_ft": (149.22, 149.2264),
            "shell_loss_W_per_ft": (136.67, 136.6726032),
            "solar_heat_W_per_ft": (512.98, 512.98494),
            "conductor_radiation_W_per_ft": (91.92, 91.91525901208246),
            "conductor_outer_convection_W_per_ft": (22.32, 22.320737662841346),
            "conductor_inner_convection_W_per_ft": (21.93, 21.93537275016929),
            "shell_radiation_W_per_ft": (411.76, 411.76018860098407),
            "shell_convection_W_per_ft": (217.17, 217.16753712895445),
        }
        for identifier, (printed, calculated) in checks.items():
            with self.subTest(identifier=identifier):
                self.assertEqual(rows[identifier]["book_value"], printed)
                self.assertAlmostEqual(rows[identifier]["calculated_value"], calculated, places=9)
                self.assertTrue(rows[identifier]["passed"])
                self.assertEqual(rows[identifier]["tolerance"], .01)
        self.assertEqual(report["schema"], "ipb-agrawal-reference-v1")
        self.assertTrue(report["arithmetic_passed"])
        self.assertTrue(all(row["passed"] for row in report["rows"]))
        self.assertEqual(len(rows), len(report["rows"]))
        json.dumps(report, allow_nan=False)

    def test_expected_heat_deficits_are_not_reported_as_arithmetic_failure(self):
        totals = REFERENCE.calculate_reference()["totals"]
        for field, expected in {
            "total_generated_W_per_ft": 798.87,
            "conductor_dissipation_W_per_ft": 136.17,
            "shell_dissipation_W_per_ft": 628.93,
            "conductor_deficit_W_per_ft": 13.05,
            "overall_deficit_W_per_ft": 169.94,
            "closed_tube_conductor_dissipation_W_per_ft": 114.24,
            "closed_tube_conductor_deficit_W_per_ft": 34.98,
        }.items():
            with self.subTest(field=field):
                self.assertAlmostEqual(totals[field], expected, places=10)
        self.assertFalse(totals["cooling_sufficient_at_specified_temperatures"])
        self.assertFalse(totals["thermal_equilibrium_was_solved"])
        self.assertNotEqual(
            totals["unrounded_term_sums"]["total_generated_W_per_ft"],
            totals["total_generated_W_per_ft"],
        )

    def test_electromagnetic_targets_are_per_phase_with_explicit_three_phase_total(self):
        targets = REFERENCE.calculate_reference()["electromagnetic_targets"]
        self.assertAlmostEqual(targets["conductor_loss_W_per_m"], 489.56692913385825, places=10)
        self.assertAlmostEqual(targets["shell_loss_W_per_m"], 448.3923884514435, places=10)
        self.assertAlmostEqual(targets["total_loss_three_phase_W_per_m"], 2813.8779527559054, places=9)
        self.assertEqual(targets["shell_current_rms_A"], 19600)
        self.assertEqual(targets["conductor_skin_effect_ratio"], 1.03)
        self.assertEqual(targets["shell_skin_effect_ratio"], 1.005)

    def test_geometry_conversion_materials_and_no_thermal_or_assumed_shell_current_injection(self):
        jobs = [REFERENCE.build_femm_job(mesh) for mesh in (4, 2, 1)]
        for job, mesh in zip(jobs, (4, 2, 1)):
            with self.subTest(mesh=mesh):
                self.assertEqual(job["schema"], "ipb-femm-job-v1")
                for field, value in {
                    "conductor_outer_diameter_mm": 951.484,
                    "conductor_wall_mm": 10.922,
                    "shell_outer_diameter_mm": 1498.6,
                    "shell_wall_mm": 6.858,
                    "phase_pitch_mm": 1727.2,
                }.items():
                    self.assertAlmostEqual(job["geometry"][field], value, places=10)
                self.assertEqual(job["materials"], {
                    "rho20_ohm_m": 2.873e-8, "alpha_per_K": .00396,
                    "conductor_C": 105, "shell_C": 95,
                })
                self.assertEqual(job["electrical"], {
                    "frequency_hz": 50, "phase_current_rms_A": 20000, "mode": "bonded",
                })
                self.assertEqual(job["solver"]["mesh_mm"], mesh)
                self.assertEqual(job["solver"]["outer_radius_mm"], 12000)
                self.assertNotIn("thermal", job)
                self.assertNotIn("fault_case", job)
                self.assertNotIn("phase_temperatures_C", job["materials"])
        for job in jobs:
            del job["solver"]["mesh_mm"]
        self.assertEqual(jobs[0], jobs[1])
        self.assertEqual(jobs[1], jobs[2])

    def test_invalid_mesh_inputs_are_rejected(self):
        for value in (True, False, "4", None, 0, -1, 10.01, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                REFERENCE.build_femm_job(value)

    def test_high_precision_geometry_is_separate_from_printed_resistance_replay(self):
        report = REFERENCE.calculate_reference()
        rows = {row["id"]: row for row in report["rows"]}
        conductor = report["high_precision_geometry"]["conductor"]
        shell = report["high_precision_geometry"]["shell"]
        # SI annulus geometry with math.pi: these independently evaluated values
        # differ from the rounded resistances used by the printed heat terms.
        self.assertAlmostEqual(conductor["Rdc20_ohm_per_m"] * .3048 * 1e6, .2713383096111407, places=12)
        self.assertAlmostEqual(shell["Rdc20_ohm_per_m"] * .3048 * 1e6, .2724642444146302, places=12)
        self.assertAlmostEqual(rows["conductor_Rdc_hot"]["calculated_value"], .3622186, places=12)
        self.assertAlmostEqual(rows["shell_Rdc_hot"]["calculated_value"], .354081, places=12)
        self.assertNotAlmostEqual(
            conductor["Rdc_at_temperature_ohm_per_m"] * .3048 * 1e6,
            rows["conductor_Rdc_hot"]["calculated_value"], places=6,
        )

    def test_formula_results_respond_to_inputs_without_changing_book_targets(self):
        altered = copy.deepcopy(REFERENCE.load_reference())
        altered["given"]["electrical"]["phase_current_rms_A"] = 10000
        with patch.object(REFERENCE, "load_reference", return_value=altered):
            report = REFERENCE.calculate_reference()
        rows = {row["id"]: row for row in report["rows"]}
        self.assertAlmostEqual(rows["conductor_loss_W_per_ft"]["calculated_value"], 37.3066, places=10)
        self.assertEqual(rows["conductor_loss_W_per_ft"]["book_value"], 149.22)
        self.assertFalse(rows["conductor_loss_W_per_ft"]["passed"])
        self.assertFalse(report["arithmetic_passed"])
        self.assertAlmostEqual(rows["solar_heat_W_per_ft"]["calculated_value"], 512.98494, places=9)

    def test_source_keeps_unspecified_inner_emissivity_and_openings_condition(self):
        source = REFERENCE.load_reference()
        self.assertIsNone(source["given"]["thermal"]["emissivity_shell_inner"])
        self.assertTrue(source["given"]["thermal"]["conductor_inner_convection_requires_openings"])
        self.assertEqual(source["source"]["pdf_pages"], [964, 965, 966, 967])
        source["given"]["materials"]["rho20_ohm_m"] = 1
        self.assertEqual(REFERENCE.load_reference()["given"]["materials"]["rho20_ohm_m"], 2.873e-8)

    def test_cli_runs_from_another_directory_and_writes_only_analytical_reports(self):
        with tempfile.TemporaryDirectory() as td:
            outdir = Path(td) / "report"
            run = subprocess.run(
                [sys.executable, str(ROOT / "femm/agrawal_reference.py"), "--outdir", str(outdir)],
                cwd=td, capture_output=True, text=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual({p.name for p in outdir.iterdir()}, {"reference.json", "reference.md"})
            report = json.loads((outdir / "reference.json").read_text(encoding="utf-8"))
            self.assertTrue(report["arithmetic_passed"])
            markdown = (outdir / "reference.md").read_text(encoding="utf-8")
            self.assertIn("169.94 W/ft", markdown)
            self.assertIn("34.98 W/ft", markdown)
            self.assertIn("21.93", markdown)
            self.assertIn("отверстий", markdown)


if __name__ == "__main__":
    unittest.main()
