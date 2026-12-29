"""Regression checks for the two geometric backtracking strategies."""
import unittest

import numpy as np

from mesh import Simulation
from tests.test_mesh import diagonal


def full_check_sweep(sim, displacement, order):
    """Test every trial against the full mesh, bypassing local acceleration."""
    points = sim.points.copy()
    for index in order:
        old = points[index].copy()
        for depth in range(9):
            points[index] = old + displacement[index] / (2 ** depth)
            if not sim._violations(points).any():
                break
        else:
            points[index] = old
    return points


class LocalTests(unittest.TestCase):
    """Check initial-state identity, replayability and acceptance decisions."""

    def test_strategy_default_and_shared_start(self):
        args = diagonal(), 30, 42, "adam", .65
        default = Simulation(*args)
        group = Simulation(*args, strategy="group")
        local = Simulation(*args, strategy="local")
        self.assertEqual(default.strategy, "group")
        self.assertEqual(default.faces, local.faces)
        np.testing.assert_equal(default.frame(), local.frame())
        for _ in range(25):
            np.testing.assert_equal(default.step(), group.step())
        with self.assertRaises(ValueError):
            Simulation(*args, strategy="bad")

    def test_random_sweeps_match_full_checks(self):
        rng = np.random.default_rng(829)
        for count in (2, 7, 39, 100):
            sim = Simulation(diagonal(), count, 20, "adam", .65, "local")
            reference_rng = np.random.default_rng(np.random.SeedSequence(20, spawn_key=(0,)))
            for scale in (10, .5, 200, 1, 1e5):
                d = rng.normal(size=sim.points.shape) * scale
                d[sim.fixed] = 0
                order = reference_rng.permutation(len(sim.points))
                expected = full_check_sweep(sim, d, order)
                actual = sim._backtrack(d)
                np.testing.assert_array_equal(actual, expected)
                sim._accept(actual, "step")

    def test_collision_does_not_shorten_neighbor(self):
        # Drive an internal point far outside while its neighbor moves safely.
        group = Simulation(diagonal(), 20, 42, "adam", .65)
        local = Simulation(diagonal(), 20, 42, "adam", .65, "local")
        a,b = next((a,b) for a,b in local._edges if not local.fixed[[a,b]].any())
        d = np.zeros_like(local.points)
        d[a,0] = -50000
        d[b,1] = 0.01
        accepted = local._backtrack(d)
        np.testing.assert_array_equal(accepted[a], local.points[a])
        np.testing.assert_array_equal(accepted[b], local.points[b] + d[b])
        self.assertFalse(local._violations(accepted).any())
        self.assertLess(group._backtrack(d)[b,1], accepted[b,1])

    def test_boundary_halving_depth(self):
        local = Simulation(diagonal(), 2, 42, "adam", .65, "local")
        i = int(np.flatnonzero(local.fixed.sum(axis=1) == 1)[0])
        j = int(np.flatnonzero(~local.fixed[i])[0])
        d = np.zeros_like(local.points)
        for factor in (1, 4, 128, 256):
            d[i,j] = -local.points[i,j] * factor
            actual = local._backtrack(d)
            expected = local.points[i,j] * (.5 if factor < 256 else 1.)
            self.assertAlmostEqual(actual[i,j], expected)

    def test_local_reproducible_and_legal(self):
        for method, rate in (("adam", .65), ("sgd", 500)):
            args = diagonal(), 28, 0, method, rate, "local"
            left, right = Simulation(*args), Simulation(*args)
            initial = left.points.copy()
            k = int(np.flatnonzero(~left.fixed.any(axis=1))[0])
            left.pin(k)
            right.pin(k)
            for _ in range(50):
                a, b = left.step(), right.step()
                np.testing.assert_array_equal(a["points"], b["points"])
                self.assertEqual(a["loss"], b["loss"])
                self.assertFalse(left._violations(left.points).any())
                np.testing.assert_array_equal(left.points[k], initial[k])
                np.testing.assert_array_equal(left.points[left.fixed], initial[left.fixed])

    def test_concave_start_and_dense_mesh(self):
        concave = Simulation(diagonal(16), 3, 2, "adam", .65, "local")
        index = int(np.flatnonzero(~concave.fixed.any(axis=1))[0])
        concave.move(index, 1, 1)
        dense = Simulation(diagonal(256), 1000, 42, "adam", .65, "local")
        for sim in (concave, dense):
            start = sim.loss
            for _ in range(10):
                sim.step()
                self.assertFalse(sim._violations(sim.points).any())
            self.assertLess(sim.loss, start)
