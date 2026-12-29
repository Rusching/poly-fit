"""Independently enumerate small meshes and replay permanent reductions."""
import json
import unittest

import numpy as np

from energy import Energy
from reduce import ReduceSimulation
from t1 import TopologySimulation
from tests.test_mesh import diagonal
from topology_trials import search


def compact(rings, points, b, uv):
    """Retain ascending IDs and return the two inverse maps."""
    fids = [i for i in range(len(rings)) if i != b]
    pids = [i for i in range(len(points)) if i not in uv]
    faces = [[pids.index(p) for p in rings[i]] for i in fids]
    return faces, pids, fids


def enumerate_losses(image, sim):
    """Rebuild and reintegrate the entire image for every undirected interior edge."""
    directed = {(u, v): i for i, r in enumerate(sim.faces)
                for u, v in zip(r, r[1:]+r[:1])}
    losses = []
    for (u, v), a in directed.items():
        if u >= v or (v, u) not in directed or sim.pinned[[u, v]].any():
            continue
        b = directed[v, u]
        rings = [[p for p in ring if p not in (u, v)] for ring in sim.faces]
        joined = []
        for face, start in ((a, v), (b, u)):
            r = sim.faces[face]
            k = r.index(start)
            joined.extend(r[(k+j) % len(r)] for j in range(1, len(r)-1))
        rings[a] = joined
        faces, keep, _ = compact(rings, sim.points, b, (u, v))
        try:
            candidate = TopologySimulation(image, len(faces), 0, 'adam', .65,
                                           initial=(sim.points[keep], faces))
        except ValueError:
            continue
        degree = np.bincount(candidate._edges.ravel(), minlength=len(keep))
        if np.array_equal(degree, np.where(candidate.fixed.all(axis=1), 2, 3)):
            losses.append((candidate.loss, [u, v]))
    return sorted(losses)


def setup_mesh(image, n, seed):
    """Accumulate nonzero optimizer state before proposing a reduction."""
    sim = ReduceSimulation(image, n, seed, 'adam', .65)
    for _ in range(10):
        sim.step()
    return sim


class ReduceTests(unittest.TestCase):
    """Check full ranking, trial states, optimizer migration and legal failures."""

    def test_all_legal_merges_match_exhaustive_reintegration(self):
        image = np.random.default_rng(17).random((37, 51, 3))
        for n in (3, 8, 21):
            sim = setup_mesh(image, n, 42)
            expected = enumerate_losses(image, sim)
            self.assertTrue(expected)
            actual = [(item[0].loss, item[3]) for item in sim._ranked()]
            self.assertEqual([uv for _, uv in actual], [uv for _, uv in expected])
            np.testing.assert_allclose([loss for loss, _ in actual],
                                       [loss for loss, _ in expected], rtol=0, atol=1e-13)
            for mode, k in [('M1', 1), ('M2', 3)]:
                run = setup_mesh(image, n, 42)
                event = run.reduce_one(mode, 42)
                self.assertEqual([a['uv'] for a in event['attempts']], [uv for _, uv in expected[:k]])
                if mode == 'M1':
                    self.assertEqual(run.loss, expected[0][0])
                    self.assertEqual(len(event['attempts'][0]['trace']), 1)

    def test_trial_replay_and_compaction(self):
        """Reconstruct all trial colors and geometry from pre-commit indices."""
        image = diagonal()
        endpoints, winners = set(), set()
        for n in (2, 3, 8, 20):
            sim = setup_mesh(image, n, 0)
            old, points, fixed = sim.faces, sim.points, sim.fixed
            before = dict(points=points.tolist(), colors=sim.colors.tolist(), loss=sim.loss)
            event = sim.reduce_one('M2', 0)
            self.assertEqual(json.loads(json.dumps(event, allow_nan=False)), event)
            self.assertEqual((event['kind'], event['step'], event['mode']), ('merge', 10, 'M2'))
            self.assertEqual(event['before'], before)
            best = []
            for j, a in enumerate(event['attempts']):
                uv, ids = a['uv'], a['ids']
                endpoints.add(int(fixed[uv].sum()))
                self.assertEqual(ids[:2], a['src'])
                self.assertEqual(a['newFaces'][1], [])
                rings = old.copy()
                for i, r in zip(ids, a['newFaces']):
                    rings[i] = r
                for i in ids[2:]:
                    self.assertEqual(rings[i], [p for p in old[i] if p not in uv])
                self.assertEqual(set(rings[ids[0]]), (set(old[ids[0]]) | set(old[ids[1]])) - set(uv))
                faces, pids, fids = compact(rings, points, ids[1], uv)
                evaluator = Energy(image, faces)
                free = {p for r in a['newFaces'] for p in r if not fixed[p].all()}
                self.assertEqual(a['moved'], sorted(free))
                self.assertEqual(len(a['trace']), 7)
                losses = []
                for k, state in enumerate(a['trace']):
                    trial = points.copy()
                    if free:
                        trial[a['moved']] = state['xy']
                    np.testing.assert_array_equal(trial[fixed], points[fixed])
                    if k == 0:
                        np.testing.assert_array_equal(trial, points)
                    loss, colors, _ = evaluator.evaluate(trial[pids])
                    replay = np.array(before['colors'])
                    replay[a['painted']] = state['colors']
                    np.testing.assert_allclose(colors, replay[fids], atol=1e-12)
                    self.assertAlmostEqual(loss, state['loss'], places=13)
                    losses.append(loss)
                    if j == event['winner'] and k == a['best']:
                        np.testing.assert_array_equal(sim.points, trial[pids])
                        self.assertEqual(sim.faces, faces)
                self.assertEqual(a['best'], int(np.argmin(losses)))
                best.append(min(losses))
            self.assertEqual(event['winner'], int(np.argmin(best)))
            self.assertEqual(sim.loss, min(best))
            winners.add(event['winner'])
            self.assertEqual((len(sim.faces), len(sim.points), len(sim._edges)), (n-1, 2*n, 3*n-2))
            self.assertFalse(sim._violations(sim.points).any())
            if n == 2:
                self.assertGreater(sim.loss, before['loss'])
        self.assertEqual(endpoints, {0, 1, 2})
        self.assertIn(1, winners)

    def test_live_state_rng_and_multiple_merges(self):
        pair = [ReduceSimulation(diagonal(), 24, 0, 'adam', .65) for _ in range(2)]
        for sim in pair:
            sim.pin(int(np.flatnonzero(~sim.fixed.any(axis=1))[0]))
            for _ in range(10):
                sim.step()
        left, right = pair
        for mode in ('M2', 'M1', 'M2'):
            rng = left._order_rng.bit_generator.state
            points, fixed, pins = left.points.copy(), left.fixed.copy(), left.pinned.copy()
            ages = np.broadcast_to(left._t, (len(points), 1))
            history = (left._m.copy(), left._v.copy(), ages.copy())
            event = left.reduce_one(mode, 42)
            self.assertEqual(event, right.reduce_one(mode, 42))
            self.assertEqual(left._order_rng.bit_generator.state, rng)
            self.assertEqual(left.iteration, 10)
            chosen = event['attempts'][event['winner']]
            keep = [i for i in range(len(points)) if i not in chosen['uv']]
            moved = (points[keep] != left.points).any(axis=1)
            self.assertTrue(left.pinned.any())
            np.testing.assert_array_equal(left.fixed, fixed[keep])
            np.testing.assert_array_equal(left.pinned, pins[keep])
            np.testing.assert_array_equal(left.points[left.pinned], points[pins])
            for old, new in zip(history, (left._m, left._v, left._t)):
                np.testing.assert_array_equal(old[keep][~moved], new[~moved])
                np.testing.assert_array_equal(new[moved], 0)
        np.testing.assert_equal(left.step(), right.step())
        self.assertEqual(search(left, 'D', 42), search(right, 'D', 42))
        result = Energy(diagonal(), left.faces).evaluate(left.points)
        np.testing.assert_equal(result, (left.loss, left.colors, left.gradient))

    def test_uniform_ties_and_rejection(self):
        image = np.zeros((32, 48, 3))
        sim = setup_mesh(image, 12, 42)
        event = sim.reduce_one('M2', 0)
        self.assertEqual(event['winner'], 0)
        self.assertEqual(len(event['attempts']), 3)
        self.assertTrue(all(a['best'] == 0 for a in event['attempts']))
        self.assertEqual(sim.loss, 0)
        for i in np.flatnonzero(~sim.fixed.all(axis=1)):
            sim.pin(int(i))
        for model in (sim, ReduceSimulation(image, 1, 0, 'adam', .65)):
            before = model.frame()
            with self.assertRaises(ValueError):
                model.reduce_one('M0', 0)
            for mode in ('M1', 'M2'):
                event = model.reduce_one(mode, 0)
                self.assertEqual((event['winner'], event['attempts']), (-1, []))
                self.assertTrue(event['reason'])
                np.testing.assert_equal(model.frame(), before)
