import copy
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
BASELINE = ROOT / "docs/experiments/kg-stationary-time-48159205174/result.json"


@unittest.skipUnless(
    all(importlib.util.find_spec(name) for name in ("numpy", "scipy", "triangle")),
    "Dedicated CFD dependencies",
)
class DimensionalGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import openfoam_kg_dimensional_grid as study
        cls.study = study
        cls.baseline = json.loads(BASELINE.read_text())
        cls.medium_job = cls.baseline["branches"]["normal"]["job"]
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.roots = {}
        cls.jobs = {}
        with patch.dict("os.environ", {"IPB_OPENFOAM_VERSION": "2512"}):
            for level in ("coarse", "fine"):
                root = Path(cls.directory.name) / level
                cls.roots[level] = root
                cls.jobs[level] = study.setup(root, level, cls.baseline)

    def metadata(self):
        return {
            "id": 48159205174,
            "head_sha": "a8c8a79fb90afaeca6e75c5ae279d48e0b79a57f",
            "name": "IPB KG stationary time-step control",
            "status": "completed",
            "conclusion": "success",
            "head_branch": "main",
            "head_repository": {"full_name": "trashchenkov/ipb-studio"},
        }

    def test_frozen_medium_report_replays_its_time_check(self):
        result = self.study.validate_baseline(BASELINE, None)
        self.assertEqual(result, self.baseline)
        normal = result["branches"]["normal"]
        self.assertEqual(normal["time_limits"], [.25, .05])
        self.assertAlmostEqual(normal["snapshots"][-1]["keq_mean"], 3.4435779770800066)
        self.assertTrue(result["comparison"]["stationary_time_check_passed"])

    def test_baseline_metadata_rejects_wrong_run_commit_or_failed_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "meta.json"
            path.write_text(json.dumps(self.metadata()))
            self.study.validate_baseline(BASELINE, path)
            for key, value in (
                ("id", 48159205175), ("head_sha", "0" * 40),
                ("name", "IPB unrelated workflow"), ("status", "in_progress"),
                ("conclusion", "failure"), ("head_branch", "feature"),
                ("head_repository", {"full_name": "other/ipb-studio"}),
            ):
                with self.subTest(key=key, value=value):
                    invalid = self.metadata()
                    invalid[key] = value
                    path.write_text(json.dumps(invalid))
                    with self.assertRaises(AssertionError):
                        self.study.validate_baseline(BASELINE, path)

    def test_changed_report_is_rejected_even_when_its_json_is_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            shutil.copyfile(BASELINE.parent / "provenance.json", folder / "provenance.json")
            path = folder / "result.json"
            path.write_bytes(BASELINE.read_bytes() + b"\n")
            with self.assertRaises(AssertionError):
                self.study.validate_baseline(path, None)

    def test_nested_meshes_keep_polygon_geometry_and_cold_gas_mass(self):
        import numpy as np
        study = self.study
        nodes = {}
        for level, nr, split, count in (
            ("coarse", 12, 1, 1728), ("fine", 48, 4, 27648),
        ):
            with self.subTest(level=level):
                root, job = self.roots[level], self.jobs[level]
                self.assertEqual(job["cells"], count)
                self.assertEqual(job["radial_intervals"], nr)
                self.assertEqual(job["angular_intervals"], 144 * split)
                self.assertEqual(job["radial_grading_beta"], 1.5)
                self.assertEqual(study.of.time_dirs(root), [])
                with np.load(root / "mesh.npz", allow_pickle=False) as mesh:
                    area = mesh["cell_area"]
                    self.assertTrue(np.all(area > 0))
                    self.assertEqual(len(area), count)
                    self.assertEqual(mesh["tri"].shape, (count, 4))
                    nodes[level] = mesh["xy"].reshape(nr + 1, 144 * split, 2).copy()
                    mass = float(np.sum(area * job["initial_pressure_Pa"] /
                                        (study.prop.R * job["conditions"]["Tmean_K"])))
                self.assertLess(abs(mass / self.medium_job["initial_mass_kg_per_m"] - 1), 1e-12)
                self.assertLess(abs(mass / job["initial_mass_kg_per_m"] - 1), 1e-12)
                self.assertLess(abs(area.sum() / self.medium_job["area_normalized"] - 1), 1e-12)
                self.assertEqual(job["initial_pressure_Pa"], 105047.34052779924)
        xy, _, _ = study.prop.annulus(study.prop.RI, study.prop.RO, 24, 2)
        medium = xy.reshape(25, 288, 2)
        np.testing.assert_array_equal(nodes["coarse"], medium[::2, ::2])
        np.testing.assert_array_equal(medium, nodes["fine"][::2, ::2])

    def test_remeshed_cold_fields_and_boundary_values_remain_uniform(self):
        import numpy as np
        study = self.study
        for level in ("coarse", "fine"):
            root, job = self.roots[level], self.jobs[level]
            expected = {
                "U": (3, 0.), "T": (1, job["conditions"]["Tmean_K"]),
                "p": (1, job["initial_pressure_Pa"]),
                "p_rgh": (1, job["initial_pressure_Pa"]),
                "alphat": (1, 0.), "nut": (1, 0.),
            }
            self.assertEqual({path.name for path in (root / "0").iterdir()}, set(expected))
            for name, (components, value) in expected.items():
                with self.subTest(level=level, field=name):
                    text = study.of.strip((root / "0" / name).read_text())
                    self.assertNotIn("nonuniform", text)
                    self.assertRegex(text, r"\binternalField\s+uniform\s+")
                    values = study.of.parse_value(text, "internalField", job["cells"], components)
                    np.testing.assert_allclose(values, value, rtol=1e-12, atol=0)
                    for wall in ("hot", "cold"):
                        wall_value = value
                        if name == "T":
                            wall_value = job["conditions"]["Thot_K" if wall == "hot" else "Tcold_K"]
                        boundary = study.of.boundary_values(text, wall, job["patches"][wall]["count"], components)
                        np.testing.assert_allclose(boundary, wall_value, rtol=1e-12, atol=0)
            self.assertEqual(json.loads((root / "job.json").read_text()), job)

    def test_coarse_and_fine_preserve_all_physical_dictionaries(self):
        for name in (
            "constant/thermophysicalProperties", "constant/g", "constant/turbulenceProperties",
            "constant/radiationProperties", "system/fvSchemes", "system/fvSolution",
        ):
            with self.subTest(file=name):
                self.assertEqual((self.roots["coarse"] / name).read_bytes(),
                                 (self.roots["fine"] / name).read_bytes())
        for job in self.jobs.values():
            self.assertEqual(job["conditions"], self.medium_job["conditions"])
            self.assertEqual(job["reference_conduction_W_per_m"], self.medium_job["reference_conduction_W_per_m"])

    def test_setup_does_not_overwrite_an_existing_case(self):
        with self.assertRaises((AssertionError, FileExistsError)):
            self.study.setup(self.roots["coarse"], "coarse", self.baseline)

    def test_job_check_rejects_physical_or_mesh_changes(self):
        study = self.study
        study.verify_job(self.jobs["coarse"], self.medium_job, "coarse")
        changes = (
            ("initial_pressure_Pa", 101325.), ("initial_mass_kg_per_m", .0065),
            ("transport", "const"), ("openfoam_version", "2406"),
            ("radial_intervals", 24), ("angular_intervals", 288),
            ("cells", 6912), ("radial_grading_beta", 0.),
        )
        for key, value in changes:
            with self.subTest(key=key, value=value):
                invalid = copy.deepcopy(self.jobs["coarse"])
                invalid[key] = value
                with self.assertRaises(AssertionError):
                    study.verify_job(invalid, self.medium_job, "coarse")
        invalid = copy.deepcopy(self.jobs["coarse"])
        invalid["conditions"]["Thot_K"] += 1
        with self.assertRaises(AssertionError):
            study.verify_job(invalid, self.medium_job, "coarse")

    def confirmation_inputs(self, previous_end=120., current_end=150.):
        import numpy as np
        template = self.baseline["branches"]["normal"]
        stages = []
        unit = self.study.prop.L / self.medium_job["conditions"]["freefall_m_s"]
        for end in (previous_end, current_end):
            stage = copy.deepcopy(template)
            stage["end_freefall"] = end
            stage["actual_steps"]["end_time"] = end * unit
            for snapshot, time in zip(stage["snapshots"], (end - 20, end - 10, end)):
                snapshot["time_freefall"] = time
                snapshot["time_s"] = time * unit
            stages.append(stage)
        fields = {
            "T_K": np.array([310., 320.]), "U_m_s": np.array([[.1, 0., 0.], [.1, 0., 0.]]),
            "p_Pa": np.array([100000., 100000.]),
        }
        return stages[0], stages[1], np.array([1., 3.]), fields, copy.deepcopy(fields)

    def confirm(self, inputs):
        return self.study.confirmation(*inputs, self.medium_job)

    def test_stationarity_requires_a_later_confirmation_after_minimum_time(self):
        confirmed = self.confirm(self.confirmation_inputs())
        self.assertTrue(confirmed["eligible"])
        self.assertTrue(confirmed["confirmed"])
        early = self.confirm(self.confirmation_inputs(90., 120.))
        self.assertTrue(early["eligible"])
        self.assertFalse(early["confirmed"])
        preminimum = self.confirm(self.confirmation_inputs(60., 90.))
        self.assertFalse(preminimum["eligible"])
        self.assertFalse(preminimum["confirmed"])
        missing = list(self.confirmation_inputs())
        missing[0] = None
        missing[3] = None
        self.assertFalse(self.confirm(missing)["confirmed"])

    def test_both_stationary_windows_and_native_flux_must_pass(self):
        for stage_index in (0, 1):
            for container, key in (("checks", "accepted"), ("native_wall_gradient", "passed")):
                with self.subTest(stage=stage_index, screen=container):
                    values = self.confirmation_inputs()
                    values[stage_index][container][key] = False
                    self.assertFalse(self.confirm(values)["confirmed"])

    def test_confirmation_exposes_slow_drift_hidden_by_flat_individual_windows(self):
        for key in ("keq_hot", "keq_cold", "keq_mean"):
            with self.subTest(quantity=key):
                values = self.confirmation_inputs()
                # Every individual three-snapshot window is perfectly flat.
                for snapshot in values[1]["snapshots"]:
                    snapshot[key] *= 1.001
                result = self.confirm(values)
                self.assertFalse(result["confirmed"])
                self.assertGreater(result["relative_flux_change"][key], .0005)

    def test_equal_flux_does_not_hide_changing_temperature_or_velocity(self):
        for field, change in (("T_K", .006 * self.medium_job["conditions"]["delta_T_K"]),
                              ("U_m_s", .003)):
            with self.subTest(field=field):
                values = self.confirmation_inputs()
                if field == "U_m_s":
                    values[4][field][:, 0] += change
                else:
                    values[4][field] += change
                self.assertFalse(self.confirm(values)["confirmed"])

    def test_confirmation_uses_existing_physical_not_restart_equivalence_limits(self):
        values = self.confirmation_inputs()
        values[4]["U_m_s"][:, 0] += .001
        values[4]["T_K"] += .001 * self.medium_job["conditions"]["delta_T_K"]
        result = self.confirm(values)
        self.assertGreater(result["velocity_change_relative"], self.study.restart.U_TOL)
        self.assertGreater(result["temperature_change_relative"], self.study.restart.T_TOL)
        self.assertTrue(result["confirmed"])

    def test_checkpoint_manifest_covers_auxiliary_restart_state_and_rejects_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                "job.json": "{}", "mesh.npz": "mesh", "0/T": "cold initial field",
                "system/fvSolution": "pressure reference", "constant/g": "gravity",
                "30/U": "velocity", "30/p": "pressure", "30/phi": "flux",
                "30/uniform/time": "adaptive timestep", "solve-30.log": "solver trace",
            }
            for name, contents in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(contents)
            (root / "checkpoint.json").write_text("not self-hashed")
            original = self.study.checkpoint_manifest(root)
            self.assertEqual(set(original), set(files))
            (root / "30/uniform/time").write_text("changed adaptive timestep")
            changed = self.study.checkpoint_manifest(root)
            self.assertEqual({key for key in original if original[key] != changed[key]}, {"30/uniform/time"})
            (root / "30/p-link").symlink_to(root / "30/p")
            with self.assertRaises(AssertionError):
                self.study.checkpoint_manifest(root)

    def synthetic_result(self, level, coefficient, complete=True):
        """Construct a short valid stage history, without requiring a CFD runtime."""
        study = self.study
        reference = self.baseline["branches"]["normal"]
        job = self.jobs[level]
        unit = study.prop.L / job["conditions"]["freefall_m_s"]
        shift = coefficient - reference["snapshots"][-1]["keq_mean"]
        stages = []
        for end in (30, 60, 90, 120, 150):
            stage = copy.deepcopy(reference)
            stage["end_freefall"] = end
            stage["actual_steps"]["end_time"] = end * unit
            for snapshot, time in zip(stage["snapshots"], (end - 20, end - 10, end)):
                snapshot["time_freefall"] = time
                snapshot["time_s"] = time * unit
                for key in study.FLUX_KEYS:
                    snapshot[key] += shift
                for wall in ("hot", "cold"):
                    snapshot[wall + "_W_per_m"] = snapshot["keq_" + wall] * job["reference_conduction_W_per_m"]
            stage["confirmation"] = {
                "eligible": end >= 120, "confirmed": end == 150 and complete,
                "relative_flux_change": {key: 0. for key in study.FLUX_KEYS} if end == 150 and complete else None,
                "temperature_change_relative": 0. if end == 150 and complete else None,
                "velocity_change_relative": 0. if end == 150 and complete else None,
            }
            if end == 150 and not complete:
                stage["checks"]["accepted"] = False
                stage["confirmation"]["eligible"] = False
            for wall in ("hot", "cold"):
                stage["native_wall_gradient"]["flux_W_per_m"][wall] = stage["snapshots"][-1][wall + "_W_per_m"]
            stages.append(stage)
        result = {
            "schema": study.SCHEMA, "level": level, "polygon_chords": 144,
            "end_freefall": 150, "source_run_id": study.SOURCE_RUN,
            "source_commit_sha": study.SOURCE_SHA, "baseline_result_sha256": study.BASELINE_SHA256,
            "implementation_sha256": study.implementation_hashes(),
            "job": copy.deepcopy(job), "stages": stages, "complete": complete,
            "state": "converged" if complete else "running", "fine_temporal_check_included": False,
        }
        for key in ("snapshots", "checks", "native_wall_gradient", "actual_steps", "confirmation"):
            result[key] = stages[-1][key]
        return result

    def comparison_inputs(self, coarse_shift=-.06, fine_shift=.015):
        mean = self.baseline["branches"]["normal"]["snapshots"][-1]["keq_mean"]
        return {
            "coarse": self.synthetic_result("coarse", mean + coarse_shift),
            "fine": self.synthetic_result("fine", mean + fine_shift),
        }

    def test_spatial_acceptance_does_not_require_coarse_experimental_agreement(self):
        levels = self.comparison_inputs()
        result = self.study.compare_grids(self.baseline, levels)
        self.assertGreater(result["rows"]["coarse"]["reference_error"], .05)
        self.assertTrue(result["all_grids_confirmed"])
        self.assertTrue(result["spatial_screen_passed"])
        self.assertTrue(result["reference_screen_passed"])
        self.assertAlmostEqual(result["richardson"]["keq_mean"]["observed_order"], 2.)
        self.assertFalse(result["fine_temporal_check_passed"])
        self.assertFalse(result["full_validation_passed"])

    def test_generic_three_percent_grid_pass_does_not_protect_narrow_five_percent_margin(self):
        result = self.study.compare_grids(self.baseline, self.comparison_inputs(.016, -.004))
        self.assertTrue(result["spatial_screen_passed"])
        self.assertLess(result["fine_reference_error"], .05)
        self.assertLess(result["richardson"]["keq_mean"]["gci_fine_relative"], .03)
        self.assertGreater(result["extrapolated_reference_error"], .05)
        self.assertGreater(result["conditional_gci_keq"], result["fine_threshold_margin_keq"])
        self.assertFalse(result["reference_screen_passed"])
        self.assertFalse(result["threshold_guard_passed"])
        self.assertFalse(result["full_validation_passed"])

    def test_missing_or_unconfirmed_grid_cannot_produce_accepted_richardson(self):
        for issue in ("missing coarse", "unconfirmed fine"):
            with self.subTest(issue=issue):
                levels = self.comparison_inputs()
                if issue == "missing coarse":
                    del levels["coarse"]
                else:
                    value = levels["fine"]["snapshots"][-1]["keq_mean"]
                    levels["fine"] = self.synthetic_result("fine", value, complete=False)
                result = self.study.compare_grids(self.baseline, levels)
                self.assertFalse(result["all_grids_confirmed"])
                self.assertFalse(result["spatial_screen_passed"])
                self.assertFalse(result["reference_screen_passed"])
                self.assertFalse(result["threshold_guard_passed"])
                self.assertFalse(result["full_validation_passed"])
                self.assertEqual(result["richardson"], {})

    def test_richardson_uses_candidate_and_confirmation_flux_excursions(self):
        # Each final window is flat; the earlier candidate window contains a
        # small drift that is accepted physically but exceeds the mesh signal.
        levels = self.comparison_inputs(.0016, -.0004)
        fine = levels["fine"]
        for snapshot in fine["stages"][-2]["snapshots"]:
            for key in self.study.FLUX_KEYS:
                snapshot[key] += .0002
        fine["confirmation"]["relative_flux_change"] = {
            key: abs(fine["stages"][-2]["snapshots"][-1][key] / fine["snapshots"][-1][key] - 1)
            for key in self.study.FLUX_KEYS
        }
        result = self.study.compare_grids(self.baseline, levels)
        self.assertAlmostEqual(result["rows"]["fine"]["excursions"]["keq_mean"], .0002)
        self.assertFalse(result["richardson"]["keq_mean"]["credible"])
        self.assertIn("not resolved", result["richardson"]["keq_mean"]["reason"])
        self.assertFalse(result["spatial_screen_passed"])

    def test_result_rejects_changed_code_physics_or_claimed_confirmation(self):
        for issue in ("code", "job", "false confirmation", "skipped stage", "summary mismatch"):
            with self.subTest(issue=issue):
                result = self.comparison_inputs()["coarse"]
                if issue == "code":
                    result["implementation_sha256"]["openfoam_kg_dimensional_grid.py"] = "0" * 64
                elif issue == "job":
                    result["job"]["initial_pressure_Pa"] = 101325.
                elif issue == "false confirmation":
                    result["stages"][-2]["checks"]["accepted"] = False
                elif issue == "skipped stage":
                    result["stages"].pop(1)
                else:
                    result["end_freefall"] = 180
                with self.assertRaises(AssertionError):
                    self.study.validate_result(result, self.baseline)

    def test_checkpoint_rejects_changed_auxiliary_state_before_any_solver_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "150/uniform").mkdir(parents=True)
            path = root / "150/uniform/time"
            path.write_text("deltaT 0.001;\n")
            checkpoint = {
                "schema": self.study.CHECKPOINT_SCHEMA,
                "result": self.comparison_inputs()["coarse"],
                "manifest": self.study.checkpoint_manifest(root),
            }
            (root / "checkpoint.json").write_text(json.dumps(checkpoint))
            path.write_text("deltaT 0.002;\n")
            with patch.object(self.study.prop, "assess_physical") as replay:
                with self.assertRaisesRegex(AssertionError, "digest mismatch"):
                    self.study.validate_checkpoint(root, "coarse", self.baseline)
                replay.assert_not_called()

    def test_two_stages_replay_checkpoint_and_preserve_saved_pressure_and_auxiliary_state(self):
        study = self.study

        def command(root, arguments, log_name):
            if arguments == ["checkMesh"]:
                (root / log_name).write_text("Mesh OK.\n")
                return "Mesh OK.\n"
            self.assertEqual(arguments, [study.prop.SOLVER])
            job = json.loads((root / "job.json").read_text())
            unit = study.prop.L / job["conditions"]["freefall_m_s"]
            control = (root / "system/controlDict").read_text()
            end_seconds = float(re.search(r"(?m)^endTime\s+([^;]+);", control)[1])
            end = round(end_seconds / unit)
            old_times = study.of.time_dirs(root)
            start = round(old_times[-1][0] / unit) if old_times else 0
            pressure = .99 * job["initial_pressure_Pa"]
            temperature = .99 * job["conditions"]["Tmean_K"]
            for time in range(start + 10, end + 1, 10):
                folder = root / study.of.number(time * unit)
                folder.mkdir()
                for path in (root / "0").iterdir():
                    text = path.read_text()
                    if path.name in ("T", "p", "p_rgh"):
                        value = temperature if path.name == "T" else pressure
                        text, count = re.subn(
                            r"(\binternalField\s+uniform\s+)[^;]+;",
                            lambda match: match[1] + study.of.number(value) + ";", text)
                        self.assertEqual(count, 1)
                    (folder / path.name).write_text(text)
                # Auxiliary state is deliberately distinct at each write.
                for name in ("phi", "rho", "h", "dpdt"):
                    (folder / name).write_text(f"saved {name} at {time}\n")
                (folder / "uniform").mkdir()
                (folder / "uniform/time").write_text(f"value {time * unit:.17g}; deltaT {unit * .05:.17g};\n")
            step = unit * .05
            log = "".join(f"deltaT = {step:.17g}\nTime = {tick * step:.17g}\n"
                          for tick in range(start * 20 + 1, end * 20 + 1))
            (root / log_name).write_text(log)
            return log

        def native(root, job, snapshot):
            return {
                "status": "compared", "passed": True, "max_relative_difference": 0.,
                "flux_W_per_m": {wall: snapshot[wall + "_W_per_m"] for wall in ("hot", "cold")},
            }

        with tempfile.TemporaryDirectory() as directory, \
                patch.dict("os.environ", {"IPB_OPENFOAM_VERSION": "2512"}), \
                patch.object(study.of, "command", side_effect=command), \
                patch.object(study.prop, "native_physical", side_effect=native), \
                redirect_stdout(io.StringIO()):
            folder = Path(directory)
            root = folder / "case"
            first = study.run_stage("coarse", 30, BASELINE, None, root, folder / "report-30")
            checkpoint = study.temporal.file_hash(root / "checkpoint.json")
            original_log_hash = study.temporal.file_hash(root / "solve-30.log")
            first_time = study.of.time_dirs(root)[-1][1]
            auxiliary = {name: (first_time / name).read_bytes()
                         for name in ("p", "p_rgh", "T", "U", "phi", "rho", "h", "dpdt", "uniform/time")}
            second = study.run_stage("coarse", 60, BASELINE, None, root, folder / "report-60")
            self.assertEqual([stage["end_freefall"] for stage in second["stages"]], [30, 60])
            self.assertEqual(second["stages"][0], first["stages"][0])
            self.assertEqual(second["stages"][-1]["previous_checkpoint_sha256"], checkpoint)
            self.assertEqual(second["stages"][0]["solver_log_sha256"], original_log_hash)
            self.assertFalse((root / "solve-30.log").exists())
            self.assertTrue((root / "solve-60.log").is_file())
            anchor = second["stages"][-1]["pressure_anchor"]
            expected_pressure = .99 * first["job"]["initial_pressure_Pa"]
            self.assertAlmostEqual(anchor["new_reference_Pa"], expected_pressure, places=8)
            self.assertNotEqual(anchor["new_reference_Pa"], first["job"]["initial_pressure_Pa"])
            self.assertLess(second["checks"]["max_mass_relative_error"], 1e-12)
            self.assertFalse(second["complete"])
            for name, contents in auxiliary.items():
                self.assertEqual((first_time / name).read_bytes(), contents, name)
            replay = study.validate_checkpoint(root, "coarse", self.baseline)
            self.assertEqual(replay["result"], second)


if __name__ == "__main__":
    unittest.main()
