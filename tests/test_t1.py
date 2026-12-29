"""Independent replay, topology and optimizer checks for T1 exchanges."""
from copy import deepcopy
import json
import unittest

import numpy as np

from energy import Energy
from mesh import Simulation
from t1 import TopologySimulation
from tests.test_mesh import diagonal


def four_case(flat=False):
    """A vertical junction in a target with a horizontal contrast boundary."""
    image = np.zeros((64, 64, 3))
    if not flat:
        image[32:] = 1
    points = [[0, 0], [64, 0], [64, 64], [0, 64], [32, 30], [32, 34]]
    faces = [[0, 4, 5, 3], [2, 5, 4, 1], [1, 4, 0], [3, 5, 2]]
    sim = TopologySimulation(image, 4, 42, "adam", .65, initial=(points, faces))
    return image, sim


def adjacency(rings):
    """Extract neighboring region pairs directly from the face rings."""
    shared, directed = set(), {}
    for index, ring in enumerate(rings):
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if (b, a) in directed:
                shared.add((directed[b, a], index))
            directed[a, b] = index
    return shared


class T1Tests(unittest.TestCase):
    """An accepted transaction must be both geometrically valid and advantageous."""

    def check_trace(self, image, points, faces, event):
        """Rebuild each recorded trial frame using uncached, full-image integrals."""
        self.assertEqual(json.loads(json.dumps(event)), event)
        ids = event["ids"]
        for side in ("old", "new"):
            rings = faces.copy()
            for face, ring in zip(ids, event[side+"Faces"]):
                rings[face] = ring
            energy = Energy(image, rings)
            for state in event[side+"Trace"]:
                candidate = points.copy()
                candidate[event["uv"]] = state["xy"]
                loss, colors, _ = energy.evaluate(candidate)
                self.assertAlmostEqual(loss, state["loss"], places=12)
                np.testing.assert_allclose(state["colors"], colors[ids], atol=1e-10)
        self.assertEqual(event["before"], event["oldTrace"][0])
        best = event["newTrace"][event["best"]]["loss"]
        self.assertAlmostEqual(best, min(s["loss"] for s in event["newTrace"]), places=13)
        self.assertLess(best + 1e-12, min(s["loss"] for s in event["oldTrace"]))

    def test_exact_adjacency_change(self):
        for trials in (0, 6):
            image, sim = four_case()
            self.assertEqual(sim.eligible(), [(4, 5)])
            old, pts = deepcopy(sim.faces), sim.points.copy()
            event = sim.exchange(4, 5, trials)
            self.assertEqual(event["ids"], [0, 1, 2, 3])
            self.assertEqual(adjacency(old) - adjacency(sim.faces), {(0, 1)})
            self.assertEqual(adjacency(sim.faces) - adjacency(old), {(2, 3)})
            self.assertEqual(len(event["oldTrace"]), trials+1)
            self.assertEqual(len(event["newTrace"]), trials+1)
            self.assertEqual(event["newTrace"][event["best"]]["loss"], sim.loss)
            self.check_trace(image, pts, old, event)
            np.testing.assert_array_equal(pts[:4], sim.points[:4])
            self.assertFalse(sim._violations(sim.points).any())
            self.assertEqual(sim.iteration, 0)

    def test_rejected_transaction(self):
        _, sim = four_case(flat=True)
        sim.step()
        _, old = four_case(flat=True)
        old.step()
        for u, v in ((0, 1), (1, 4), (5, 4), (4, 5), (-1, 99)):
            self.assertIsNone(sim.exchange(u, v, 6))
        self.assertEqual(sim.faces, old.faces)
        np.testing.assert_equal(sim.frame(), old.frame())
        np.testing.assert_equal(sim._m, old._m)
        np.testing.assert_equal(sim._v, old._v)
        self.assertEqual(sim._t, old._t)
        self.assertEqual(sim._order_rng.bit_generator.state, old._order_rng.bit_generator.state)
        _, sim = four_case()
        sim.pin(4)
        self.assertEqual(sim.eligible(), [])
        self.assertIsNone(sim.exchange(4, 5, 6))
        sim.pin(4)
        self.assertIsNotNone(sim.exchange(5, 4))

    def test_unmodified_path(self):
        args = diagonal(), 24, 1, "adam", .65
        actual = TopologySimulation(*args)
        expected = Simulation(*args, strategy="local")
        for _ in range(50):
            actual.eligible()
            np.testing.assert_equal(actual.step(), expected.step())

    def test_trial_can_cross_loss_barrier(self):
        sim = TopologySimulation(diagonal(), 15, 0, "adam", .65)
        for _ in range(10):
            sim.step()
        crossed = False
        for u, v in sim.eligible():
            points, faces = sim.points.copy(), deepcopy(sim.faces)
            m, var = sim._m.copy(), sim._v.copy()
            ages = np.broadcast_to(sim._t, (len(points), 1)).copy()
            event = sim.exchange(u, v, 6)
            if event is None:
                continue
            self.check_trace(diagonal(), points, faces, event)
            frozen = np.ones(len(points), dtype=bool)
            frozen[[u, v]] = False
            np.testing.assert_array_equal(points[frozen], sim.points[frozen])
            for expected, actual in ((m, sim._m), (var, sim._v), (ages, sim._t)):
                np.testing.assert_array_equal(actual[frozen], expected[frozen])
                np.testing.assert_array_equal(actual[~frozen], 0)
            if event["newTrace"][0]["loss"] > event["before"]["loss"] + 1e-6:
                crossed = True
                self.assertGreater(event["best"], 0)
                break
        self.assertTrue(crossed)
        sim.step()
        np.testing.assert_array_equal(sim._t[[u, v]], 1)
        self.assertFalse(sim._violations(sim.points).any())
