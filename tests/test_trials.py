"""Checks for reference geometry and paired trial output."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from mesh import Simulation
from trials import (check_start, coverage, diagonal, line_reference, run_pair,
                    spans_height)


class TrialTests(unittest.TestCase):
    """Use explicit targets whose admissible coverage is known."""

    def test_ideal_line(self):
        reference = line_reference()
        points = np.array([[.85*256, 0.], [.22*256, 256.]])
        edges = np.array([[0, 1, 0, 1]])
        colors = np.array([[0., 0., 0.], [1., 1., 1.]])
        self.assertEqual(coverage(reference, points, colors, edges), 1.)
        self.assertEqual(coverage(reference, points[::-1], colors, edges), 1.)
        self.assertEqual(coverage(reference, points + [3., 0.], colors, edges), 0.)
        self.assertEqual(coverage(reference, points, colors*.07, edges), 0.)
        self.assertEqual(coverage(reference, points, colors, np.array([[0, 1, 0, -1]])), 0.)
        rows = diagonal()[:, :, 0]
        self.assertTrue(np.array_equal(rows.argmax(axis=1), np.ceil(reference[0][:, 0]-.5)))

    def test_wrong_angle(self):
        """Even a crossing through the middle is not a tangent match."""
        horizontal = np.array([[0., 128.], [256., 128.]])
        colors = np.array([[1., 1., 1.], [0., 0., 0.]])
        self.assertEqual(coverage(line_reference(), horizontal, colors,
                                  np.array([[0, 1, 0, 1]])), 0.)

    def test_same_start(self):
        rgb = diagonal()/255.
        group = Simulation(rgb, 2, 42, 'adam', .65)
        local = Simulation(rgb, 2, 42, 'adam', .65, strategy='local')
        check_start(group, local)
        self.assertEqual(spans_height(local), 0)
        self.assertEqual(spans_height(Simulation(rgb, 2, 1, 'adam', .65)), 1)
        local.gradient[0, 0] += 1e-15
        with self.assertRaises(ValueError):
            check_start(group, local)

    def test_recorded_pair(self):
        """Read back both traces after 500 real steps and check their summaries."""
        with TemporaryDirectory() as folder:
            out = Path(folder)
            diagonal().tofile(out / 'B.rgb')
            rows = run_pair((out, 'B', 1, 2))
            self.assertEqual([r['strategy'] for r in rows], ['group', 'local'])
            with np.load(out / 'B_1_2.npz') as trial:
                self.assertEqual(len(json.loads(trial['faces'].item())), 2)
                for key in ('points', 'colors', 'loss'):
                    data = trial[key]
                    self.assertEqual(data.shape[:2], (2, 501))
                    np.testing.assert_array_equal(data[0, 0], data[1, 0])
                for side, row in enumerate(rows):
                    self.assertEqual(row['top_bottom'], 1)
                    self.assertEqual(row['fraction'], row['frozen']/2.)
                    for k in (0, 200, 500):
                        self.assertEqual(row[f'loss{k}'], trial['loss'][side, k])
                        self.assertTrue(0 <= row[f'cover{k}'] <= 1)
