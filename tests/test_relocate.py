"""Invariants for disjoint merge and split transactions."""
import json
import unittest

import numpy as np

from energy import Energy
from relocate import AllocationSimulation
from tests.test_mesh import diagonal


def experiment(seed=0):
    """Prepare a nonstationary mesh with nonzero optimizer history."""
    sim = AllocationSimulation(diagonal(), 30, seed, 'adam', .65)
    for _ in range(10):
        sim.step()
    return sim


def merge_only(image, points, event, rings):
    """Build the whole intermediate partition with one face and two sites removed."""
    merged = rings.copy()
    for k in (0, 2, 3):
        merged[event['ids'][k]] = event['newFaces'][k]
    del merged[event['ids'][1]]
    retained = sorted(set(range(len(points))) - set(event['uv']))
    remap = {j: i for i, j in enumerate(retained)}
    faces = [[remap[v] for v in ring] for ring in merged]
    return Energy(image, faces).evaluate(points[retained])[0]


class RelocateTests(unittest.TestCase):
    """Independently re-evaluate the two counterfactual paths and their geometry."""

    def assert_mesh(self, sim):
        self.assertFalse(sim._violations(sim.points).any())
        directed, adjacent = set(), set()
        degree = np.zeros(len(sim.points), int)
        total = 0
        for ring in sim.faces:
            self.assertEqual(len(set(ring)), len(ring))
            x, y = sim.points[ring].T
            area = .5 * (x @ np.roll(y, -1) - y @ np.roll(x, -1))
            self.assertGreater(area, 1e-8)
            total += area
            for u, v in zip(ring, ring[1:]+ring[:1]):
                self.assertNotIn((u, v), directed)
                directed.add((u, v))
        self.assertAlmostEqual(total, np.prod(sim.size), places=8)
        for u, v, a, b in Energy(diagonal(), sim.faces).edges:
            degree[[u, v]] += 1
            if b >= 0:
                self.assertIn((v, u), directed)
                pair = tuple(sorted((a, b)))
                self.assertNotIn(pair, adjacent)
                adjacent.add(pair)
        np.testing.assert_array_equal(degree, np.where(sim.fixed.all(axis=1), 2, 3))

    def test_loss_decomposition_and_traces(self):
        sim = experiment()
        image, pts, rings, mse = diagonal(), sim.points.copy(), sim.faces.copy(), sim.loss
        initial_counts = len(sim.faces), len(sim.points), len(sim._edges)
        move = sim.relocate(0)
        self.assertIsNotNone(move)
        self.assertEqual(move, json.loads(json.dumps(move)))
        self.assertEqual(move['kind'], 'move')
        self.assertIn(sim.last_attempts, (1, 2, 3))
        self.assertEqual(initial_counts, (len(sim.faces), len(sim.points), len(sim._edges)))
        self.assert_mesh(sim)
        ids, uv = move['ids'], move['uv']
        self.assertEqual(len(set(ids)), 7)
        self.assertEqual([rings[i] for i in ids], move['oldFaces'])
        self.assertEqual([sim.faces[i] for i in ids], move['newFaces'])
        intermediate = merge_only(image, pts, move, rings)
        self.assertAlmostEqual(intermediate - mse, move['mergeCost'], places=13)
        self.assertAlmostEqual(intermediate - sim.loss, move['splitGain'], places=13)
        self.assertEqual(move['oldTrace'][0], move['before'])
        for branch, faces in [('oldTrace', rings), ('newTrace', sim.faces)]:
            evaluator = Energy(image, faces)
            self.assertEqual(len(move[branch]), 7)
            for state in move[branch]:
                sample = pts.copy()
                sample[uv] = state['xy']
                loss, colors, _ = evaluator.evaluate(sample)
                self.assertAlmostEqual(loss, state['loss'], places=12)
                np.testing.assert_allclose(colors[ids], state['colors'], atol=1e-11)
                if branch == 'newTrace':
                    for point, neighbor in zip(uv, ids[-2:]):
                        ring = faces[neighbor]
                        k = ring.index(point)
                        self.assertEqual([i for i in ring if i != point], rings[neighbor])
                        start, end = sample[ring[k-1]], sample[ring[(k+1) % len(ring)]]
                        d, pos = end-start, sample[point]-start
                        self.assertAlmostEqual(pos[0]*d[1], pos[1]*d[0], places=10)
                        self.assertTrue(0 < pos @ d < d @ d)
        self.assertLess(sim.loss+1e-12, min(s['loss'] for s in move['oldTrace']))
        self.assertAlmostEqual(sim.loss, min(s['loss'] for s in move['newTrace']), places=13)
        self.assertEqual(sim.loss, move['newTrace'][move['best']]['loss'])

    def test_optimizer_history_and_reproducibility(self):
        left, right = experiment(), experiment()
        old = left._m.copy(), left._v.copy(), left.points.copy()
        stream = left._order_rng.bit_generator.state
        event = left.relocate(0)
        self.assertEqual(event, right.relocate(0))
        self.assertEqual(stream, left._order_rng.bit_generator.state)
        moved = event['uv']
        keep = np.ones(len(left.points), bool)
        keep[moved] = False
        for original, current in zip(old, (left._m, left._v, left.points)):
            np.testing.assert_array_equal(original[keep], current[keep])
        for values in (left._m, left._v, left._t):
            np.testing.assert_array_equal(values[moved], 0)
        np.testing.assert_array_equal(left._t[keep], 10)
        np.testing.assert_equal(left.step(), right.step())
        np.testing.assert_array_equal(left._t[moved], 1)

    def test_rejections_do_not_mutate(self):
        for count in (5, 30):
            sim = AllocationSimulation(np.full((64, 64, 3), .5), count, 42, 'adam', .65)
            old = sim.frame()
            self.assertIsNone(sim.relocate(42))
            np.testing.assert_equal(old, sim.frame())
            self.assertEqual(sim.last_attempts, 0 if count == 5 else 3)
        sim = experiment()
        for i in np.flatnonzero(~sim.fixed.any(axis=1)):
            sim.pin(int(i))
        sim.step()
        old = sim.frame()
        moments = sim._m.copy(), sim._v.copy(), sim._t
        self.assertIsNone(sim.relocate(0))
        self.assertEqual(sim.last_attempts, 0)
        np.testing.assert_equal(old, sim.frame())
        np.testing.assert_equal(moments, (sim._m, sim._v, sim._t))

    def test_move_then_t1_then_move(self):
        sim = experiment(42)
        self.assertIsNotNone(sim.relocate(42))
        self.assertTrue(any(sim.exchange(u, v, 6) for u, v in sim.eligible()))
        sim.step()
        self.assertIsNotNone(sim.relocate(42))
        self.assert_mesh(sim)
        loss, colors, gradient = Energy(diagonal(), sim.faces).evaluate(sim.points)
        self.assertEqual(loss, sim.loss)
        np.testing.assert_array_equal(colors, sim.colors)
        np.testing.assert_array_equal(gradient, sim.gradient)

    def test_total_residual(self):
        image = np.random.default_rng(7).random((30, 51, 3))
        sim = AllocationSimulation(image, 18, 1, 'adam', .65)
        for _ in range(3):
            area, errors = sim._statistics()
            self.assertTrue(np.all(area > 0))
            self.assertAlmostEqual(area.sum(), 30*51, places=10)
            self.assertTrue(np.all(errors >= -1e-10))
            self.assertAlmostEqual(errors.sum()/image.size, sim.loss, places=13)
            sim.step()
            sim.relocate(1)
