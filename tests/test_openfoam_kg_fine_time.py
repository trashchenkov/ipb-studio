import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("numpy", "scipy")),
                     "Dedicated CFD dependencies")
class FineTimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import openfoam_kg_fine_time as study
        cls.study = study

    def metadata(self):
        s = self.study
        return dict(id=s.SOURCE_RUN, run_attempt=s.SOURCE_ATTEMPT, head_sha=s.SOURCE_SHA,
                    name=s.SOURCE_NAME, path=s.SOURCE_PATH, status="completed", conclusion="success",
                    head_branch="main", head_repository={"full_name": s.temporal.REPOSITORY},
                    created_at="2026-12-08T21:39:21Z")

    def comparison_inputs(self, value=3.92):
        s = self.study
        job = dict(cells=3, transport="sutherland", conditions={
            "freefall_m_s": s.prop.L / .25, "reference": {"keq": 4.}})
        def snapshot(t):
            return dict(time_freefall=t, keq_hot=value, keq_cold=value, keq_mean=value,
                        mean_pressure_Pa=104000., mass_kg_per_m=.0123, mass_relative_error=0.,
                        Ra_based_on_mean_pressure=95600.)
        source = dict(job=job, snapshots=[snapshot(t) for t in (160., 170., 180.)],
                      stages=[dict(snapshots=[snapshot(t) for t in window])
                              for window in ((130., 140., 150.), (160., 170., 180.))])
        branches = {}
        for name, dt in (("normal", .0025), ("refined", .00125)):
            branches[name] = dict(job=copy.deepcopy(job), time_limits=list(s.temporal.BRANCHES[name]),
                                  snapshots=[snapshot(t) for t in (220., 230., 240.)],
                                  checks={"accepted": True}, native_wall_gradient={"passed": True},
                                  actual_steps=dict(end_time=60., window=5., samples=2000, median_dt=dt))
        branches["normal"]["source_field_reproduction"] = {"passed": True}
        return source, branches

    def test_retained_source_and_all_twelve_old_implementation_hashes_still_validate(self):
        source = self.study.frozen_source()
        self.assertEqual(source["end_freefall"], 180)
        self.assertEqual(source["job"]["cells"], 27648)
        self.assertEqual(len(source["implementation_sha256"]), 12)
        self.assertEqual(source["implementation_sha256"], self.study.dimensional.implementation_hashes())

    def test_producing_source_is_distinct_from_medium_reference(self):
        s = self.study
        producer = s.validate_metadata(self.metadata())
        self.assertEqual(producer["run_id"], 48167647936)
        self.assertEqual(s.frozen_source()["source_run_id"], 48159205174)
        self.assertTrue(producer["run_url"].endswith("/48167647936/attempts/1"))
        self.assertEqual(producer["checkpoint_artifact_id"], 16261551171)

    def test_exact_attempt_and_successful_producing_workflow_are_required(self):
        wrong = (("id", 48159205174), ("run_attempt", 2), ("head_sha", "0" * 40),
                 ("name", "unrelated study"), ("path", ".github/workflows/other.yml"),
                 ("status", "in_progress"), ("conclusion", "failure"),
                 ("head_branch", "feature"), ("head_repository", {"full_name": "other/repo"}),
                 ("created_at", None))
        for key, value in wrong:
            with self.subTest(key=key):
                meta = self.metadata()
                meta[key] = value
                with self.assertRaises(AssertionError):
                    self.study.validate_metadata(meta)

    def test_comparison_uses_the_180_source_and_at_least_60_extension(self):
        source, branches = self.comparison_inputs()
        before = copy.deepcopy((source, branches))
        result = self.study.compare_values(source, branches)
        self.assertTrue(result["stationary_time_check_passed"])
        self.assertEqual(result["median_step_ratio"], .5)
        self.assertEqual((source, branches), before)
        for branch in branches.values():
            branch["snapshots"][-1]["time_freefall"] = 210.
            branch["actual_steps"]["end_time"] = 52.5
        with self.assertRaises(AssertionError):
            self.study.compare_values(source, branches)

    def test_actual_step_decrease_is_required_even_with_reduced_caps(self):
        source, branches = self.comparison_inputs()
        branches["refined"]["actual_steps"]["median_dt"] = .0025
        result = self.study.compare_values(source, branches)
        self.assertFalse(result["actual_step_reduced"])
        self.assertFalse(result["temporal_screen_passed"])

    def test_failed_source_field_reproduction_blocks_temporal_acceptance(self):
        source, branches = self.comparison_inputs()
        branches["normal"]["source_field_reproduction"]["passed"] = False
        result = self.study.compare_values(source, branches)
        self.assertEqual(max(result["normal_to_source_relative_flux"].values()), 0.)
        self.assertFalse(result["source_reproduced"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_source_flux_pressure_or_mass_drift_blocks_temporal_acceptance(self):
        for key, factor in (("keq_hot", 1.001), ("keq_cold", 1.001), ("keq_mean", 1.001),
                             ("mean_pressure_Pa", 1.00002), ("mass_kg_per_m", 1.002)):
            with self.subTest(quantity=key):
                source, branches = self.comparison_inputs()
                for branch in branches.values():
                    for row in branch["snapshots"]:
                        row[key] *= factor
                result = self.study.compare_values(source, branches)
                self.assertFalse(result["source_reproduced"])

    def test_experiment_failure_does_not_suppress_numerical_time_check(self):
        source, branches = self.comparison_inputs(value=3.79)
        result = self.study.compare_values(source, branches)
        self.assertTrue(result["temporal_screen_passed"])
        self.assertFalse(result["reference_screen_passed"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_Rayleigh_failure_is_separate_from_numerical_time_check(self):
        source, branches = self.comparison_inputs()
        branches["refined"]["snapshots"][-1]["Ra_based_on_mean_pressure"] *= 1.02
        result = self.study.compare_values(source, branches)
        self.assertTrue(result["temporal_screen_passed"])
        self.assertTrue(result["reference_screen_passed"])
        self.assertFalse(result["Ra_matched"])
        self.assertFalse(result["stationary_time_check_passed"])

    def test_both_source_confirmation_windows_consume_the_small_headroom(self):
        for stage in (0, 1):
            with self.subTest(stage=stage):
                source, branches = self.comparison_inputs(value=3.8008)
                source["stages"][stage]["snapshots"][0]["keq_mean"] += .001
                result = self.study.compare_values(source, branches)
                self.assertTrue(result["temporal_screen_passed"])
                self.assertTrue(result["reference_screen_passed"])
                self.assertAlmostEqual(result["source_confirmation_mean_excursion_keq"], .001)
                self.assertFalse(result["observed_threshold_guard_passed"])
                self.assertFalse(result["stationary_time_check_passed"])

    def test_nonsteady_or_failed_native_branch_is_not_accepted(self):
        for branch in ("normal", "refined"):
            for field, key in (("checks", "accepted"), ("native_wall_gradient", "passed")):
                with self.subTest(branch=branch, field=field):
                    source, branches = self.comparison_inputs()
                    branches[branch][field][key] = False
                    result = self.study.compare_values(source, branches)
                    self.assertFalse(result["temporal_screen_passed"])

    def test_changed_job_caps_or_endpoint_are_rejected(self):
        for kind in ("job", "caps", "time"):
            with self.subTest(kind=kind):
                source, branches = self.comparison_inputs()
                if kind == "job":
                    branches["refined"]["job"]["cells"] = 4
                elif kind == "caps":
                    branches["refined"]["time_limits"] = [.25, .05]
                else:
                    branches["refined"]["snapshots"][-1]["time_freefall"] = 270.
                    branches["refined"]["actual_steps"]["end_time"] = 67.5
                with self.assertRaises(AssertionError):
                    self.study.compare_values(source, branches)

    def test_stage_actual_step_evidence_cannot_borrow_another_stage_log(self):
        job = {"conditions": {"freefall_m_s": self.study.prop.L / .25}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # 240 t* = 60 s; the comparison window is (55,60].
            good = "".join(f"deltaT = .01\nTime = {tick/100:.2f}\n" for tick in range(5499, 6001))
            (root / "solve-210.log").write_text(good)
            with self.assertRaises(AssertionError):
                self.study.actual_steps(root, job, 240)
            (root / "solve-240.log").write_text(good)
            result = self.study.actual_steps(root, job, 240)
            self.assertEqual(result["samples"], 500)
            self.assertAlmostEqual(result["median_dt_freefall"], .04)
            for bad in (good.replace("60.00", "59.99"), good[good.index("Time = 59.00"):],
                        "Time = 54.00\n" + good[good.index("Time = 59.00"):],
                        good.replace("deltaT = .01", "deltaT = 0")):
                (root / "solve-240.log").write_text(bad)
                with self.assertRaises(AssertionError):
                    self.study.actual_steps(root, job, 240)

    def test_hash_failure_precedes_any_numerical_replay(self):
        s = self.study
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "uniform").mkdir()
            (root / "uniform/time").write_text("original adaptive time state")
            checkpoint = dict(schema=s.CHECKPOINT_SCHEMA, result={}, manifest=s.manifest(root))
            s.gs.dump(root / "checkpoint.json", checkpoint)
            (root / "uniform/time").write_text("changed adaptive time state")
            with patch.object(s, "validate_structure") as validate:
                with self.assertRaisesRegex(AssertionError, "digest mismatch"):
                    s.replay(root)
                validate.assert_not_called()

    def test_symlink_is_not_a_solver_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "payload").write_text("data")
            (root / "link").symlink_to(root / "payload")
            with self.assertRaises(AssertionError):
                self.study.manifest(root)

    def test_source_checkpoint_is_pinned_before_expensive_replay(self):
        s = self.study
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "checkpoint.json").write_text("{}")
            with patch.object(s.dimensional, "validate_checkpoint") as validate:
                with self.assertRaisesRegex(AssertionError, "Wrong source checkpoint"):
                    s.validate_source(root, self.metadata())
                validate.assert_not_called()

    def test_restart_anchor_comes_from_saved_absolute_cell_pressure(self):
        s = self.study
        job = dict(cells=2, conditions={"freefall_m_s": s.prop.L / .25})
        initial = "PIMPLE { pRefCell 1; pRefValue 105000; }"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "45"
            folder.mkdir()
            (folder / "p").write_text("internalField nonuniform List<scalar> 2 ( 100300 100380.25 );")
            result = dict(job=job, initial_fvsolution=initial)
            stage = dict(pressure_anchor=dict(cell=1, time_s=45., previous_reference_Pa=105000.,
                                              saved_cell_pressure_Pa=100380.25, new_reference_Pa=100380.25))
            s.validate_anchor(root, result, stage, 180)
            for key, value in (("cell", 0), ("time_s", 44.), ("saved_cell_pressure_Pa", 105000.),
                               ("new_reference_Pa", 105000.)):
                with self.subTest(key=key):
                    invalid = copy.deepcopy(stage)
                    invalid["pressure_anchor"][key] = value
                    with self.assertRaises(AssertionError):
                        s.validate_anchor(root, result, invalid, 180)

    @unittest.skipUnless(os.environ.get("IPB_FINE_TIME_SOURCE"), "Optional independently downloaded real checkpoint")
    def test_real_source_prepare_replay_and_assessor_equivalence_without_solver(self):
        s = self.study
        source_root = Path(os.environ["IPB_FINE_TIME_SOURCE"])
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            metadata = temp / "source-meta.json"
            metadata.write_text(json.dumps(self.metadata()))
            with patch.object(s.of, "command", side_effect=AssertionError("No external solver or postprocessor")):
                for branch in ("normal", "refined"):
                    result = s.prepare(source_root, metadata, branch, temp / branch, temp / (branch + "-report"))
                    self.assertEqual(result, s.replay(temp / branch))
                    self.assertFalse(result["comparison_ready"])
                a = s.prop.assess_physical(source_root, result["job"])
                b = s.assess_at(source_root, result["job"], 180)
                s.dimensional.replay_snapshots(a[0], b[0])
                s.dimensional.replay_diagnostics(a[1], b[1])
                checkpoint_path = temp / "normal/checkpoint.json"
                checkpoint = json.loads(checkpoint_path.read_text())
                for mutation in ("missing input", "changed original settings", "source date"):
                    with self.subTest(mutation=mutation):
                        broken = copy.deepcopy(checkpoint)
                        if mutation == "missing input":
                            del broken["result"]["source_input_sha256"]["job.json"]
                        elif mutation == "changed original settings":
                            broken["result"]["initial_fvsolution"] += "\n// changed\n"
                        else:
                            broken["result"]["producer"]["created_at"] = "2026-12-09T00:00:00Z"
                        s.gs.dump(checkpoint_path, broken)
                        with self.assertRaises(AssertionError):
                            s.replay(temp / "normal")
                s.gs.dump(checkpoint_path, checkpoint)

    @unittest.skipUnless(os.environ.get("IPB_FINE_TIME_SOURCE"), "Optional independently downloaded real checkpoint")
    def test_two_bounded_stages_replay_parent_chain_and_compare_with_synthetic_solver(self):
        """Exercise restart transport, not science: the fake solver copies fields."""
        s = self.study
        source_root = Path(os.environ["IPB_FINE_TIME_SOURCE"])
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            metadata = temp / "source-meta.json"
            metadata.write_text(json.dumps(self.metadata()))
            for branch in ("normal", "refined"):
                s.prepare(source_root, metadata, branch, temp / branch, temp / (branch + "-prepare"))

            def command(root, args, log_name):
                if args == ["checkMesh"]:
                    text = "Mesh OK.\n"
                elif args == [s.prop.SOLVER]:
                    end = int(Path(log_name).stem.split("-")[-1])
                    job = s.gs.read(root / "job.json")
                    unit = s.prop.L / job["conditions"]["freefall_m_s"]
                    old_time, old_folder = s.of.time_dirs(root)[-1]
                    for time in (end - 20, end - 10, end):
                        shutil.copytree(old_folder, root / format(time * unit, ".12g"))
                    count = 8200 if root.name == "normal" else 16400
                    dt = (end * unit - old_time) / count
                    text = "".join(f"deltaT = {dt:.17g}\nTime = {old_time + dt*i:.17g}\n"
                                   for i in range(1, count + 1))
                else:
                    self.assertEqual(args, [s.prop.SOLVER, "-postProcess", "-func", "grad(T)", "-latestTime"])
                    text = "Synthetic transport fixture: retained gradient already copied.\n"
                (root / log_name).write_text(text)
                return text

            with patch.object(s.of, "command", side_effect=command), \
                    patch.dict(os.environ, {"IPB_OPENFOAM_VERSION": "2512"}), \
                    patch.object(s.np, "__version__", "2.2.6"), patch.object(s.scipy, "__version__", "1.15.3"):
                for end in (210, 240):
                    for branch in ("normal", "refined"):
                        result = s.advance(temp / branch, end, temp / f"{branch}-{end}", branch)
                        self.assertEqual(result, s.replay(temp / branch))
                        self.assertEqual(result["comparison_ready"], end >= 240)
            with patch.object(s.of, "command", side_effect=AssertionError("Comparison is solver-free")):
                compared = s.compare(temp / "normal", temp / "refined", temp / "summary")
            self.assertFalse(compared["full_validation_passed"])
            self.assertTrue(compared["comparison"]["source_reproduced"])
            self.assertTrue(compared["comparison"]["actual_step_reduced"])
            # Wrong parent links, extra solver controls or missing retained fields
            # must fail even when an attacker rebuilds the outer file manifest.
            root = temp / "normal"
            checkpoint_path = root / "checkpoint.json"
            checkpoint = s.gs.read(checkpoint_path)
            for mutation in ("parent", "time control", "retained field"):
                with self.subTest(mutation=mutation):
                    target = {"parent": root / "history/checkpoint-210.json",
                              "time control": root / "system/controlDict",
                              "retained field": root / checkpoint["result"]["source_time_folder"] / "uniform/time"}[mutation]
                    original = target.read_bytes()
                    target.write_bytes(original + b"\n// altered\n")
                    updated = copy.deepcopy(checkpoint)
                    updated["manifest"] = s.manifest(root)
                    s.gs.dump(checkpoint_path, updated)
                    with self.assertRaises(AssertionError):
                        s.replay(root)
                    target.write_bytes(original)
                    s.gs.dump(checkpoint_path, checkpoint)


if __name__ == "__main__":
    unittest.main()
