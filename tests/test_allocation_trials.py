"""Cross-check allocation policies, fractional areas, and exact archived states."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from allocation_trials import METHODS, bands, make_case, right_count, run_case
from energy import Energy, _edges
from topology_trials import make_case as topology_case


class AllocationTrialTests(unittest.TestCase):
    """Use explicit geometric expectations and the original T1 baseline."""

    def test_fractional_right_area(self):
        triangle = np.array([[0., 0.], [6., 0.], [0., 4.]])
        self.assertAlmostEqual(right_count(triangle, _edges([[0, 1, 2]]), 6), .25)
        # A C-shaped region intersects the right half in two disconnected rectangles.
        points = np.array([[0, 0], [8, 0], [8, 2], [2, 2], [2, 6], [8, 6], [8, 8], [0, 8]], float)
        edges = _edges([list(range(8)), [3, 2, 5, 4]])
        self.assertAlmostEqual(right_count(points, edges, 8), 16/40 + 16/24)
        opposite = points.copy()
        opposite[:, 0] = 8 - points[:, 0]
        self.assertAlmostEqual(right_count(opposite, edges, 8), 24/40 + 8/24)

    def test_band_construction_and_common_start(self):
        image = bands()
        self.assertEqual(image.shape, (256, 256, 3))
        self.assertTrue(np.all(image[:, :128] == image[0, 0]))
        self.assertEqual(np.unique(image[0, 128:], axis=0).shape, (2, 3))
        self.assertTrue(np.all(image == image[0]))
        case = make_case('bands', 30, 42, 10)
        for _ in range(9):
            states = case.advance()
            for state in states[1:]:
                np.testing.assert_array_equal(states[0]['points'], state['points'])
                np.testing.assert_array_equal(states[0]['colors'], state['colors'])
                self.assertEqual(states[0]['loss'], state['loss'])
                self.assertEqual(states[0]['right_count'], state['right_count'])
        case.advance()
        with self.assertRaises(ValueError):
            case.advance()

    def test_controls_reproduce_previous_paths(self):
        case = make_case('bands', 30, 42, 20)
        previous = topology_case('custom', 30, 42, 20, image=bands())
        self.assertEqual(case.initial_faces, previous.initial_faces)
        for _ in range(20):
            a, d, e, f = case.advance()
            old = previous.advance()
            for current, baseline in [(a, old[0]), (d, old[3])]:
                np.testing.assert_array_equal(current['points'], baseline['points'])
                np.testing.assert_array_equal(current['colors'], baseline['colors'])
                self.assertEqual(current['events'], baseline['events'])
                self.assertEqual(current['loss'], baseline['loss'])
            self.assertEqual(a['attempts'], 0)
            self.assertEqual(d['move_attempts'], 0)
            self.assertEqual(e['t1_count'], 0)
            self.assertEqual(e['attempts'], e['move_attempts'])
            self.assertEqual(f['accepted'], f['t1_count'] + f['move_count'])

    def test_seeded_reallocation_is_reproducible(self):
        left, right = [make_case('bands', 30, 42, 20) for _ in range(2)]
        for _ in range(20):
            for a, b in zip(left.advance()[2:], right.advance()[2:]):
                for key in ('points', 'colors', 'loss', 'right_count', 'events', 'attempts'):
                    np.testing.assert_equal(a[key], b[key])
        for state in left.states[2:]:
            self.assertGreater(state['move_count'], 0)
            self.assertLessEqual(state['move_attempts'], 3 * state['scans'])

    def test_archive_mixed_order_and_endpoint(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            rows = run_case((None, out, 'bands', 30, 42, 30))
            self.assertEqual(''.join(row['method'] for row in rows), METHODS)
            with np.load(out / 'bands_42_30.npz') as data:
                points, colors = data['points64'], data['colors64']
                losses, events = data['loss'], json.loads(data['events'].item())
                seconds = data['seconds']
                both = False
                for i, row in enumerate(rows):
                    self.assertEqual(row['faces0'], row['faces'])
                    self.assertEqual(row['vertices0'], row['vertices'])
                    self.assertEqual(row['accepted'], len(events[i]))
                    t = row['budget_step']
                    self.assertLessEqual(seconds[i, t], row['budget'])
                    if t < 30:
                        self.assertGreater(seconds[i, t+1], row['budget'])
                    self.assertEqual(row['budget_loss'], losses[i, t])
                    rings = json.loads(data['faces'].item())
                    for k in (10, 20, 30):
                        changes = [event for event in events[i] if event['step'] == k]
                        moves = [event for event in changes if event.get('kind') == 'move']
                        if moves:
                            self.assertEqual(len(moves), 1)
                            self.assertIs(moves[0], changes[-1])
                            both |= len(changes) > 1
                        for event in changes:
                            for j, old, new in zip(event['ids'], event['oldFaces'], event['newFaces']):
                                self.assertEqual(rings[j], old)
                                rings[j] = new
                        mse, means, _ = Energy(data['image']/255., rings).evaluate(points[i, k])
                        self.assertAlmostEqual(mse, losses[i, k], places=13)
                        np.testing.assert_allclose(means, colors[i, k], atol=1e-12)
                self.assertTrue(both)

    def test_invalid_and_no_exchanges(self):
        for kind, image in [('none', None), ('portrait', None), ('custom', np.zeros((2, 2, 3)))]:
            with self.assertRaises(ValueError):
                make_case(kind, 4, 42, 10, image)
        case = make_case('custom', 2, 42, 10, np.zeros((32, 32, 3), np.uint8))
        for _ in range(10):
            states = case.advance()
        for state in states:
            self.assertEqual(state['events'], [])
            self.assertEqual(state['loss'], 0)
            self.assertEqual(state['accepted'], 0)
