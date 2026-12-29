"""Reconstruct growth proposals from the recorded chords and mesh snapshots."""
import json
import unittest
from unittest.mock import patch

import numpy as np

from energy import Energy
from growth import GrowthSimulation
from mesh import Simulation
from tests.test_mesh import diagonal
from topology_trials import search


def first_cut(image, corners, xy):
    """Find the host sides geometrically, independently of the candidate sampler."""
    points = np.vstack((corners, np.reshape(xy, (2, 2))))
    boundary = []
    for i, a in enumerate(corners):
        boundary.append(i)
        segment = corners[(i+1) % 4] - a
        for j in (4, 5):
            x, y = points[j] - a
            if x*segment[1] == y*segment[0]:
                boundary.append(j)
    u, v = sorted([boundary.index(4), boundary.index(5)])
    rings = [boundary[u:v+1], boundary[v:] + boundary[:u+1]]
    return Energy(image, rings).evaluate(points)[0]


class GrowthTests(unittest.TestCase):
    """Exercise boundary changes, trial accuracy and continuity of the optimizer."""

    def test_first_cut_candidates_and_finalists(self):
        image = diagonal()
        with self.assertRaises(ValueError):
            Simulation(image, 1, 0, 'adam', .65)
        sim = GrowthSimulation(image, 1, 0, 'adam', .65)
        self.assertEqual(sim.faces, [[0, 1, 2, 3]])
        corners = sim.points.copy()
        np.testing.assert_array_equal(corners, [[0, 0], [64, 0], [64, 64], [0, 64]])
        sim.step()
        np.testing.assert_array_equal(sim.points, corners)
        initial = sim.loss
        event = sim.grow(0)
        self.assertEqual(json.loads(json.dumps(event, allow_nan=False)), event)
        self.assertFalse(event['neutral'])
        self.assertEqual(event['kind'], 'split')
        self.assertEqual(event['ids'], [0, 1])
        self.assertEqual(event['uv'], [4, 5])
        candidates = event['candidates']
        self.assertEqual(len(candidates), 16)
        for parent, *xy, gain in candidates:
            self.assertEqual(parent, 0)
            self.assertAlmostEqual(first_cut(image, corners, xy), initial-gain, places=13)
        top = sorted(range(16), key=lambda k: -candidates[k][-1])[:3]
        self.assertEqual([f['index'] for f in event['finalists']], top)
        self.assertIn(event['chosen'], top)
        for trial in event['finalists']:
            index, trace = trial['index'], trial['trace']
            self.assertEqual(len(trace), 7)
            self.assertEqual(trace[0][:4], candidates[index][1:5])
            for *xy, loss in trace:
                self.assertAlmostEqual(first_cut(image, corners, xy), loss, places=13)
                self.assertLessEqual(sim.loss, loss + 1e-12)
            if index == event['chosen']:
                for row, state in zip(trace, event['newTrace']):
                    self.assertEqual(row, [*state['xy'][0], *state['xy'][1], state['loss']])

    def test_replay_multiple_cuts_in_one_step(self):
        """Reintegrate each trial, including the neighbors on internal hosts."""
        image = diagonal()
        sim = GrowthSimulation(image, 1, 0, 'adam', .65)
        for _ in range(20):
            sim.step()
        observed = set()
        for n in range(1, 7):
            old = sim.frame()
            faces = [ring.copy() for ring in sim.faces] + [[]]
            event = sim.grow(0)
            self.assertEqual(event['step'], 20)
            ids = event['ids']
            observed.add(len(ids)-2)
            self.assertEqual(ids[1], n)
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(event['oldFaces'], [faces[i] for i in ids])
            colors = old['colors'].tolist() + [[]]
            self.assertEqual(event['before'], dict(xy=[], loss=old['loss'], colors=[colors[i] for i in ids]))
            for i, ring in zip(ids, event['newFaces']):
                faces[i] = ring
            self.assertEqual(faces, sim.faces)
            self.assertEqual((len(faces), len(sim.points), len(sim._edges)), (n+1, 2*n+4, 3*n+4))
            self.assertFalse(sim._violations(sim.points).any())
            self.assertEqual(sim.fixed.all(axis=1).sum(), 4)
            self.assertEqual(sim.fixed[-2:].sum(), 4-len(ids))
            self.assertLessEqual(sim.loss, old['loss'] + 1e-12)
            first, second = event['newFaces'][:2]
            hosts = [(second[-2], first[1]), (first[-2], second[1])]
            model = Energy(image, faces)
            self.assertEqual(len(event['newTrace']), 7)
            for state in event['newTrace']:
                points = np.vstack((old['points'], state['xy']))
                loss, means, _ = model.evaluate(points)
                self.assertAlmostEqual(state['loss'], loss, places=12)
                np.testing.assert_allclose(state['colors'], means[ids], atol=1e-11)
                for p, (a, b) in zip(points[-2:], hosts):
                    d, x = points[b] - points[a], p - points[a]
                    self.assertTrue(0 < x @ d < d @ d)
                    self.assertAlmostEqual(x[0]*d[1], x[1]*d[0], places=10)
            self.assertEqual(event['newTrace'][event['best']]['loss'], sim.loss)
        self.assertEqual(observed, {0, 1, 2})

    def test_concave_parent_rejects_exterior_chords(self):
        """At the indentation's height, the right face occupies only x >= 50."""
        sim = GrowthSimulation(diagonal(), 1, 0, 'adam', .65)
        for _ in range(20):
            sim.step()
        sim.grow(0)
        sim.grow(0)
        sim.move(7, 50, 30)
        self.assertEqual(sim.faces[0], [7, 4, 1, 2, 5])
        event = sim.grow(0)
        crossings = []
        for parent, x, y, u, v, _ in event['candidates']:
            if parent == 0 and min(y, v) < 30 < max(y, v):
                crossings.append(x + (30-y)*(u-x)/(v-y))
        self.assertTrue(crossings)
        self.assertGreater(min(crossings), 50)
        self.assertLess(len(event['candidates']), 3*16)

    def test_ages_pins_and_independent_stream(self):
        sims = [GrowthSimulation(diagonal(), 8, 42, 'adam', .65) for _ in range(2)]
        for sim in sims:
            sim.pin(int(np.flatnonzero(~sim.fixed.any(axis=1))[0]))
            for _ in range(5):
                sim.step()
        left, right = sims
        for _ in range(2):
            stream = left._order_rng.bit_generator.state
            history = (left.points, left.fixed, left.pinned, left._m, left._v)
            ages = np.broadcast_to(left._t, (len(left.points), 1)).copy()
            self.assertTrue(np.any(left._m))
            self.assertEqual(left.grow(42), right.grow(42))
            self.assertEqual(left._order_rng.bit_generator.state, stream)
            for old, new in zip(history, (left.points, left.fixed, left.pinned, left._m, left._v)):
                np.testing.assert_array_equal(new[:-2], old)
            np.testing.assert_array_equal(left._t[:-2], ages)
            for field in (left._m, left._v, left._t, left.pinned):
                np.testing.assert_array_equal(field[-2:], 0)
            np.testing.assert_equal(left.step(), right.step())
            np.testing.assert_array_equal(left._t[-2:], 1)

    def test_neutral_budget_and_failed_search(self):
        sim = GrowthSimulation(np.full((24, 32, 3), .5), 1, 1, 'adam', .65)
        for _ in range(4):
            event = sim.grow(1)
            self.assertTrue(event['neutral'])
            self.assertAlmostEqual(sim.loss, 0, places=12)
        before = sim.frame()
        geometry = [ring.copy() for ring in sim.faces]
        with patch('growth._valid', return_value=False):
            self.assertIsNone(sim.grow(1))
        np.testing.assert_equal(sim.frame(), before)
        self.assertEqual(sim.faces, geometry)

    def test_growth_then_exchange_and_relocation(self):
        sim = GrowthSimulation(diagonal(), 30, 0, 'adam', .65)
        for _ in range(10):
            sim.step()
        self.assertIsNotNone(sim.grow(0))
        self.assertTrue(search(sim, 'D', 0)[1])
        self.assertIsNotNone(sim.relocate(0))
        self.assertIsNotNone(sim.grow(0))
        sim.step()
        self.assertEqual(len(sim.faces), 32)
        self.assertFalse(sim._violations(sim.points).any())
        actual = Energy(diagonal(), sim.faces).evaluate(sim.points)
        np.testing.assert_equal(actual, (sim.loss, sim.colors, sim.gradient))
