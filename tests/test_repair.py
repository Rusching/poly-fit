"""Reintegrate temporary and finalized repairs without the searcher's local patches."""
from collections import Counter
import json
import unittest

import numpy as np

from energy import Energy
from repair import RepairSimulation, _mesh
from tests.test_mesh import diagonal
from topology_trials import search


def early(seed, count):
    """Grow at step 24 and stop after two more ordinary updates."""
    sim = RepairSimulation(diagonal(), 1, seed, 'adam', .65)
    for step in range(1, 27):
        sim.step()
        if step == 24:
            for _ in range(count-1):
                sim.grow(seed)
    return sim


class RepairTests(unittest.TestCase):
    """Check both endpoint budgets and the matched incumbent threshold."""

    def check_attempt(self, rings, points, attempt):
        """Rebuild the full image for the merged mesh and all fourteen trials."""
        ids, uv = attempt['ids'], attempt['uv']
        a, b = attempt['src']
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([rings[i] for i in ids], attempt['oldFaces'])
        self.assertEqual(attempt['before'], attempt['oldTrace'][0])
        self.assertEqual(attempt['before']['xy'], points[uv].tolist())
        self.assertEqual(attempt['mode'] == 'local', attempt['target'] == a)
        merged, new = rings.copy(), rings.copy()
        for k, i in enumerate(ids):
            merged[i], new[i] = attempt['mergedFaces'][k], attempt['newFaces'][k]
        self.assertEqual(merged[b], [])
        self.assertEqual(set(merged[a]), (set(rings[a]) | set(rings[b])) - set(uv))
        for i in range(len(merged)):
            if i not in (a, b):
                self.assertEqual(merged[i], [j for j in rings[i] if j not in uv])
        middle = attempt['merged']
        self.assertEqual(middle['xy'], [])
        self.assertEqual(middle['colors'][ids.index(b)], [])
        retained = sorted(set(range(len(points))) - set(uv))
        faces = [i for i in range(len(merged)) if i != b]
        compact = [[retained.index(j) for j in merged[i]] for i in faces]
        loss, colors, _ = Energy(diagonal(), compact).evaluate(points[retained])
        self.assertAlmostEqual(loss, middle['loss'], places=13)
        for i, mean in zip(ids, middle['colors']):
            if i != b:
                np.testing.assert_allclose(colors[faces.index(i)], mean, atol=1e-11)
        child, second = new[attempt['target']], new[b]
        self.assertEqual([child[0], child[-1]], uv)
        self.assertEqual([second[-1], second[0]], uv)
        hosts = [(second[-2], child[1]), (child[-2], second[1])]
        original = points[uv]
        fixed = (original == 0) | (original == 64)
        for branch, faces in [('oldTrace', rings), ('newTrace', new)]:
            model = Energy(diagonal(), faces)
            self.assertEqual(len(attempt[branch]), 7)
            for state in attempt[branch]:
                sample = points.copy()
                sample[uv] = state['xy']
                loss, means, _ = model.evaluate(sample)
                self.assertAlmostEqual(loss, state['loss'], places=13)
                np.testing.assert_allclose(means[ids], state['colors'], atol=1e-11)
                xy = sample[uv]
                self.assertEqual(((xy == 0) | (xy == 64)).sum(), fixed.sum())
                if branch == 'oldTrace':
                    np.testing.assert_array_equal(xy[fixed], original[fixed])
                else:
                    for p, (i, j) in zip(xy, hosts):
                        x, d = p - points[i], points[j] - points[i]
                        self.assertTrue(0 < x @ d < d @ d)
                        self.assertAlmostEqual(x[0]*d[1], x[1]*d[0], places=10)
        losses = [s['loss'] for s in attempt['newTrace']]
        self.assertEqual(losses[attempt['best']], min(losses))

    def test_first_seam_can_change_boundary_axes(self):
        sim = early(0, 2)
        rings, points, fixed = sim.faces, sim.points, sim.fixed.copy()
        event = sim.repair(0)
        self.assertEqual((event['kind'], event['step']), ('repair', 26))
        self.assertEqual(event, json.loads(json.dumps(event, allow_nan=False)))
        self.assertGreaterEqual(event['winner'], 0)
        self.assertEqual(len(event['attempts']), 3)
        for attempt in event['attempts']:
            self.assertEqual(attempt['mode'], 'local')
            self.check_attempt(rings, points, attempt)
        self.assertFalse(np.array_equal(fixed, sim.fixed))
        self.assertEqual(sim.fixed.sum(), fixed.sum())
        np.testing.assert_array_equal(sim.fixed, (sim.points == 0) | (sim.points == sim.size))
        before = sim.points.copy()
        sim.step()
        np.testing.assert_array_equal(sim.points[sim.fixed], before[sim.fixed])

    def test_all_endpoint_types_and_overlapping_neighbors(self):
        boundary, accepted = set(), set()
        for count in (2, 3, 8, 30):
            sim = RepairSimulation(diagonal(), count, 0, 'adam', .65)
            for _ in range(10):
                sim.step()
            rings, points, fixed = sim.faces, sim.points, sim.fixed
            event = sim.repair(0)
            modes = Counter(attempt['mode'] for attempt in event['attempts'])
            self.assertLessEqual(max(modes.values()), 3)
            passing = []
            for j, attempt in enumerate(event['attempts']):
                self.check_attempt(rings, points, attempt)
                boundary.add(int(fixed[attempt['uv']].sum()))
                new = attempt['newTrace'][attempt['best']]['loss']
                if new < min(s['loss'] for s in attempt['oldTrace']) - 1e-12:
                    passing.append((new, j))
            if count == 3:
                self.assertTrue(modes['remote'])
                self.assertTrue(all(len(a['ids']) == 3 for a in event['attempts']))
            self.assertEqual((sim.loss, event['winner']), min(passing))
            winner = event['attempts'][event['winner']]
            accepted.add(winner['mode'])
            self.assertEqual([sim.faces[i] for i in winner['ids']], winner['newFaces'])
            self.assertEqual(sim.points[winner['uv']].tolist(), winner['newTrace'][winner['best']]['xy'])
            self.assertEqual((len(sim.faces), len(sim.points), len(sim._edges)),
                             (count, 2*count+2, 3*count+1))
            self.assertEqual(sim.fixed.sum(), fixed.sum())
            self.assertFalse(sim._violations(sim.points).any())
        self.assertEqual(boundary, {0, 1, 2})
        self.assertEqual(accepted, {'local', 'remote'})

    def test_improving_proposal_can_lose_to_incumbent(self):
        """A gain over the current image alone does not justify a transaction."""
        sim = early(12, 3)
        frame = sim.frame()
        rings = [ring.copy() for ring in sim.faces]
        moments = [x.copy() for x in (sim._m, sim._v, sim._t)]
        event = sim.repair(12)
        self.assertEqual(event['winner'], -1)
        self.assertTrue(event['reason'])
        best = [a['newTrace'][a['best']]['loss'] for a in event['attempts']]
        self.assertLess(min(best), frame['loss'] - 1e-12)
        for attempt, loss in zip(event['attempts'], best):
            self.assertGreaterEqual(loss, min(s['loss'] for s in attempt['oldTrace']) - 1e-12)
        np.testing.assert_equal(frame, sim.frame())
        np.testing.assert_equal(moments, [sim._m, sim._v, sim._t])
        self.assertEqual(sim.faces, rings)

    def test_optimizer_state_streams_and_followup_edits(self):
        pair = [RepairSimulation(diagonal(), 8, 0, 'adam', .65) for _ in range(2)]
        for sim in pair:
            sim.pin(int(np.flatnonzero(~sim.fixed.any(axis=1))[0]))
            for _ in range(10):
                sim.step()
        left, right = pair
        previous = left.points.copy(), left._m.copy(), left._v.copy(), left.fixed.copy()
        rng = left._order_rng.bit_generator.state
        event = left.repair(0)
        self.assertEqual(event, right.repair(0))
        self.assertEqual(rng, left._order_rng.bit_generator.state)
        self.assertGreaterEqual(event['winner'], 0)
        uv = event['attempts'][event['winner']]['uv']
        mask = np.ones(len(left.points), bool)
        mask[uv] = False
        self.assertTrue(left.pinned.any())
        self.assertFalse(left.pinned[uv].any())
        for old, new in zip(previous, (left.points, left._m, left._v, left.fixed)):
            np.testing.assert_array_equal(old[mask], new[mask])
        for values in (left._m, left._v, left._t):
            np.testing.assert_array_equal(values[uv], 0)
        np.testing.assert_array_equal(left._t[mask], 10)
        np.testing.assert_equal(left.step(), right.step())
        np.testing.assert_array_equal(left._t[uv], 1)
        for sim in pair:
            self.assertTrue(search(sim, 'D', 0)[1])
        self.assertEqual(left.grow(0), right.grow(0))
        self.assertEqual(left.repair(0), right.repair(0))
        result = Energy(diagonal(), left.faces).evaluate(left.points)
        np.testing.assert_equal(result, (left.loss, left.colors, left.gradient))

    def test_unavailable_and_flat_cases(self):
        for count in (1, 8):
            sim = RepairSimulation(np.full((48, 64, 3), .5), count, 1, 'adam', .65)
            frame = sim.frame()
            event = sim.repair(1)
            self.assertEqual(event['winner'], -1)
            self.assertEqual(bool(event['attempts']), count > 1)
            np.testing.assert_equal(sim.frame(), frame)
        for i in np.flatnonzero(~sim.fixed.all(axis=1)):
            sim.pin(int(i))
        self.assertEqual(sim.repair(1)['attempts'], [])
        bad = sim.points.copy()
        u, v = sim._edges[0]
        bad[u] = bad[v]
        self.assertIsNone(_mesh(sim, sim.faces, bad))
