import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import historical_fault_replay as replay


class HistoricalFaultReplayTests(unittest.TestCase):
    def test_original_offline_fixture_preserves_modern_rejection_and_historical_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            result = replay.replay(Path(directory) / "replay")
        self.assertTrue(result["modern_missing_WST_rejected"])
        self.assertTrue(result["historical_replay_passed"])
        self.assertTrue(result["changed_result_rejected"])
        self.assertFalse(result["network_access_required"])

    def test_changed_raw_csv_is_rejected_even_with_unmodified_saved_result(self):
        with tempfile.TemporaryDirectory() as directory:
            case = Path(directory) / "raw"
            replay.unpack_fixture(case)
            path = case / "results_bonded.csv"
            lines = path.read_text().splitlines()
            row = lines[1].split(",")
            row[4] = str(float(row[4]) + 1)
            lines[1] = ",".join(row)
            path.write_text("\n".join(lines) + "\n")
            result = replay.check(case, historical=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Saved electromagnetic result does not match raw FEMM output", result.stderr)

    def test_archive_or_provenance_corruption_is_rejected_before_extracting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "wrong.zip"
            archive.write_bytes((replay.FIXTURE / "raw.zip").read_bytes() + b"changed")
            with self.assertRaisesRegex(AssertionError, "archive digest"):
                replay.unpack_fixture(root / "case", archive=archive)
            self.assertFalse((root / "case").exists())
            manifest = root / "provenance.json"
            value = json.loads((replay.FIXTURE / "provenance.json").read_text())
            value["run_id"] += 1
            manifest.write_text(json.dumps(value))
            with self.assertRaises(AssertionError):
                replay.unpack_fixture(root / "case", manifest=manifest)
            self.assertFalse((root / "case").exists())


if __name__ == "__main__":
    unittest.main()
