"""Offline checks for pairing KG Courant measurements and solver time steps."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import kg_courant_log as diagnostic


def reading(maximum):
    return f"Courant Number mean: 0 max: {maximum}\n"


def step(maximum, dt, t):
    return reading(maximum) + f"deltaT = {dt}\nTime = {t}\n"


class CourantTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "radial"
        self.root.mkdir()
        self.job = self.root / "job.json"
        self.job.write_text(json.dumps({"conditions": {"gap_m": .02, "freefall_m_s": .1}}))

    def test_startup_reading_is_not_a_step_and_equal_is_not_above(self):
        path = self.root / "solve-0.15.log"
        path.write_text("Time   : 15:12:03\n" + reading(.99) + "\nStarting time loop\n\n"
                        + step(.25, "1e-3", .001) + step(.26, .002, .003))
        result = diagnostic.summarize(self.root)
        log, = result["logs"]
        self.assertEqual(log["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(log["excluded_initial_Courant"], .99)
        self.assertEqual(log["samples"], 2)
        self.assertEqual(log["steps_above_reference"], 1)
        self.assertEqual(log["max_logged_Courant"], .26)
        self.assertAlmostEqual(log["median_dt_freefall"], .0075)
        self.assertAlmostEqual(log["final_dt_freefall"], .01)
        self.assertFalse(result["last_20_freefall"]["full_window"])

    def test_numeric_file_order_and_open_left_boundary_of_final_window(self):
        # 20 freefall units are four seconds for this job. Use an exactly
        # representable scale to put the first step on the window boundary.
        self.job.write_text('{"conditions":{"gap_m":0.25,"freefall_m_s":1}}')
        (self.root / "solve-8.log").write_text(reading(.88) + step(.32, 2, 2))
        (self.root / "solve-28.log").write_text(reading(.93) + step(.23, 1, 3)
                                                + step(.22, 2, 5) + step(.24, 2, 7))
        result = diagnostic.summarize(self.root)
        self.assertEqual([log["file"] for log in result["logs"]], ["solve-8.log", "solve-28.log"])
        self.assertEqual(result["full_history"]["steps_above_reference"], 1)
        self.assertEqual(result["full_history"]["max_logged_Courant"], .32)
        window = result["last_20_freefall"]
        self.assertTrue(window["full_window"])
        self.assertEqual(window["samples"], 3)
        self.assertEqual(window["steps_above_reference"], 0)
        self.assertEqual(window["max_logged_Courant"], .24)
        self.assertEqual(window["min_dt_freefall"], 4)
        self.assertEqual(window["median_dt_freefall"], 8)

    def test_single_late_checkpoint_does_not_imply_a_full_window(self):
        (self.root / "solve-90.log").write_text(step(.21, .01, 18))
        result = diagnostic.summarize(self.root)
        self.assertFalse(result["last_20_freefall"]["full_window"])
        self.assertAlmostEqual(result["end_freefall"], 90)
        self.assertIsNone(result["logs"][0]["excluded_initial_Courant"])

    def test_malformed_steps_are_not_silently_dropped(self):
        with self.assertRaisesRegex(ValueError, "no solve"):
            diagnostic.summarize(self.root)
        path = self.root / "solve-30.log"
        for text in ("", reading(.1), reading(.1) + "Starting time loop\ndeltaT = .1\nTime = .1\n",
                     reading(.1) + "deltaT = .1\n", reading(.1) + "Time = .1\n",
                     reading(.1) + "deltaT = .1\ndeltaT = .2\nTime = .2\n",
                     step("NaN", .1, .1), step(.1, "inf", .1), step(.1, -.1, .1),
                     step(.1, .1, .1) + reading(.1) + step(.2, .1, .2),
                     step(.1, .1, .1) + step(.2, .1, .1)):
            with self.subTest(text=text), self.assertRaises(ValueError):
                path.write_text(text)
                diagnostic.summarize(self.root)

    def test_restart_gap_or_overlap_is_rejected(self):
        (self.root / "solve-30.log").write_text(step(.1, .1, 6))
        for t in (5.9, 6.2):
            with self.subTest(t=t), self.assertRaisesRegex(ValueError, "discontinuous"):
                (self.root / "solve-60.log").write_text(step(.1, .1, t))
                diagnostic.summarize(self.root)

    def test_cli_two_directories_and_no_overwrite(self):
        second = self.root.parent / "angular"
        second.mkdir()
        (second / "job.json").write_bytes(self.job.read_bytes())
        for path in (self.root, second):
            (path / "solve-30.log").write_text(step(.2, .1, 6))
        out = self.root.parent / "courant.json"
        command = [sys.executable, "-ISB", diagnostic.__file__, "--root", self.root,
                   "--root", second, "--out", out]
        subprocess.run(command, check=True)
        data = json.loads(out.read_bytes())
        self.assertEqual(set(data["cases"]), {"radial", "angular"})
        self.assertTrue(data["diagnostic_only"])
        self.assertEqual(data["reference_Courant"], .25)
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
