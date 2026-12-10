"""Geometry-only rehearsal of the two missing directions in the KG 2 × 2 comparison."""
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
BASELINE = ROOT / "docs/experiments/kg-stationary-time-48159205174/result.json"


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),
                     "KG mesh generation uses NumPy and SciPy")
class DirectionalMeshTests(unittest.TestCase):
    def test_independent_refinements_keep_geometry_and_initial_mass(self):
        import numpy as np
        import openfoam_kg_dimensional_grid as study

        raw = BASELINE.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), study.BASELINE_SHA256)
        job = json.loads(raw)["branches"]["normal"]["job"]
        ri, ro = job["conditions"]["radii_m"]
        self.assertEqual((ri, ro, job["radial_grading_beta"]), (study.prop.RI, study.prop.RO, 1.5))
        rho = job["initial_pressure_Pa"] / (study.prop.R * job["conditions"]["Tmean_K"])
        chords = 144
        alpha = math.pi / chords
        polygon_area = chords * math.sin(2 * alpha) * (ro**2 - ri**2) / 2
        medium, radial, angular, fine = (24, 288), (48, 288), (24, 576), (48, 576)
        grids = {}
        with tempfile.TemporaryDirectory() as tmp:
            for nr, nt in (medium, radial, angular, fine):
                # Exercise the real writer without extending the accepted study levels.
                root = Path(tmp) / f"{nr}x{nt}"
                xy, cells, walls = study.prop.annulus(ri, ro, nr, nt // chords, 1.5)
                mesh = study.of.mesh(root, xy, cells, walls)
                self.assertEqual(mesh["cells"], nr * nt)
                self.assertEqual(mesh["internal_faces"], (2 * nr - 1) * nt)
                self.assertEqual(mesh["depth_virtual_m"], job["depth_virtual_m"])
                with np.load(root / "mesh.npz", allow_pickle=False) as data:
                    nodes = data["xy"].reshape(nr + 1, nt, 2)
                    area = data["cell_area"].reshape(nr, nt)
                    centers = data["cell_centers"][:, :2].reshape(nr, nt, 2)
                    face_areas, owners = data["face_areas"], data["owners"]
                    distances = data["face_owner_normal_distance"]
                self.assertTrue(np.all(area > 0))
                self.assertTrue(np.all(distances > 0))
                self.assertAlmostEqual(area.sum() / polygon_area, 1, delta=1e-12)
                self.assertAlmostEqual((area * rho).sum() / job["initial_mass_kg_per_m"], 1, delta=1e-12)
                for name, radius, row in (("hot", ri, 0), ("cold", ro, nr - 1)):
                    patch = mesh["patches"][name]
                    self.assertEqual(patch["count"], nt)
                    faces = slice(patch["start"], patch["start"] + nt)
                    np.testing.assert_array_equal(owners[faces], row * nt + np.arange(nt))
                    wall_area = 2 * chords * math.sin(alpha) * radius * job["depth_virtual_m"]
                    np.testing.assert_allclose(face_areas[faces], wall_area / nt, rtol=1e-12, atol=0)
                grids[nr, nt] = nodes, area, centers

        # Every parent has the same vertices, area and first moments on either refinement path.
        for parent, child in ((medium, radial), (medium, angular), (radial, fine), (angular, fine)):
            with self.subTest(parent=parent, child=child):
                nr, nt = parent
                dr, dt = child[0] // nr, child[1] // nt
                nodes, area, centers = grids[parent]
                vertices, weights, points = grids[child]
                np.testing.assert_allclose(vertices[::dr, ::dt], nodes, rtol=0, atol=1e-15)
                blocks = (nr, dr, nt, dt)
                total = weights.reshape(blocks).sum(axis=(1, 3))
                moments = (weights[..., None] * points).reshape(*blocks, 2).sum(axis=(1, 3))
                np.testing.assert_allclose(total, area, rtol=0, atol=2e-18)
                np.testing.assert_allclose(moments / total[..., None], centers, rtol=0, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
