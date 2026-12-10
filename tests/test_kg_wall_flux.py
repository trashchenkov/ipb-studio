"""Offline spatial diagnostics on retained KG temperature rows. No solver or NumPy required."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


EXPERIMENTS = Path(__file__).resolve().parents[1] / 'docs' / 'experiments'
DIRECTORY = EXPERIMENTS / 'kg-wall-flux-2026-12-10'
spec = importlib.util.spec_from_file_location('kg_wall_replay', DIRECTORY / 'replay.py')
wall = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wall)


class WallFluxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = wall.replay()

    def test_original_budgets_match_independent_spatial_summary(self):
        self.assertFalse(self.result['archives_verified'])
        self.assertEqual(set(self.result['sources']),
                         {'coarse', 'medium', 'fine', 'normal', 'refined', 'medium_refined'})
        grid = EXPERIMENTS / 'kg-dimensional-grid-48167647936' / 'summary' / 'result.json'
        rows = json.loads(grid.read_bytes())['rows']
        for mesh in ('coarse', 'medium', 'fine'):
            current = self.result['sources'][mesh]
            for key in ('keq_hot', 'keq_cold', 'keq_mean', 'hot_W_per_m', 'cold_W_per_m',
                        'wall_balance_relative'):
                self.assertAlmostEqual(current[key], rows[mesh]['snapshot'][key], delta=1e-9)

    def test_folding_counts_each_side_once(self):
        base = [0.0] * 144
        values = base.copy()
        for index, weight in [(35, 2), (36, -1), (23, -4), (48, 1), (107, 1), (108, 1)]:
            values[index] = weight
        result = wall.sectors(base, values)
        self.assertEqual(result['signed_30deg_from_top'], [1, -3, 0, 0, 0, 2])
        self.assertEqual(result['upper_cap_by_half_angle']['30'], 1)
        self.assertEqual(result['rest_outside_30deg'], -1)
        self.assertEqual(result['net'], 0)
        self.assertEqual(result['l1'], 10)

    def test_partition_and_cancellation(self):
        pairs = self.result['pairs']
        self.assertEqual(len(pairs), 11)
        for pair, data in pairs.items():
            start, end = pair.split('_to_')
            for side, row in data['walls'].items():
                quantity = 'keq_' + side
                difference = self.result['sources'][end][quantity] - self.result['sources'][start][quantity]
                self.assertAlmostEqual(row['net'], difference, places=12)
                self.assertAlmostEqual(sum(row['signed_30deg_from_top']), difference, places=12)
                self.assertAlmostEqual(row['upper_cap_by_half_angle']['30'] + row['rest_outside_30deg'],
                                       difference, places=12)
                self.assertGreaterEqual(row['l1'] + 1e-14, abs(difference))
        for name, sign in [('coarse_to_medium', -1), ('medium_to_fine', 1)]:
            cold = pairs[name]['walls']['cold']
            self.assertGreater(cold['upper_cap_by_half_angle']['30'], 0)
            self.assertLess(cold['rest_outside_30deg'], 0)
            self.assertGreater(sign * cold['net'], 0)
        for name in ('medium_to_fine', 'medium_to_normal', 'medium_to_refined',
                     'medium_refined_to_refined'):
            mean = pairs[name]['walls']['mean']
            self.assertAlmostEqual(mean['upper_cap_by_half_angle']['30'], 0.002895, delta=0.00006)
            self.assertGreater(mean['net'], 0.0031)

    def test_probe_on_nonuniform_samples(self):
        def t(x):
            return 315 + 3*x - 11*x*x
        self.assertAlmostEqual(wall.quadratic_slope(t(0), t(.2), t(.9), .2, .9), -3)
        with self.assertRaises(ValueError):
            wall.quadratic_slope(1, 2, 3, 1, 1)

    def test_monotone_probe_fails_balance_on_these_fields(self):
        probe = self.result['quadratic_diagnostic_only']
        for name, value in [('coarse', 3.4945320761), ('medium', 3.4528775347), ('fine', 3.4505411962)]:
            self.assertAlmostEqual(probe[name]['keq_mean'], value, delta=1e-9)
        for name in self.result['sources']:
            self.assertLess(self.result['sources'][name]['wall_balance_relative'], .001)
            self.assertGreater(probe[name]['wall_balance_relative'], .001)

    def test_reject_changed_temperatures_and_wrong_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / 'temperatures.json'
            source = json.loads(wall.FIXTURE.read_bytes())
            first = source['sources']['coarse']
            first['cold_second_row_K'][0] += .1
            fixture.write_text(json.dumps(source))
            with self.assertRaisesRegex(ValueError, 'wall rows SHA-256'):
                wall.replay(fixture)
            (Path(directory) / (str(first['artifact_id']) + '.zip')).write_bytes(b'wrong ZIP')
            with self.assertRaisesRegex(ValueError, 'zip SHA-256'):
                wall.replay(archives=directory)
