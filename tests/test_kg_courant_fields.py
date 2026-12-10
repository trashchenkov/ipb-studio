"""Offline finite-volume checks on small rings and the five KG mesh dimensions."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
if importlib.util.find_spec("numpy"):
    import numpy as np
    import kg_courant_fields as fields


def ring(root, nr, nt):
    n, m = nr * nt, (2 * nr - 1) * nt
    cells = np.arange(n).reshape(nr, nt)
    adjacent = np.column_stack((cells.ravel(), np.roll(cells, -1, axis=1).ravel()))
    layers = np.column_stack((cells[:-1].ravel(), cells[1:].ravel()))
    faces = np.vstack((np.sort(adjacent, axis=1), layers))
    i, j = faces[np.lexsort((faces[:, 1], faces[:, 0]))].T
    areas = np.full(n, 4.)
    areas[0] = 2.
    centers = np.tile([0., 2., .25], (n, 1))
    np.savez(root / "mesh.npz", owners=np.r_[i, cells[0], cells[-1], cells.ravel(), cells.ravel()],
             neighbours=j, cell_area=areas, cell_centers=centers)
    job = dict(cells=n, internal_faces=m, radial_intervals=nr, angular_intervals=nt,
               gas_model="perfectGas", gas_constant_J_kgK=2., conditions=dict(gap_m=2., freefall_m_s=4.),
               area_normalized=float(areas.sum()), depth_virtual_m=.5,
               patches=dict(hot=dict(start=m, count=nt), cold=dict(start=m + nt, count=nt),
                            frontAndBack=dict(start=m + 2 * nt, count=2 * n)))
    (root / "job.json").write_text(json.dumps(job))
    return job


def save(root, time, dt):
    case = root / str(time)
    (case / "uniform").mkdir(parents=True)
    (case / "uniform/time").write_text(f"value {time};\ndeltaT {dt};\n")
    (case / "T").write_text("dimensions [0 0 0 1 0 0 0];\ninternalField uniform 5;")
    (case / "p").write_text("dimensions [1 -1 -2 0 0 0 0];\ninternalField uniform 20;")
    (case / "phi").write_text("""dimensions [1 0 -1 0 0 0 0];
internalField nonuniform List<scalar> 12 (-2 1 -3 0 0 0 0 0 0 0 0 0);
boundaryField {
    hot { type calculated; value nonuniform List<scalar> 4 (-2 0 0 0); }
    cold { type calculated; value uniform 0; }
    frontAndBack { type empty; }
}""")
    return case


@unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy required for mesh data")
class CourantFieldsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = ring(self.root, 2, 4)
        self.first = save(self.root, .2, .2)
        self.last = save(self.root, .3, .1)
        for t, dt, peak in ((.2, .2, 0), (.3, .1, .41)):
            (self.root / f"solve-{t}.log").write_text(
                "Courant Number mean: 0 max: 0.7\nStarting time loop\n"
                f"Courant Number mean: 0 max: {peak}\ndeltaT = {dt}\nTime = {t}\n")

    def test_mass_flux_seam_wall_and_volume_weighting(self):
        first, last = fields.summarize(self.root)["snapshots"]
        # Cell 0 has volume 1, density 2, incident |phi| = 2+1+3+2.
        # The shared fluxes count twice in the domain sum, the hot wall once.
        self.assertAlmostEqual(first["max_Courant"], .4)
        self.assertAlmostEqual(first["mean_Courant"], .2 * (2 * 6 + 2) / (4 * 15))
        self.assertEqual(first["cells_above_reference"], 1)
        self.assertEqual(first["peak_cell"], 0)
        self.assertEqual(first["angle_deg"], 90)
        self.assertEqual(first["radius_m"], 2)
        self.assertAlmostEqual(first["angular_fraction"], 3 / 8)
        self.assertAlmostEqual(last["max_Courant"], .2)
        self.assertEqual(last["cells_above_reference"], 0)

    def test_next_step_after_restart_is_not_the_saved_step_or_the_startup_duplicate(self):
        first, last = fields.summarize(self.root)["snapshots"]
        self.assertEqual(first["next_logged_max_Courant"], .41)
        self.assertAlmostEqual(first["relative_difference"], abs(.4 / .41 - 1))
        self.assertEqual(first["time_freefall"], .4)
        self.assertEqual(first["dt_freefall"], .4)
        self.assertIsNone(last["next_logged_max_Courant"])
        self.assertIsNone(last["relative_difference"])

    def test_retained_fields_without_matching_logs_and_cli(self):
        (self.root / "solve-0.3.log").unlink()
        result = json.loads(subprocess.check_output(
            [sys.executable, str(ROOT / "femm/kg_courant_fields.py"), "--root", str(self.root)]))
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["gas_constant_J_kgK"], 2)
        self.assertEqual([row["next_logged_max_Courant"] for row in result["snapshots"]], [None, None])

    def test_invalid_units_incomplete_fields_and_wrong_saved_step(self):
        for name, old, new in (("phi", "[1 0", "[0 3"), ("phi", "12 (", "11 ("),
                               ("phi", "hot {", "other {"), ("phi", "-3", "NaN"),
                               ("p", "uniform 20", "uniform -20"), ("T", "uniform 5", "uniform 0"),
                               ("uniform/time", "deltaT 0.1", "deltaT 0.2"),
                               ("uniform/time", "value 0.3", "value 0.2")):
            with self.subTest(name=name, change=new):
                path = self.last / name
                saved = path.read_text()
                path.write_text(saved.replace(old, new))
                with self.assertRaises(ValueError):
                    fields.summarize(self.root)
                path.write_text(saved)

    def test_all_resolutions_and_invalid_connectivity(self):
        for nr, nt in ((12, 144), (24, 288), (48, 288), (24, 576), (48, 576)):
            job = ring(self.root, nr, nt)
            mesh = fields.geometry(self.root, job)
            self.assertEqual(mesh[-1].sum(), nr * nt)
            self.assertEqual(len(mesh[0]), nr * nt)
        path = self.root / "mesh.npz"
        with np.load(path, allow_pickle=False) as saved:
            data = dict(saved)
        data["neighbours"][0] = 2
        np.savez(path, **data)
        with self.assertRaises(ValueError):
            fields.geometry(self.root, job)


if __name__ == "__main__":
    unittest.main()
