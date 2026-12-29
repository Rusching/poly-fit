"""Behavior checks for constrained polygon optimization."""
from collections import Counter
import unittest

import numpy as np

from mesh import Simulation


def diagonal(size=64):
    """Generate a two-tone target without any file dependencies."""
    y, x = np.indices((size, size))
    return np.repeat((x > y * 0.8 + size / 8)[..., None], 3, axis=2).astype(float)


class MeshTests(unittest.TestCase):
    """Test geometry, convergence on a simple target and intervention semantics."""

    def assert_partition(self, sim):
        """Check boundary closure, edge sharing and area independently of the evaluator."""
        edges = Counter()
        total = 0
        for ring in sim.faces:
            x, y = sim.points[ring].T
            area = (x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2
            self.assertGreater(area, 0)
            total += area
            edges.update(zip(ring, ring[1:] + ring[:1]))
        self.assertAlmostEqual(total, np.prod(sim.size), places=7)
        for (a, b), count in edges.items():
            self.assertEqual(count, 1)
            boundary = np.any((sim.points[a] == sim.points[b]) & sim.fixed[a])
            self.assertEqual(edges[b, a], 0 if boundary else 1)

    def test_reproducible_seed_and_limits(self):
        image = diagonal()
        for count in (2, 1000):
            sim = Simulation(image, count, 42, "adam", 0.2)
            other = Simulation(1-image, count, 42, "adam", 0.2)
            np.testing.assert_array_equal(sim.points, other.points)
            self.assertEqual(sim.faces, other.faces)
            self.assertEqual(len(sim.faces), count)
            sim.step()
            self.assert_partition(sim)
        for count in (1, 1001):
            with self.assertRaises(ValueError):
                Simulation(image, count, 42, "adam", 0.2)

    def test_both_optimizers_reduce_loss(self):
        for optimizer, lr in [("adam", 0.35), ("sgd", 500)]:
            sim = Simulation(diagonal(), 30, 42, optimizer, lr)
            start = sim.frame()
            for _ in range(80):
                last = sim.step()
            self.assertLess(last["loss"], start["loss"] * 0.7)
            self.assertEqual(last["iteration"], 80)
            np.testing.assert_array_equal(start["points"][sim.fixed], sim.points[sim.fixed])
            self.assert_partition(sim)

    def test_flat_image_has_no_geometric_forces(self):
        sim = Simulation(np.full((32, 32, 3), 0.5), 25, 42, "adam", 1)
        first = sim.frame()
        np.testing.assert_allclose(sim.step()["points"], first["points"], atol=1e-12)

    def test_manual_move_and_pin_history(self):
        sim = Simulation(diagonal(16), 3, 2, "adam", 0.1)
        original = sim.frame()
        index = int(np.flatnonzero(~sim.fixed.any(axis=1))[0])
        moved = sim.move(index, 1, 1)
        self.assertEqual(moved["event"], "move")
        self.assertEqual(moved["iteration"], 0)
        np.testing.assert_allclose(moved["delta"], moved["points"] - original["points"])
        # A valid indentation must survive even when a face ceases to be convex.
        turns = []
        for ring in sim.faces:
            dx, dy = np.diff(sim.points[ring + [ring[0]]], axis=0).T
            turns.extend(dx * np.roll(dy, -1) - dy * np.roll(dx, -1))
        self.assertLess(min(turns), 0)
        frozen = sim.pin(index)
        with self.assertRaises(ValueError):
            sim.move(index, 2, 2)
        sim.step()
        np.testing.assert_equal(sim.points[index], [1, 1])
        self.assertEqual(sim.pin(index)["pins"], [])
        sim.move(index, 2, 2)
        self.assertEqual(frozen["pins"], [index])
        np.testing.assert_equal(moved["points"][index], [1, 1])

    def test_reject_crossing_and_boundary_violation(self):
        sim = Simulation(diagonal(16), 4, 1, "adam", 0.3)
        interior = np.flatnonzero(~sim.fixed.any(axis=1))
        i = int(interior[sim.points[interior, 0].argmax()])
        before = sim.frame()
        for bad in [(1, 15), (-1, 0), (0, 0), (np.nan, 2)]:
            with self.assertRaises(ValueError):
                sim.move(i, *bad)
        np.testing.assert_array_equal(sim.points, before["points"])
        self.assertEqual(sim.loss, before["loss"])
        corner = int(np.flatnonzero(sim.fixed.all(axis=1))[0])
        with self.assertRaises(ValueError):
            sim.pin(corner)
        side = int(np.flatnonzero((sim.points[:, 0] == 0) & ~sim.fixed[:, 1])[0])
        sim.move(side, 3, 10)
        np.testing.assert_equal(sim.points[side], [0, 10])

    def test_backtrack_does_not_freeze_distant_updates(self):
        sim = Simulation(diagonal(), 40, 42, "adam", 0.3)
        interior = np.flatnonzero(~sim.fixed.any(axis=1))
        left = int(interior[sim.points[interior, 0].argmin()])
        right = int(interior[sim.points[interior, 0].argmax()])
        proposed = np.zeros_like(sim.points)
        proposed[left, 0] = -2000
        proposed[right, 0] = 0.001
        accepted = sim._backtrack(proposed)
        self.assertGreater(accepted[left, 0], 0)
        self.assertAlmostEqual(accepted[right, 0] - sim.points[right, 0], 0.001)
