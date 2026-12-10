"""Two independently refined KG meshes and their restart protocol, without CFD."""
from contextlib import redirect_stdout
import hashlib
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


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synthetic_command(root, arguments, log_name):
    """Generate transport fixtures only. No computed flow is used as reference data."""
    import numpy as np
    import openfoam_gap_study as of
    import openfoam_kg_properties as prop

    if arguments == ["checkMesh"]:
        (root / log_name).write_text("Mesh OK.\n")
        return "Mesh OK.\n"
    job = json.loads((root / "job.json").read_text())
    c = job["conditions"]
    unit = prop.L / c["freefall_m_s"]
    with np.load(root / "mesh.npz", allow_pickle=False) as data:
        distances = data["face_owner_normal_distance"]
        areas, normals = data["face_areas"], data["face_normals"]

    # Select an artificial uniform temperature so the two boundary integrals
    # match. Scale p by T/Tmean to preserve the mass of the closed cavity.
    faces, conductance = {}, {}
    for wall in ("hot", "cold"):
        patch = job["patches"][wall]
        idx = faces[wall] = slice(patch["start"], patch["start"] + patch["count"])
        conductance[wall] = prop.conductivity(c["T" + wall + "_K"], job) * np.sum(areas[idx] / distances[idx])
    temperature = sum(c["T" + wall + "_K"] * g for wall, g in conductance.items()) / sum(conductance.values())
    pressure = job["initial_pressure_Pa"] * temperature / c["Tmean_K"]

    if arguments == [prop.SOLVER, "-postProcess", "-func", "grad(T)", "-latestTime"]:
        patches = []
        for wall, idx in faces.items():
            grad = normals[idx] * ((c["T" + wall + "_K"] - temperature) / distances[idx])[:, None]
            vectors = of.foam_list([of.vector(row) for row in grad])
            patches.append(wall + "\n{\nvalue nonuniform List<vector>\n" + vectors + ";\n}")
        latest = of.time_dirs(root)[-1][1]
        (latest / "grad(T)").write_text("boundaryField\n{\n" + "\n".join(patches) + "\n}\n")
        log = "Synthetic boundary gradients\n"
    elif arguments == [prop.SOLVER]:
        control = (root / "system/controlDict").read_text()
        end = round(float(re.search(r"(?m)^endTime\s+([^;]+);", control)[1]) / unit)
        previous = of.time_dirs(root)
        start = round(previous[-1][0] / unit) if previous else 0
        assert end == start + 30 and log_name == f"solve-{end}.log"
        dt = unit / 40
        for t in range(start + 10, end + 1, 10):
            folder = root / of.number(t * unit)
            shutil.copytree(root / "0", folder)
            for field, value in (("T", temperature), ("p", pressure), ("p_rgh", pressure)):
                path = folder / field
                text, count = re.subn(r"(\binternalField\s+uniform\s+)[^;]+;",
                                      lambda m: m[1] + of.number(value) + ";", path.read_text())
                assert count == 1
                path.write_text(text)
            for name in ("rho", "phi", "h", "dpdt"):
                (folder / name).write_text(f"Synthetic {name} at {t}\n")
            (folder / "uniform").mkdir()
            (folder / "uniform/time").write_text(f"value {t*unit:.17g}; deltaT {dt:.17g};\n")
        log = "".join(f"deltaT = {dt:.17g}\nTime = {i * dt:.17g}\n"
                      for i in range(start * 40 + 1, end * 40 + 1))
    else:
        raise AssertionError(f"Unexpected command {arguments!r}")
    (root / log_name).write_text(log)
    return log


@unittest.skipUnless(all(importlib.util.find_spec(p) for p in ("numpy", "scipy", "triangle")),
                     "Dedicated CFD dependencies")
class DirectionalStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import openfoam_kg_directional as study
        import openfoam_gap_study as of
        cls.study = study
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.base = Path(cls.tmp.name)
        cls.env = patch.dict("os.environ", {"IPB_OPENFOAM_VERSION": "2512"})
        cls.env.start()
        cls.addClassCleanup(cls.env.stop)
        with patch.object(of, "command", side_effect=synthetic_command), redirect_stdout(io.StringIO()):
            for level, stop in (("radial", 150), ("angular", 30)):
                for end in range(30, stop + 1, 30):
                    study.advance(cls.base / level, level, end, cls.base / f"{level}-{end}")
        cls.no_solver = patch.object(of, "command", side_effect=AssertionError("replay invoked a solver"))
        cls.commands = cls.no_solver.start()
        cls.addClassCleanup(cls.no_solver.stop)

    def setUp(self):
        self.commands.reset_mock()

    def tearDown(self):
        self.commands.assert_not_called()

    def test_same_cell_count_does_not_identify_the_refined_direction(self):
        for level, nr, nt, end in (("radial", 48, 288, 150), ("angular", 24, 576, 30)):
            with self.subTest(level=level):
                result = self.study.replay(self.base / level)
                self.assertEqual(result, json.loads((self.base / f"{level}-{end}/result.json").read_text()))
                self.assertEqual(result["level"], level)
                job = result["job"]
                self.assertEqual((job["radial_intervals"], job["angular_intervals"], job["cells"]),
                                 (nr, nt, 13824))
                self.assertAlmostEqual(job["initial_mass_kg_per_m"], .006379599976505104, places=13)
                self.assertEqual(result["end_freefall"], end)
                self.assertAlmostEqual(result["actual_steps"]["median_dt_freefall"], .025)
                self.assertTrue(result["checks"]["accepted"])
                self.assertTrue(result["native_wall_gradient"]["passed"])
                self.assertEqual(result["state"], "converged" if level == "radial" else "running")
                self.assertEqual(result["complete"], level == "radial")

    def test_two_eligible_windows_and_pressure_preserving_restart(self):
        root = self.base / "radial"
        result = self.study.replay(root)
        stages = result["stages"]
        self.assertEqual([s["end_freefall"] for s in stages], [30, 60, 90, 120, 150])
        self.assertEqual([s["confirmation"]["eligible"] for s in stages], [False] * 3 + [True, True])
        self.assertEqual([s["confirmation"]["confirmed"] for s in stages], [False] * 4 + [True])
        self.assertIsNone(stages[0]["pressure_anchor"])
        for stage in stages:
            end = stage["end_freefall"]
            self.assertEqual(stage["solver_log_sha256"], digest(root / f"solve-{end}.log"))
            if end > 30:
                anchor = stage["pressure_anchor"]
                self.assertEqual(anchor["new_reference_Pa"], anchor["saved_cell_pressure_Pa"])
                self.assertNotEqual(anchor["new_reference_Pa"], result["job"]["initial_pressure_Pa"])
                self.assertEqual(stage["previous_checkpoint_sha256"],
                                 digest(root / f"history/checkpoint-{end - 30}.json"))

    def test_bad_transition_cannot_call_solver_or_change_parent(self):
        for source, level, end in (("angular", "radial", 60), ("angular", "angular", 90),
                                   ("radial", "radial", 180), ("angular", "angular", 540)):
            with self.subTest(source=source, level=level, end=end), tempfile.TemporaryDirectory() as folder:
                root = self.base / source
                before = digest(root / "checkpoint.json")
                with self.assertRaises((AssertionError, ValueError)):
                    self.study.advance(root, level, end, Path(folder) / "report")
                self.assertEqual(digest(root / "checkpoint.json"), before)

    def test_cold_start_bounds_and_report_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as folder:
            root, out = Path(folder) / "case", Path(folder) / "report"
            for level, end in (("angular", 60), ("radial", 31), ("coarse", 30), ("fine", 30)):
                with self.subTest(level=level, end=end), self.assertRaises(AssertionError):
                    self.study.advance(root, level, end, out)
            self.assertFalse(root.exists())
            self.assertFalse(out.exists())
            out.mkdir()
            with self.assertRaises(AssertionError):
                self.study.advance(root, "radial", 30, out)
            with self.assertRaises(AssertionError):
                self.study.advance(root, "angular", 30, root / "report")
            self.assertFalse(root.exists())

    def test_last_permitted_stage_distinguishes_convergence_and_exhaustion(self):
        self.assertEqual(self.study.MAX_END, 510)
        stage = json.loads((self.base / "angular-30/result.json").read_text())["stages"][-1]
        # Isolate the terminal status rule without manufacturing a numerical trajectory.
        for end, confirmed, state in ((480, False, "running"), (510, False, "unresolved"),
                                      (510, True, "converged")):
            stage["end_freefall"] = end
            stage["confirmation"]["confirmed"] = confirmed
            result = {"stages": [stage]}
            self.study.state(result)
            self.assertEqual(result["state"], state)
            self.assertIs(result["complete"], confirmed)

    def test_reject_relabelled_grid_or_falsified_earlier_window(self):
        root = self.base / "radial"
        path = root / "checkpoint.json"
        raw = path.read_bytes()
        self.addCleanup(path.write_bytes, raw)
        for change in ("direction", "attempt", "code", "earlier flux", "median step", "confirmation",
                       "pressure anchor", "parent"):
            with self.subTest(change=change):
                doc = json.loads(raw)
                result = doc["result"]
                if change == "direction":
                    result["level"] = "angular"
                elif change == "attempt":
                    result["source_run_attempt"] += 1
                elif change == "code":
                    result["implementation_sha256"]["openfoam_kg_directional.py"] = "0" * 64
                elif change == "earlier flux":
                    result["stages"][0]["snapshots"][0]["keq_hot"] *= 1.01
                elif change == "median step":
                    result["stages"][1]["actual_steps"]["median_dt"] *= .5
                elif change == "confirmation":
                    result["stages"][1]["confirmation"]["confirmed"] = True
                elif change == "pressure anchor":
                    result["stages"][-1]["pressure_anchor"]["new_reference_Pa"] += 1
                else:
                    result["stages"][-1]["previous_checkpoint_sha256"] = "f" * 64
                path.write_text(json.dumps(doc))
                with self.assertRaises((AssertionError, ValueError)):
                    self.study.replay(root)
                path.write_bytes(raw)

    def test_rehashing_outer_manifest_cannot_replace_history_or_gradient(self):
        import openfoam_gap_study as of
        root = self.base / "radial"
        checkpoint = root / "checkpoint.json"
        raw = checkpoint.read_bytes()
        self.addCleanup(checkpoint.write_bytes, raw)
        times = of.time_dirs(root)
        for path in (root / "solve-30.log", root / "history/checkpoint-120.json",
                     times[2][1] / "uniform/time", root / "constant/thermophysicalProperties",
                     root / "system/controlDict", times[-1][1] / "grad(T)"):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                if path.name == "grad(T)":
                    # Erase the gradients while keeping valid vector lists.
                    data = re.sub(rb"\([-+0-9.eE]+ [-+0-9.eE]+ [-+0-9.eE]+\)", b"(0 0 0)", original)
                else:
                    data = original + b"\n// changed\n"
                self.assertNotEqual(data, original)
                try:
                    path.write_bytes(data)
                    revised = json.loads(raw)
                    revised["manifest"][path.relative_to(root).as_posix()] = digest(path)
                    checkpoint.write_text(json.dumps(revised))
                    with self.assertRaises((AssertionError, ValueError)):
                        self.study.replay(root)
                finally:
                    path.write_bytes(original)
                    checkpoint.write_bytes(raw)
