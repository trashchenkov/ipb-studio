"""Exercise short KG control dictionaries and solver chronology without OpenFOAM."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "femm"))

PLAN = {
    "dense": (.05, False, False),
    "dense_restart": (.05, True, False),
    "sparse": (.15, False, False),
    "sparse_restart": (.15, True, False),
    "production": (10, False, False),
    "refined": (.05, False, True),
}


@unittest.skipUnless(all(importlib.util.find_spec(p) for p in ("numpy", "scipy", "triangle")),
                     "Dedicated CFD dependencies")
class StartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import openfoam_kg_startup
        cls.startup = openfoam_kg_startup

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = {"conditions": {"gap_m": .02845, "freefall_m_s": .02845}}

    def test_factorial_controls_keep_cold_step_and_only_refine_requested_case(self):
        self.assertEqual(self.startup.PLAN, PLAN)
        for key, (interval, restart, refined) in PLAN.items():
            with self.subTest(key=key):
                root = self.root / key
                end = .15 if restart else .30
                self.assertIsNone(self.startup.configure(root, self.job, key, end))
                text = (root / "system/controlDict").read_text()
                self.assertIn("writeControl adjustableRunTime;", text)
                self.assertIn("adjustTimeStep yes;", text)
                for field, expected in {"writeInterval": interval, "purgeWrite": 0,
                                        "deltaT": .001, "endTime": end,
                                        "maxCo": .125 if refined else .25,
                                        "maxDeltaT": .025 if refined else .05}.items():
                    values = re.findall(r"(?m)^\s*" + field + r"\s+([^;]+);", text)
                    self.assertEqual(len(values), 1, field)
                    self.assertAlmostEqual(float(values[0]), expected, places=13, msg=field)

    def test_restart_takes_pressure_from_the_configured_cell(self):
        job = dict(self.job, cells=2)
        self.startup.configure(self.root, job, "dense_restart", .15)
        fv = self.root / "system/fvSolution"
        fv.write_text("pRefCell 1;\npRefValue 105100;\n")
        field = self.root / "0.15/p"
        field.parent.mkdir()
        raw = "internalField nonuniform List<scalar> 2 (104000 104712.75);\n"
        field.write_text(raw)
        with redirect_stdout(io.StringIO()):
            anchor = self.startup.configure(self.root, job, "dense_restart", .30)
        self.assertEqual(anchor["new_reference_Pa"], 104712.75)
        self.assertEqual(anchor["previous_reference_Pa"], 105100)
        self.assertEqual(fv.read_text(), "pRefCell 1;\npRefValue 104712.75;\n")
        self.assertEqual(field.read_text(), raw)

    def case(self, key, split=15, start=0, stop=30, last=.30):
        """Produce one-second free-fall units with cumulative indices across restarts."""
        interval, restart, _ = PLAN[key]
        root = self.root / f"{key}-{start}-{stop}"
        root.mkdir()
        (root / "job.json").write_text(json.dumps(self.job))
        times = [i / 100 for i in range(30)] + [last]
        segments = [(.15, start, split), (.30, split, stop)] if restart else [(.30, start, stop)]
        for end, first, final in segments:
            lines = ["Courant Number mean: 0 max: 0", "Starting time loop"]
            for i in range(first + 1, final + 1):
                dt = times[i] - times[i - 1]
                lines.extend(["Courant Number mean: 0.01 max: 0.10",
                              f"deltaT = {dt:.12g}", f"Time = {times[i]:.12g}"])
                if i % round(interval * 100) == 0:
                    folder = root / f"{times[i]:.12g}"
                    (folder / "uniform").mkdir(parents=True)
                    (folder / "uniform/time").write_text(
                        f'value {times[i]};\nname "{folder.name}";\nindex {i};\n'
                        f'deltaT {dt:.12g};\ndeltaT0 {dt:.12g};\n')
                    for name in ("p", "p_rgh", "T", "U", "phi"):
                        (folder / name).write_text("synthetic\n")
            (root / f"solve-{end}.log").write_text("\n".join(lines) + "\nEnd\n")
        return root

    def test_single_and_restarted_histories_match_cumulative_counters(self):
        for key, (interval, restart, refined) in PLAN.items():
            with self.subTest(key=key):
                history = self.startup.check_history(self.case(key), key, self.job)
                self.assertEqual(history["steps"]["samples"], 30)
                self.assertEqual(history["write_interval"], interval)
                self.assertIs(history["restarted"], restart)
                self.assertEqual(history["target_Co"], .125 if refined else .25)
                self.assertEqual(len(history["logs"]), 2 if restart else 1)

    def test_refined_threshold_distinct_from_common_courant_reference(self):
        for key, expected in (("dense", 0), ("refined", 1)):
            root = self.case(key)
            path = root / "solve-0.3.log"
            path.write_text(path.read_text().replace("max: 0.10", "max: 0.18", 1))
            history = self.startup.check_history(root, key, self.job)
            self.assertEqual(history["above_target"], expected)
            self.assertEqual(history["steps"]["steps_above_reference"], 0)

    def test_restart_boundary_cannot_split_a_continuous_log_at_the_wrong_step(self):
        key = "sparse_restart"
        root = self.case(key, split=14)
        with self.assertRaises((ValueError, AssertionError)):
            self.startup.check_history(root, key, self.job)

    def test_production_prefix_requires_zero_origin_and_nearby_end(self):
        key = "production"
        # No writes are due during this short prefix of a 10-unit write interval.
        result = self.startup.check_history(self.case(key, last=.304), key, self.job)
        self.assertIsInstance(result, dict)
        with self.assertRaises((ValueError, AssertionError)):
            self.startup.check_history(self.case(key, start=1), key, self.job)
        with self.assertRaises((ValueError, AssertionError)):
            self.startup.check_history(self.case(key, stop=27), key, self.job)

    def test_first_log_cannot_disappear_on_restart(self):
        key = "dense_restart"
        root = self.case(key)
        (root / "solve-0.15.log").unlink()
        with self.assertRaises((ValueError, AssertionError)):
            self.startup.check_history(root, key, self.job)

    def test_each_saved_time_must_match_its_logged_step(self):
        key = "dense_restart"
        root = self.case(key)
        path = root / "0.2/uniform/time"
        raw = path.read_text()
        for field, changed in (("value 0.2;", "value 0.201;"),
                               ("index 20;", "index 5;"),
                               ("deltaT 0.01;", "deltaT 0.02;"),
                               ("deltaT 0.01;", "deltaT 0.01;\ndeltaT 0.01;"),
                               ("deltaT 0.01;", "")):
            with self.subTest(field=field, changed=changed):
                self.assertIn(field, raw)
                path.write_text(raw.replace(field, changed))
                with self.assertRaises((ValueError, AssertionError)):
                    self.startup.check_history(root, key, self.job)
        path.unlink()
        with self.assertRaises((ValueError, AssertionError)):
            self.startup.check_history(root, key, self.job)


if __name__ == "__main__":
    unittest.main()
