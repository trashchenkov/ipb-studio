"""Temperature-dependent material assignment and raw-output publication checks."""
import copy
import csv
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "femm/example_job.json").read_text(encoding="utf-8"))


class TemperatureMaterialsTests(unittest.TestCase):
    def generate(self, job):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            source = folder / "source.json"
            source.write_text(json.dumps(job), encoding="utf-8")
            run = subprocess.run(
                [sys.executable, str(ROOT / "femm/generate.py"), "--job", str(source), "--outdir", str(folder)],
                capture_output=True, text=True,
            )
            lua = folder / f"case_{job['electrical']['mode']}.lua"
            return run, lua.read_text(encoding="utf-8") if lua.exists() else ""

    def test_six_temperatures_set_six_conductivities_and_correct_regions(self):
        job = copy.deepcopy(BASE)
        temperatures = {ph: {"conductor_C": 30 + 20 * k, "shell_C": 25 + 10 * k} for k, ph in enumerate("ABC")}
        job["materials"]["phase_temperatures_C"] = temperatures
        run, lua = self.generate(job)
        self.assertEqual(run.returncode, 0, run.stderr)
        for k, ph in enumerate("ABC", 1):
            for material, key in (("Conductor", "conductor_C"), ("Shell", "shell_C")):
                match = re.search(rf'mi_addmaterial\("{material}_{ph}",1,1,0,0,([^\)]+)\)', lua)
                self.assertIsNotNone(match)
                expected = 1e-6 / (BASE["materials"]["rho20_ohm_m"] * (1 + BASE["materials"]["alpha_per_K"] * (temperatures[ph][key] - 20)))
                self.assertAlmostEqual(float(match.group(1)) / expected, 1, places=10)
            self.assertRegex(lua, rf'label\([^\n]+"Conductor_{ph}","phase_{k}",{k},')
            self.assertRegex(lua, rf'label\([^\n]+"Shell_{ph}","bonded_shells",{10+k},')

    def test_legacy_uniform_temperatures_keep_the_same_conductivity(self):
        run, lua = self.generate(BASE)
        self.assertEqual(run.returncode, 0, run.stderr)
        for material, key in (("Conductor", "conductor_C"), ("Shell", "shell_C")):
            values = re.findall(rf'mi_addmaterial\("{material}_[ABC]",1,1,0,0,([^\)]+)\)', lua)
            self.assertEqual(len(values), 3)
            self.assertEqual(len(set(values)), 1)
            expected = 1e-6 / (BASE["materials"]["rho20_ohm_m"] * (1 + BASE["materials"]["alpha_per_K"] * (BASE["materials"][key] - 20)))
            self.assertAlmostEqual(float(values[0]) / expected, 1, places=10)

    def test_partial_or_nonphysical_temperature_maps_reject(self):
        valid = {ph: {"conductor_C": 50, "shell_C": 40} for ph in "ABC"}
        cases = [[], {"A": valid["A"]}, {**valid, "C": {"shell_C": 40}}]
        for value in ("50", True, float("nan"), float("inf"), -300):
            bad = copy.deepcopy(valid)
            bad["B"]["conductor_C"] = value
            cases.append(bad)
        for temperatures in cases:
            with self.subTest(temperatures=temperatures):
                job = copy.deepcopy(BASE)
                job["materials"]["phase_temperatures_C"] = temperatures
                run, _ = self.generate(job)
                self.assertNotEqual(run.returncode, 0)


class PublicationChecksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        (self.folder / "job.json").write_text(json.dumps(BASE), encoding="utf-8")
        with (self.folder / "results_bonded.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["region", "phase", "I_re_peak_A", "I_im_peak_A", "P_W_per_m", "area_m2"])
            peak = BASE["electrical"]["phase_current_rms_A"] * math.sqrt(2)
            for k, angle in enumerate((0, -120, 120), 1):
                writer.writerow(["main", k, peak * math.cos(math.radians(angle)), peak * math.sin(math.radians(angle)), 10, .01])
                writer.writerow(["shell", k, 0, 0, 1, .02])
        with (self.folder / "field_bonded.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["x_mm", "y_mm", "Bx_re_T", "Bx_im_T", "By_re_T", "By_im_T"])
            writer.writerows([x, y, 0, 0, 0, 0] for y in range(61) for x in range(121))
        result = self.process()
        self.assertEqual(result.returncode, 0, result.stderr)

    def process(self, *extra):
        return subprocess.run([sys.executable, str(ROOT / "femm/process.py"), "--dir", str(self.folder), *extra], capture_output=True, text=True)

    def test_revalidation_preserves_coupled_metadata_without_rewriting(self):
        path = self.folder / "ipb_result.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        # The dedicated JS validator checks thermal semantics; this stage
        # must preserve them while rechecking the raw electromagnetic data.
        saved["result"]["thermal"] = {"schema": "test-metadata", "history": [1, 2]}
        saved["requested_job"] = copy.deepcopy(BASE)
        path.write_text(json.dumps(saved), encoding="utf-8")
        before = path.read_bytes()
        result = self.process("--check-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_bytes(), before)

    def test_revalidation_rejects_saved_losses_that_disagree_with_csv(self):
        path = self.folder / "ipb_result.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["result"]["regions"][0]["P_W_per_m"] *= 2
        path.write_text(json.dumps(saved), encoding="utf-8")
        result = self.process("--check-only")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match", result.stderr)

    def test_revalidation_rejects_mismatched_material_temperatures(self):
        path = self.folder / "ipb_result.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["job"]["materials"]["conductor_C"] = 20
        path.write_text(json.dumps(saved), encoding="utf-8")
        result = self.process("--check-only")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("job does not match", result.stderr)


if __name__ == "__main__":
    unittest.main()
