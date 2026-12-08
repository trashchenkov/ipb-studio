import copy
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))


@unittest.skipUnless(
    all(importlib.util.find_spec(name) for name in ("numpy", "scipy", "triangle")),
    "Dedicated CFD dependencies",
)
class StationaryTimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import openfoam_kg_stationary_time as study
        cls.study = study

    def job(self):
        return {
            "cells": 3,
            "transport": "sutherland",
            "conditions": {
                "freefall_m_s": self.study.prop.L / .25,
                "reference": {"keq": 4.},
            },
        }

    def snapshot(self, coefficient, end):
        return {
            "time_freefall": end,
            "keq_hot": coefficient,
            "keq_cold": coefficient,
            "keq_mean": coefficient,
            "mean_pressure_Pa": 104000.,
            "mass_kg_per_m": .0123,
            "mass_relative_error": 0.,
            "Ra_based_on_mean_pressure": 95600.,
        }

    def comparison_inputs(self, coefficient=3.92):
        job = self.job()
        source = {
            "job": job,
            "snapshots": [self.snapshot(coefficient, t) for t in (460., 470., 480.)],
        }
        branches = {}
        for name, dt in (("normal", .0025), ("refined", .00125)):
            branches[name] = {
                "job": copy.deepcopy(job),
                "time_limits": list(self.study.BRANCHES[name]),
                "snapshots": [self.snapshot(coefficient, t) for t in (520., 530., 540.)],
                "checks": {"accepted": True},
                "native_wall_gradient": {"passed": True},
                "actual_steps": {"end_time": 135., "window": 5., "samples": 2000,
                                 "median_dt": dt},
            }
        branches["normal"]["source_field_reproduction"] = {"passed": True}
        return source, branches

    def field_inputs(self):
        import numpy as np
        fields = {"T_K": np.array([300., 310.]), "p_Pa": np.array([100000., 100000.]),
                  "U_m_s": np.array([[2., 0., 0.], [0., 0., 0.]])}
        return np.array([1., 3.]), fields, {key: value.copy() for key, value in fields.items()}

    def set_flux(self, branch, value):
        for snapshot in branch["snapshots"]:
            for key in self.study.FLUX_KEYS:
                snapshot[key] = value

    def write_steps(self, root, first_tick=12999, last_tick=13500, dt=.01):
        # Integer ticks avoid accumulated floating-point endpoint errors.
        lines = [f"deltaT = {dt:.12g}\nTime = {tick / 100:.12g}\n"
                 for tick in range(first_tick, last_tick + 1)]
        (root / "solve-540.log").write_text("".join(lines))

    def test_metadata_requires_exact_successful_source(self):
        study = self.study
        metadata = {
            "id": study.SOURCE_RUN, "head_sha": study.SOURCE_SHA,
            "name": "IPB KG mean-pressure sensitivity", "status": "completed",
            "conclusion": "success", "head_branch": "main",
            "head_repository": {"full_name": study.REPOSITORY},
        }
        study.validate_metadata(metadata)
        for key, value in (("id", study.SOURCE_RUN + 1), ("head_sha", "0" * 40),
                           ("name", "unrelated study"), ("status", "in_progress"),
                           ("conclusion", "failure"), ("conclusion", "cancelled"),
                           ("head_branch", "feature"),
                           ("head_repository", {"full_name": "other/ipb-studio"})):
            with self.subTest(key=key, value=value):
                invalid = copy.deepcopy(metadata)
                invalid[key] = value
                with self.assertRaises(AssertionError):
                    study.validate_metadata(invalid)

    def test_actual_steps_use_logged_values_and_physical_time_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_steps(root)
            result = self.study.actual_steps(root, self.job(), 540.)
        self.assertEqual(result["samples"], 500)
        self.assertAlmostEqual(result["window"], 5.)
        self.assertAlmostEqual(result["end_time"], 135.)
        self.assertAlmostEqual(result["median_dt"], .01)
        self.assertAlmostEqual(result["median_dt_freefall"], .04)
        self.assertEqual(result["window_freefall"], 20.)

    def test_actual_steps_reject_missing_unpaired_or_invalid_logs(self):
        cases = {
            "missing": None,
            "unpaired": "Time = 129.99\nTime = 135\n",
            "few_samples": "deltaT = .01\nTime = 129.99\n" +
                           "".join(f"deltaT = .01\nTime = {134.95 + i * .01}\n"
                                   for i in range(6)),
            "zero_step": "deltaT = 0\nTime = 129.99\n",
            "negative_step": "deltaT = -.01\nTime = 129.99\n",
        }
        for name, content in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                if content is not None:
                    (root / "solve-540.log").write_text(content)
                with self.assertRaises(AssertionError):
                    self.study.actual_steps(root, self.job(), 540.)

    def test_actual_steps_reject_wrong_endpoint_or_incomplete_window(self):
        for name, first, last in (("wrong endpoint", 12999, 13499),
                                  ("short window", 13200, 13500)):
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.write_steps(root, first, last)
                with self.assertRaises(AssertionError):
                    self.study.actual_steps(root, self.job(), 540.)

    def test_unpaired_old_timestamp_does_not_complete_step_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_steps(root, first_tick=13200)
            path = root / "solve-540.log"
            path.write_text("Time = 120\n" + path.read_text())
            with self.assertRaises(AssertionError):
                self.study.actual_steps(root, self.job(), 540.)

    def test_branch_control_preserves_copied_fields_and_actual_gas_mass(self):
        import numpy as np
        study = self.study
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "raw"
            folder = raw / "120"
            (folder / "uniform").mkdir(parents=True)
            (raw / "constant").mkdir()
            (raw / "system").mkdir()
            (raw / "constant/thermophysicalProperties").write_text("unchanged gas properties\n")
            (raw / "system/fvSchemes").write_text("unchanged spatial schemes\n")
            (raw / "system/fvSolution").write_text(
                "PIMPLE\n{\npRefCell 1;\npRefValue 101325;\nnOuterCorrectors 2;\n}\n")
            (raw / "system/controlDict").write_text("old time controls\n")
            saved = {
                "p": "internalField nonuniform List<scalar>\n3\n(104012.5 104013.125 104014)\n;\n",
                "T": "internalField nonuniform List<scalar>\n3\n(310 315 320)\n;\n",
                "p_rgh": "saved hydrostatic pressure\n", "U": "saved velocity\n",
                "phi": "saved face mass flux\n",
                "uniform/time": "value 120;\ndeltaT .0025;\ndeltaT0 .0025;\n",
            }
            for name, contents in saved.items():
                (folder / name).write_text(contents)
            area = np.array([.001, .002, .0015])
            np.savez(raw / "mesh.npz", cell_area=area)
            job = self.job()

            def gas_mass(path):
                fields = [study.of.parse_value(study.of.strip((path / key).read_text()),
                                               "internalField", 3, 1)[:, 0]
                          for key in ("p", "T")]
                pressure, temperature = fields
                return float(np.dot(area, pressure / (study.prop.R * temperature)))

            original_mass = gas_mass(folder)
            job["initial_mass_kg_per_m"] = original_mass
            (raw / "job.json").write_text(json.dumps(job))
            before = study.case_hashes(raw, folder)
            original_job = copy.deepcopy(job)
            for name, (co, dt) in study.BRANCHES.items():
                with self.subTest(branch=name):
                    dest = root / name
                    study.restart.copy_case(raw, folder, dest)
                    self.assertEqual(study.case_hashes(dest, dest / "120"), before)
                    anchor = study.branch_control(dest, job, 540., name)
                    self.assertEqual(anchor["cell"], 1)
                    self.assertEqual(anchor["new_reference_Pa"], 104013.125)
                    self.assertEqual(anchor["time_s"], 120.)
                    self.assertEqual(gas_mass(dest / "120"), original_mass)
                    after = study.case_hashes(dest, dest / "120")
                    changed = {key for key in before if before[key] != after[key]}
                    self.assertEqual(changed, {"system/controlDict", "system/fvSolution"})
                    expected_solution = (raw / "system/fvSolution").read_text().replace(
                        "pRefValue 101325;", "pRefValue 104013.125;")
                    self.assertEqual((dest / "system/fvSolution").read_text(), expected_solution)
                    control = (dest / "system/controlDict").read_text()
                    for key, expected in (("maxCo", co), ("maxDeltaT", dt * .25),
                                          ("endTime", 135.), ("writeInterval", 2.5)):
                        values = re.findall(r"(?m)^" + key + r"\s+([^;]+);", control)
                        self.assertEqual(len(values), 1)
                        self.assertAlmostEqual(float(values[0]), expected)
                    self.assertIn("startFrom latestTime;", control)
            self.assertEqual(study.case_hashes(raw, folder), before)
            self.assertEqual(job, original_job)

    def test_branch_control_requires_positive_saved_state(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(AssertionError, "saved positive time"):
                self.study.branch_control(Path(directory), self.job(), 540., "normal")

    def test_identical_stationary_flux_with_reduced_actual_step_passes(self):
        source, branches = self.comparison_inputs()
        before = copy.deepcopy((source, branches))
        result = self.study.compare(source, branches)
        for key in ("source_reproduced", "actual_step_reduced", "temporal_screen_passed",
                    "reference_screen_passed", "Ra_matched", "observed_threshold_guard_passed",
                    "stationary_time_check_passed"):
            self.assertTrue(result[key], key)
        self.assertEqual(result["median_step_ratio"], .5)
        self.assertEqual((source, branches), before)

    def test_identical_and_small_field_changes_pass_reproduction(self):
        area, reference, continued = self.field_inputs()
        identical = self.study.field_reproduction(area, reference, continued, 20.)
        self.assertTrue(identical["passed"])
        for key in ("relative_velocity_L2", "temperature_RMS_over_deltaT", "relative_pressure_L2"):
            self.assertEqual(identical[key], 0.)
        continued["U_m_s"][:, 2] += .0002
        continued["T_K"] += .0001
        continued["p_Pa"] += .2
        small = self.study.field_reproduction(area, reference, continued, 20.)
        self.assertTrue(small["passed"])
        self.assertAlmostEqual(small["relative_velocity_L2"], .0002)
        self.assertAlmostEqual(small["temperature_RMS_over_deltaT"], .000005)
        self.assertAlmostEqual(small["relative_pressure_L2"], .000002)

    def test_each_field_uses_cell_area_weighted_norm_and_its_own_limit(self):
        import math
        cases = (("U_m_s", "relative_velocity_L2", .003, 1., self.study.restart.U_TOL),
                 ("T_K", "temperature_RMS_over_deltaT", .005, 20., self.study.restart.T_TOL),
                 ("p_Pa", "relative_pressure_L2", 1.3, 100000., self.study.restart.P_TOL))
        for field, measure, change, scale, limit in cases:
            with self.subTest(field=field):
                area, reference, continued = self.field_inputs()
                if field == "U_m_s":
                    continued[field][1, 1] += change
                else:
                    continued[field][1] += change
                result = self.study.field_reproduction(area, reference, continued, 20.)
                expected = math.sqrt(3. / 4.) * change / scale
                self.assertAlmostEqual(result[measure], expected)
                self.assertGreater(result[measure], limit)
                self.assertFalse(result["passed"])
                # An unweighted metric would miss this deviation in the larger cell.
                if field == "U_m_s":
                    unweighted = change / 2.
                else:
                    unweighted = change / math.sqrt(2.) / scale
                self.assertLess(unweighted, limit)

    def test_same_heat_flux_does_not_mask_a_different_stationary_velocity_field(self):
        area, reference, continued = self.field_inputs()
        continued["U_m_s"][1, 1] += .003
        source, branches = self.comparison_inputs()
        branches["normal"]["source_field_reproduction"] = self.study.field_reproduction(
            area, reference, continued, 20.)
        result = self.study.compare(source, branches)
        self.assertEqual(max(result["normal_to_source_relative_flux"].values()), 0.)
        self.assertEqual(max(result["refined_to_normal_relative_flux"].values()), 0.)
        self.assertTrue(result["actual_step_reduced"])
        self.assertFalse(result["source_reproduced"])
        self.assertFalse(result["temporal_screen_passed"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_field_reproduction_rejects_invalid_norm_inputs(self):
        import numpy as np
        for case in ("negative area", "nan area", "wrong shape", "nan field", "zero delta T"):
            with self.subTest(case=case):
                area, reference, continued = self.field_inputs()
                delta_T = 20.
                if case == "negative area":
                    area[1] = -1.
                elif case == "nan area":
                    area[1] = float("nan")
                elif case == "wrong shape":
                    continued["U_m_s"] = np.zeros((2, 2))
                elif case == "nan field":
                    continued["T_K"][1] = float("nan")
                else:
                    delta_T = 0.
                with self.assertRaises(AssertionError):
                    self.study.field_reproduction(area, reference, continued, delta_T)

    def test_compare_rejects_changed_input_or_unequal_endpoints(self):
        for name in ("changed job", "different endpoints", "no extension", "wrong caps"):
            with self.subTest(case=name):
                source, branches = self.comparison_inputs()
                refined = branches["refined"]
                if name == "changed job":
                    refined["job"]["transport"] = "constant"
                elif name == "different endpoints":
                    refined["snapshots"][-1]["time_freefall"] = 550.
                    refined["actual_steps"]["end_time"] = 137.5
                elif name == "no extension":
                    for branch in branches.values():
                        branch["snapshots"][-1]["time_freefall"] = 480.
                        branch["actual_steps"]["end_time"] = 120.
                else:
                    refined["time_limits"] = list(self.study.BRANCHES["normal"])
                with self.assertRaises(AssertionError):
                    self.study.compare(source, branches)

    def test_compare_requires_valid_actual_step_evidence(self):
        for key, value in (("end_time", 134.), ("window", 2.5), ("samples", 9),
                           ("median_dt", 0.), ("median_dt", float("nan")),
                           ("median_dt", float("inf"))):
            with self.subTest(key=key, value=value):
                source, branches = self.comparison_inputs()
                branches["refined"]["actual_steps"][key] = value
                with self.assertRaises(AssertionError):
                    self.study.compare(source, branches)

    def test_nonsteady_or_failed_native_flux_blocks_temporal_acceptance(self):
        for branch_name in self.study.BRANCHES:
            for container, key in (("checks", "accepted"), ("native_wall_gradient", "passed")):
                with self.subTest(branch=branch_name, evidence=container):
                    source, branches = self.comparison_inputs()
                    branches[branch_name][container][key] = False
                    result = self.study.compare(source, branches)
                    self.assertFalse(result["temporal_screen_passed"])
                    self.assertFalse(result["stationary_time_check_passed"])

    def test_lowered_caps_without_actual_reduction_do_not_pass(self):
        source, branches = self.comparison_inputs()
        branches["refined"]["actual_steps"]["median_dt"] = .0025
        result = self.study.compare(source, branches)
        self.assertTrue(result["source_reproduced"])
        self.assertFalse(result["actual_step_reduced"])
        self.assertFalse(result["temporal_screen_passed"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_continuation_must_reproduce_baseline_flux_pressure_and_mass(self):
        for key, factor in (("keq_hot", 1.001), ("keq_cold", 1.001),
                             ("keq_mean", 1.001), ("mean_pressure_Pa", 1.00002),
                             ("mass_kg_per_m", 1.002)):
            with self.subTest(quantity=key):
                source, branches = self.comparison_inputs()
                for branch in branches.values():
                    for snapshot in branch["snapshots"]:
                        snapshot[key] *= factor
                result = self.study.compare(source, branches)
                self.assertFalse(result["source_reproduced"])
                self.assertFalse(result["temporal_screen_passed"])
                self.assertFalse(result["stationary_time_check_passed"])

    def test_large_change_in_either_wall_or_mean_blocks_temporal_acceptance(self):
        for key in self.study.FLUX_KEYS:
            with self.subTest(quantity=key):
                source, branches = self.comparison_inputs()
                for snapshot in branches["refined"]["snapshots"]:
                    snapshot[key] *= 1.02
                result = self.study.compare(source, branches)
                self.assertTrue(result["source_reproduced"])
                self.assertFalse(result["temporal_screen_passed"])
                self.assertFalse(result["stationary_time_check_passed"])

    def test_small_temporal_change_can_cross_unchanged_experimental_threshold(self):
        source, branches = self.comparison_inputs(coefficient=3.8008)
        self.set_flux(branches["refined"], 3.7996)
        result = self.study.compare(source, branches)
        self.assertTrue(result["temporal_screen_passed"])
        self.assertLess(result["reference_errors"]["source"], .05)
        self.assertGreater(result["reference_errors"]["refined"], .05)
        self.assertFalse(result["reference_screen_passed"])
        self.assertFalse(result["observed_threshold_guard_passed"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_passing_reference_screen_can_still_have_insufficient_headroom(self):
        source, branches = self.comparison_inputs(coefficient=3.8008)
        self.set_flux(branches["refined"], 3.8015)
        for key in self.study.FLUX_KEYS:
            branches["refined"]["snapshots"][0][key] = 3.8018
        result = self.study.compare(source, branches)
        self.assertTrue(result["temporal_screen_passed"])
        self.assertTrue(result["reference_screen_passed"])
        self.assertAlmostEqual(result["source_threshold_margin_keq"], .0008)
        self.assertAlmostEqual(result["maximum_mean_shift_from_source_keq"], .0007)
        self.assertAlmostEqual(result["maximum_stationary_mean_excursion_keq"], .0003)
        self.assertFalse(result["observed_threshold_guard_passed"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_Rayleigh_target_is_an_independent_acceptance_condition(self):
        source, branches = self.comparison_inputs()
        branches["refined"]["snapshots"][-1]["Ra_based_on_mean_pressure"] *= 1.02
        result = self.study.compare(source, branches)
        self.assertTrue(result["temporal_screen_passed"])
        self.assertTrue(result["reference_screen_passed"])
        self.assertTrue(result["observed_threshold_guard_passed"])
        self.assertFalse(result["Ra_matched"])
        self.assertFalse(result["stationary_time_check_passed"])
