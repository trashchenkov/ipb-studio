"""Roundoff portability using the actual published electrical studies."""
import copy
import importlib
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
from numeric_validation import same_numeric
import shell_network as network


ARCHIVES = (
    ("shell-connections", 47163476667, "publish_shell_connection_study", "IPB finite end resistance study"),
    ("shell-length", 47174125044, "publish_shell_length_study", "IPB physical length and end resistance study"),
    ("shell-unequal", 47335831401, "publish_shell_unequal_study", "IPB unequal end-link resistance study"),
    ("metallic-return", 47341099866, "publish_metallic_return_study", "IPB explicit metallic return study"),
    ("shell-intermediate", 48109928085, "publish_shell_intermediate_study", "IPB intermediate floating bonding study"),
)


def direct_jobs(data):
    for case in data["cases"]:
        if "job" in case:
            yield case["job"]
        elif "actual" in case:
            yield case["actual"]["job"]
        else:
            yield from (section["job"] for section in case["direct_sections"])


class NumericComparisonTests(unittest.TestCase):
    def test_roundoff_preserves_nested_json_structure(self):
        a = {"values": [12000., -1.23e-5, 0., 1], "checked": True, "mode": "prescribed_shells", "none": None}
        b = copy.deepcopy(a)
        b["values"] = [math.nextafter(value, math.inf) for value in a["values"]]
        self.assertTrue(same_numeric(a, b))
        self.assertTrue(same_numeric(1, 1.))
        from publish_metallic_return_study import same_numeric as exported
        self.assertIs(same_numeric, exported)

    def test_nonfinite_values_are_rejected_on_either_side(self):
        for value in (math.inf, -math.inf, math.nan):
            for a, b in ((value, value), (value, 1.), (1., value)):
                with self.subTest(a=a, b=b):
                    self.assertFalse(same_numeric({"value": [a]}, {"value": [b]}))

    def test_types_keys_lengths_and_material_changes_are_not_roundoff(self):
        for a, b in ((True, 1), (False, 0.), (1, True), ("1", 1),
                     ({"a": 1}, {"a": 1, "b": 0}), ({"a": 1}, {}),
                     ([1, 2], [1]), ([1], (1,)), (12000., 12000.001),
                     ({"conductivity_MSm": 58.}, {"conductivity_MSm": 57.99})):
            with self.subTest(a=a, b=b):
                self.assertFalse(same_numeric(a, b))


class PublishedStudyReplayTests(unittest.TestCase):
    def publish(self, spec, data):
        kind, run_id, module_name, workflow_name = spec
        module = importlib.import_module(module_name)
        run = dict(id=run_id, name=workflow_name, status="completed", conclusion="success",
                   head_branch="main", head_sha=data["provenance"]["source_commit_sha"],
                   head_repository={"full_name": "trashchenkov/ipb-studio"}, run_attempt=1, created_at="2026-12-09T00:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            (source / "study.json").write_text(json.dumps(data), encoding="utf-8")
            original = ROOT / "studies" / kind / f"run-{run_id}.md"
            shutil.copyfile(original, source / "REPORT.md")
            module.publish(run, source, root / "published", "trashchenkov/ipb-studio")
            self.assertTrue((root / "published" / f"run-{run_id}/attempt-1/result.json").is_file())

    def archived(self, spec):
        kind, run_id, *_ = spec
        return json.loads((ROOT / "studies" / kind / f"run-{run_id}.json").read_text())

    def test_all_five_published_studies_replay_on_this_architecture(self):
        for spec in ARCHIVES:
            with self.subTest(study=spec[0]):
                self.publish(spec, self.archived(spec))

    def test_all_five_publishers_accept_a_one_ulp_phasor_difference(self):
        for spec in ARCHIVES:
            with self.subTest(study=spec[0]):
                data = self.archived(spec)
                for job in direct_jobs(data):
                    for phasor in job["electrical"]["shell_phasors_rms_A"]:
                        for component in ("re", "im"):
                            phasor[component] = math.nextafter(phasor[component], math.inf)
                self.publish(spec, data)

    def test_all_five_publishers_reject_a_changed_current(self):
        for spec in ARCHIVES:
            with self.subTest(study=spec[0]):
                data = self.archived(spec)
                next(direct_jobs(data))["electrical"]["shell_phasors_rms_A"][0]["re"] += .001
                with self.assertRaises(AssertionError):
                    self.publish(spec, data)


class DirectNetworkReplayTests(unittest.TestCase):
    def test_retained_fixture_has_exact_source_hashes_and_full_raw_inputs(self):
        from replay_network_fixture import unpack
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "calculation"
            meta = unpack(destination)
            self.assertEqual(meta["run_id"], 48099657516)
            for part in ("basis/isolated", "basis/basis_a", "basis/basis_b", "basis/bonded",
                         "sections/001", "sections/002"):
                folder = destination / "payload" / part
                self.assertTrue((folder / "job.json").is_file())
                self.assertTrue((folder / "ipb_result.json").is_file())
                for name in ("results_*.csv", "forces_*.csv", "field_*.csv", "circuits_*.csv"):
                    self.assertEqual(len(list(folder.glob(name))), 1)

    def read(self, alter):
        # This committed packet contains actual FEMM fields/circuit outputs.
        # Only process.py's separate raw-CSV replay is mocked; read_direct's
        # current, voltage, power, area, material and job checks all execute.
        packet = ROOT / "studies/networks/run-48095778320/circular-custom/section-001.json"
        raw = json.loads(packet.read_text())
        expected = copy.deepcopy(raw["job"])
        alter(expected)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "sections/001"
            folder.mkdir(parents=True)
            shutil.copyfile(packet, folder / "ipb_result.json")
            with patch.object(network.subprocess, "run") as process:
                result = network.read_direct(folder, expected, root)
                process.assert_called_once()
            return result

    def test_direct_network_replay_accepts_reidentified_phasor_roundoff(self):
        def alter(job):
            z = job["electrical"]["shell_phasors_rms_A"][0]
            z["re"] = math.nextafter(z["re"], math.inf)
        result = self.read(alter)
        self.assertGreater(result["losses_W_per_m"]["total"], 0)

    def test_direct_network_replay_rejects_changed_current_or_material(self):
        def current(job):
            job["electrical"]["shell_phasors_rms_A"][0]["re"] += .001
        def material(job):
            job["materials"]["rho20_ohm_m"] *= .99
        for alter in (current, material):
            with self.subTest(alter=alter.__name__), self.assertRaises(AssertionError):
                self.read(alter)


if __name__ == "__main__":
    unittest.main()
