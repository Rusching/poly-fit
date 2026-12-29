"""Comparison invariants independent of the T1 optimizer's implementation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from energy import Energy
from mesh import Simulation
from topology_trials import candidates, make_case, run_case, search, time_budget


class TopologyTrialTests(unittest.TestCase):
    """Verify fairness, policy constraints, timing and replay."""

    def test_start_and_baseline(self):
        case = make_case('line', 10, 42, 30)
        original = case.states
        baseline = Simulation(case.image/255., 10, 42, 'adam', .65, strategy='local')
        self.assertEqual(case.initial_faces, baseline.faces)
        for state in original:
            self.assertEqual(state['loss'], baseline.loss)
            np.testing.assert_array_equal(state['points'], baseline.points)
            np.testing.assert_array_equal(state['colors'], baseline.colors)
        for k in range(1, 31):
            baseline.step()
            states = case.advance()
            np.testing.assert_array_equal(states[0]['points'], baseline.points)
            self.assertEqual(states[0]['loss'], baseline.loss)
            if k < 10:
                self.assertTrue(all(s['loss'] == baseline.loss for s in states))
            self.assertTrue(all(not s['events'] for s in original))
        self.assertEqual(case.initial_faces, baseline.faces)
        self.assertEqual(states[0]['attempts'], 0)
        self.assertEqual([s['scans'] for s in states], [0, 3, 3, 3])
        with self.assertRaises(ValueError):
            case.advance()

    def test_short_priority_and_rejections(self):
        class Reject:
            """Only two edges are shorter than the strict one-pixel threshold."""
            iteration = 10
            points = np.column_stack(([0, .8, .3, *range(1, 21)], np.zeros(23)))

            def eligible(self):
                return [(0, i) for i in range(1, len(self.points))]

            def exchange(self, u, v, trials):
                return None

        sim = Reject()
        self.assertEqual(candidates(sim, 'B', 1), [(0, 2), (0, 1)])
        self.assertEqual(search(sim, 'B', 1), (2, []))
        exploratory = candidates(sim, 'C', 1)
        self.assertEqual(exploratory, candidates(sim, 'D', 1))
        self.assertEqual(exploratory[:2], [(0, 2), (0, 1)])
        self.assertEqual(len(exploratory), 12)
        self.assertEqual(len(set(exploratory)), 12)

    def test_four_opposite_adjacency(self):
        case = make_case('four', 4, 42, 10)
        for _ in range(10):
            a, b, c, d = case.advance()
        self.assertEqual(a['loss'], b['loss'])
        self.assertEqual((b['scans'], b['attempts']), (1, 0))
        for state in (c, d):
            self.assertLess(state['loss'], a['loss'])
            self.assertEqual(len(state['events']), 1)
            move = state['events'][0]
            self.assertEqual(set(move['ids'][:2]), {0, 1})
            self.assertEqual(set(move['ids'][2:]), {2, 3})
        self.assertEqual(len(c['events'][0]['newTrace']), 1)
        self.assertEqual(len(d['events'][0]['newTrace']), 7)

    def test_circle_archive_replays_in_order(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            rows = run_case((None, out, 'circle', 30, 42, 30))
            with np.load(out / 'circle_42_30.npz') as data:
                records = json.loads(data['events'].item())
                self.assertEqual(len(records), 4)
                points, colors = data['points64'], data['colors64']
                loss, times = data['loss'], data['seconds']
                image = data['image']/255.
                multiple = False
                for side, row in enumerate(rows):
                    self.assertEqual(row['accepted'], len(records[side]))
                    self.assertLessEqual(row['accepted'], row['attempts'])
                    t = row['budget_step']
                    self.assertLessEqual(times[side, t], row['budget'])
                    if t < 30:
                        self.assertGreater(times[side, t+1], row['budget'])
                    self.assertEqual(loss[side, t], row['budget_loss'])
                    faces = json.loads(data['faces'].item())
                    for k in (10, 20, 30):
                        changes = [e for e in records[side] if e['step'] == k]
                        multiple |= len(changes) > 1
                        last = None
                        for e in changes:
                            if last is not None:
                                self.assertEqual(e['before']['loss'], last)
                            old = min(t['loss'] for t in e['oldTrace'])
                            last = e['newTrace'][e['best']]['loss']
                            self.assertLess(last, old-1e-12)
                            for i, ring, new in zip(e['ids'], e['oldFaces'], e['newFaces']):
                                self.assertEqual(faces[i], ring)
                                faces[i] = new
                        if changes:
                            self.assertEqual(loss[side, k], last)
                        mse, means, _ = Energy(image, faces).evaluate(points[side, k])
                        self.assertAlmostEqual(loss[side, k], mse, places=13)
                        np.testing.assert_allclose(means, colors[side, k], atol=1e-12)
                self.assertTrue(multiple)

    def test_time_budget_includes_exact_tie(self):
        times = np.array([[0, .3, .5], [0, .5, .6], [0, .6, .9], [0, .1, .5]])
        self.assertEqual(time_budget(times), (.5, [2, 1, 0, 2]))

    def test_custom_and_invalid_inputs(self):
        image = np.zeros((20, 36, 3), np.uint8)
        case = make_case('custom', 20, 42, 10, image=image)
        for _ in range(10):
            states = case.advance()
        self.assertGreater(states[-1]['attempts'], 0)
        self.assertTrue(all(s['loss'] == 0 and s['events'] == [] for s in states))
        for kind, count, steps in [('four', 5, 2), ('line', 5, 0), ('custom', 2, 1),
                                   ('portrait', 10, 1), ('missing', 2, 1)]:
            with self.assertRaises(ValueError):
                make_case(kind, count, 42, steps)
