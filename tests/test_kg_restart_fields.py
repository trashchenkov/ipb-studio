"""Small ASCII restart fixtures with two solver logs and a continuous time index."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import kg_restart_fields as restart


def header(name, kind, location):
    return f'FoamFile {{ format ascii; object {name}; class {kind}; location "{location}"; }}\n'


def write_snapshot(folder, index, dt):
    (folder / "uniform").mkdir(parents=True)
    t = folder.name
    (folder / "uniform/time").write_text(
        header("time", "dictionary", t + "/uniform")
        + f'value {t}; name "{t}"; index {index}; deltaT {dt}; deltaT0 0.25;\n')
    values = {
        "U": "nonuniform List<vector> 2 ((1 2 3) (4 5 -6e-8))",
        "T": "uniform 328.28",
        "p": "nonuniform List<scalar> 2 (101000 101001)",
        "p_rgh": "nonuniform List<scalar> 2 (100999.7 101000.9)",
        "phi": "nonuniform List<scalar> 3 (1e-5 -2e-6 0)",
    }
    for name, field in values.items():
        kind, dims, patch = restart.FIELDS[name]
        gradient = "gradient uniform 2;" if name == "p_rgh" else ""
        wall = "uniform (0 0 0)" if name == "U" else "nonuniform List<scalar> 1 (1)"
        body = f"type {patch}; {gradient} value {wall};"
        (folder / name).write_text(
            header(name, kind, t) + f"dimensions {dims};\ninternalField {field};\n"
            + f"boundaryField {{ hot {{ {body} }} cold {{ {body} }} frontAndBack {{ type empty; }} }}\n")


def step(dt, t):
    return f"Courant Number mean: 0.01 max: 0.2\ndeltaT = {dt}\nTime = {t}\n"


class RestartFieldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "case"
        (self.root / "system").mkdir(parents=True)
        (self.root / "0").mkdir()
        (self.root / "system/controlDict").write_text("writeInterval 1;\nendTime 2;\n")
        (self.root / "job.json").write_text(json.dumps(dict(
            cells=2, internal_faces=3, patches=dict(hot={"count": 1}, cold={"count": 1}),
            conditions=dict(gap_m=.1, freefall_m_s=1))))
        (self.root / "solve-10.log").write_text(step(.25, .25) + step(.75, 1))
        (self.root / "solve-20.log").write_text(step(.5, 1.5) + step(.5, 2))
        write_snapshot(self.root / "1", 2, .75)
        write_snapshot(self.root / "2", 4, .5)

    def reject(self, path, old, new):
        file = self.root / path
        original = file.read_text()
        self.assertIn(old, original)
        try:
            file.write_text(original.replace(old, new, 1))
            with self.assertRaises(ValueError):
                restart.verify(self.root)
        finally:
            file.write_text(original)

    def test_complete_history_and_cli(self):
        data = restart.verify(self.root)
        self.assertEqual((data["saved_times"], data["steps"], data["end_freefall"]), (2, 4, 20))
        self.assertEqual([row["index"] for row in data["snapshots"]], [2, 4])
        self.assertEqual(data["snapshots"][-1]["deltaT0"], .25)
        command = [sys.executable, "-SB", str(ROOT / "femm/kg_restart_fields.py"), "--root", str(self.root)]
        self.assertEqual(json.loads(subprocess.check_output(command)), data)
        out = self.root.parent / "report.json"
        subprocess.run(command + ["--out", str(out)], check=True)
        self.assertEqual(json.loads(out.read_text()), data)

    def test_missing_fields_before_manifest_creation(self):
        for path in ("1/phi", "2/phi", "2/p_rgh", "2/uniform/time", "2/U", "2/p", "2/T"):
            with self.subTest(path=path):
                original = self.root / path
                backup = original.rename(self.root.parent / "tmp")
                try:
                    with self.assertRaisesRegex(ValueError, path):
                        restart.verify(self.root)
                finally:
                    backup.rename(original)

    def test_time_and_index_must_match_continuous_solver_history(self):
        for old, new in (("index 4", "index 2"), ("index 4", "index 0"), ("deltaT 0.5", "deltaT 0.4"),
                         ("value 2", "value 1"), ('name "2"', 'name "1"'), ("deltaT0 0.25", "deltaT0 inf"),
                         ("index 4;", "index 4; index 4;")):
            with self.subTest(new=new):
                self.reject("2/uniform/time", old, new)

    def test_only_full_trajectory_and_all_write_times_are_accepted(self):
        self.reject("solve-20.log", "Time = 1.5", "Time = 1.6")
        self.reject("solve-10.log", step(.25, .25), "")
        self.reject("system/controlDict", "endTime 2", "endTime 2.5")
        self.reject("system/controlDict", "writeInterval 1", "writeInterval 0.5")
        (self.root / "1").rename(self.root.parent / "earlier")
        with self.assertRaisesRegex(ValueError, "saved time"):
            restart.verify(self.root)

    def test_wrong_count_class_or_units(self):
        for field, old, new in (("phi", "3 (1e-5 -2e-6 0)", "2 (1e-5 -2e-6)"),
                                ("phi", "3 (1e-5 -2e-6 0)", "3 (1e-5 -2e-6)"),
                                ("p_rgh", "2 (100999.7", "3 (100999.7"),
                                ("U", "(1 2 3) (4 5 -6e-8)", "(1 2) (3 4 5 -6e-8)"),
                                ("p", "object p;", "object p_rgh;"),
                                ("phi", "surfaceScalarField", "volScalarField"),
                                ("T", "[0 0 0 1 0 0 0]", "[0 0 0 0 0 0 0]")):
            with self.subTest(field=field, new=new):
                self.reject("2/" + field, old, new)

    def test_nonfinite_values_and_missing_boundaries(self):
        for field, old, new in (("U", "-6e-8", "nan"), ("T", "328.28", "1e999"),
                                ("p", "101000", "inf"), ("p_rgh", "100999.7", "NaN"),
                                ("p_rgh", "gradient uniform 2", "gradient uniform 1e999"),
                                ("phi", "1e-5", "-inf"), ("phi", "1 (1)", "1 (nan)"),
                                ("phi", "cold {", "other {"), ("T", "type empty;", "")):
            with self.subTest(field=field, new=new):
                self.reject("1/" + field, old, new)

    def test_wrong_stage_log_name(self):
        (self.root / "solve-20.log").rename(self.root / "solve-30.log")
        with self.assertRaisesRegex(ValueError, "endpoint"):
            restart.verify(self.root)


if __name__ == "__main__":
    unittest.main()
