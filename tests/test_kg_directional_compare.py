"""The two artificial fields in these tests check data flow and quadrature only."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),
                     "Dedicated KG dependencies")
class DirectionalComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import openfoam_kg_directional_compare as comparison
        cls.study = comparison
        cls.fixture = comparison.pinned(comparison.FIXTURE, comparison.FIXTURE_SHA256)
        spec = importlib.util.spec_from_file_location("kg_wall_replay", comparison.FIXTURE.with_name("replay.py"))
        cls.wall = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.wall)

    def test_signed_interaction_both_paths(self):
        d = self.study.contrast(medium=3, radial=4, angular=1, fine=6)
        self.assertEqual(d, dict(radial_at_nt288=1, radial_at_nt576=5,
                                 angular_at_nr24=-2, angular_at_nr48=2, interaction=4, total=3))
        self.assertEqual(d["total"], d["radial_at_nt288"] + d["angular_at_nr48"])
        self.assertEqual(d["total"], d["angular_at_nr24"] + d["radial_at_nt576"])
        self.assertEqual(d["interaction"], d["angular_at_nr48"] - d["angular_at_nr24"])

    def test_retained_grids_match_original_chord_replay(self):
        rows = self.study.retained_rows(self.fixture["case"], self.fixture["sources"])
        reference = self.wall.replay()["pairs"]["medium_to_fine"]["walls"]
        self.assertEqual((rows["medium"]["end_freefall"], rows["fine"]["end_freefall"]), (540, 180))
        for wall in self.study.WALLS:
            old = reference[wall]
            for key, value in (("whole", old["net"]), ("upper_30_deg", old["upper_cap_by_half_angle"]["30"]),
                               ("outside_30_deg", old["rest_outside_30deg"])):
                self.assertAlmostEqual(rows["fine"]["flux"][wall][key] - rows["medium"]["flux"][wall][key],
                                       value, places=13)

    def synthetic_checkpoint(self, directory, level):
        import numpy as np

        # Coalesce pairs of fine faces, or duplicate every medium face. The two
        # operations conserve the heat rate on every original polygon chord.
        base = "fine" if level == "radial" else "medium"
        source = self.fixture["sources"][base]
        nr, nt = self.study.GRIDS[level]
        values = np.full((nr, nt), self.fixture["case"]["Tmean_K"])
        for index, wall in ((0, "hot"), (-1, "cold")):
            row = np.asarray(source[wall + "_row_K"])
            values[index] = row.reshape(nt, 2).mean(axis=1) if level == "radial" else np.repeat(row, 2)
        root = directory / level
        root.mkdir()
        np.savez_compressed(root / "checkpoint-field.npz", T_K=values.ravel())
        result = dict(level=level, state="converged", complete=True, end_freefall=180,
                      job=dict(radial_intervals=nr, angular_intervals=nt),
                      actual_steps=dict(median_dt_freefall=.003, samples=6000),
                      snapshots=[dict(source["expected"], time_freefall=180)])
        (root / "checkpoint.json").write_text(json.dumps(result))
        return root, result

    def test_replay_compare_with_mixed_grids_and_no_output_overwrite(self):
        s = self.study
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            radial, r = self.synthetic_checkpoint(folder, "radial")
            angular, a = self.synthetic_checkpoint(folder, "angular")
            paths = []

            def replay(path):
                paths.append(path)
                return {radial: r, angular: a}[path]

            with patch.dict(sys.modules, {"openfoam_kg_directional": SimpleNamespace(replay=replay)}):
                out = folder / "out"
                result = s.compare(radial, angular, out)
                self.assertEqual(paths, [radial, angular])
                self.assertEqual(json.loads((out / "result.json").read_bytes()), result)
                self.assertNotIn(str(folder), (out / "result.json").read_text())
                self.assertIn("Interaction", (out / "REPORT.md").read_text())
                self.assertTrue(result["all_grids_confirmed"])
                self.assertFalse(result["full_validation_passed"])
                self.assertFalse(result["mixed_grid_time_refinement_included"])
                for name, path in (("radial", radial), ("angular", angular)):
                    row = result["rows"][name]
                    self.assertEqual(row["origin"]["checkpoint_sha256"], s.sha(path / "checkpoint.json"))
                    self.assertEqual(row["origin"]["field_sha256"], s.sha(path / "checkpoint-field.npz"))
                    self.assertEqual(row["actual_steps"]["samples"], 6000)
                for wall in s.WALLS:
                    regions = result["effects"][wall]
                    for key, value in regions["whole"].items():
                        self.assertAlmostEqual(value, regions["upper_30_deg"][key] + regions["outside_30_deg"][key])
                    for d in regions.values():
                        self.assertAlmostEqual(d["interaction"], 0, places=11)
                        self.assertAlmostEqual(d["angular_at_nr24"], 0, places=11)
                        self.assertAlmostEqual(d["radial_at_nt288"], d["total"], places=11)
                with self.assertRaises(FileExistsError):
                    s.compare(radial, angular, out)
                with self.assertRaisesRegex(ValueError, "outside the checkpoint"):
                    s.compare(radial, angular, radial / "out")
                self.assertEqual(json.loads((out / "result.json").read_bytes()), result)

    def test_standalone_summary_rejects_edited_contrast_and_temperature(self):
        s = self.study
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            radial, r = self.synthetic_checkpoint(folder, "radial")
            angular, a = self.synthetic_checkpoint(folder, "angular")
            stub = SimpleNamespace(replay={radial: r, angular: a}.__getitem__)
            with patch.dict(sys.modules, {"openfoam_kg_directional": stub}):
                result = s.compare(radial, angular, folder / "out")
            source = folder / "out" / "result.json"
            s.verify_summary(source)
            altered = folder / "changed.json"
            result["effects"]["hot"]["upper_30_deg"]["interaction"] += .001
            altered.write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError, "arithmetic"):
                s.verify_summary(altered)
            result = json.loads(source.read_bytes())
            result["rows"]["angular"]["temperatures"]["cold_row_K"][10] += .1
            altered.write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError, "Wall flux"):
                s.verify_summary(altered)

    def test_incomplete_checkpoints_emit_no_contrasts(self):
        s = self.study
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            radial, r = self.synthetic_checkpoint(folder, "radial")
            angular, a = self.synthetic_checkpoint(folder, "angular")
            stub = SimpleNamespace(replay={radial: r, angular: a}.__getitem__)
            with patch.dict(sys.modules, {"openfoam_kg_directional": stub}):
                for state in ("running", "unresolved"):
                    a.update(state=state, complete=False)
                    result = s.compare(radial, angular, folder / state)
                    self.assertFalse(result["all_grids_confirmed"])
                    self.assertEqual(result["effects"], {})
                    self.assertIn("withheld", s.report(result))
                with self.assertRaisesRegex(ValueError, "Wrong directional checkpoint"):
                    s.compare(angular, radial, folder / "swapped")
                self.assertFalse((folder / "swapped").exists())

    def test_wrong_mesh_status_or_mutated_flux_rejected(self):
        s = self.study
        with tempfile.TemporaryDirectory() as tmp:
            path, result = self.synthetic_checkpoint(Path(tmp), "angular")
            with self.assertRaisesRegex(ValueError, "Wrong directional checkpoint"):
                s.checkpoint_row(self.fixture["case"], path, "radial", dict(result, level="radial"))
            with self.assertRaisesRegex(ValueError, "Inconsistent completion"):
                s.checkpoint_row(self.fixture["case"], path, "angular", dict(result, complete=False))
            result["snapshots"][0]["hot_W_per_m"] += .01
            with self.assertRaisesRegex(ValueError, "Wall flux mismatch"):
                s.checkpoint_row(self.fixture["case"], path, "angular", result)
