"""Independent checks of area moments, jumps and shared-vertex derivatives."""
import unittest

import numpy as np
from numpy.testing import assert_allclose

from energy import Energy


SPLIT = [[0, 1, 4, 5], [1, 2, 3, 4]]


def split_points(x):
    """A vertical cut in a five-by-three test image."""
    return np.array([[0, 0], [x, 0], [5, 0], [5, 3], [x, 3], [0, 3]], dtype=float)


def check_difference(energy, points, directions, step=1e-5):
    """Perturb admissible coordinates and refit all colors on both sides."""
    grad = energy.evaluate(points)[2]
    for index in directions:
        offset = np.zeros_like(points)
        offset[index] = step
        high = energy.evaluate(points + offset)[0]
        low = energy.evaluate(points - offset)[0]
        assert_allclose(grad[index], (high - low) / (2 * step), atol=2e-10, rtol=1e-6)


class EnergyTests(unittest.TestCase):
    """Exercise the continuous objective independently of the optimizer."""

    def test_fractional_cut(self):
        """A black/white step with an off-center cut has a known derivative."""
        image = np.zeros((3, 5, 3))
        image[:, 3:] = 1
        energy = Energy(image, SPLIT)
        for x in [1.75, 2, 2.65]:
            loss, colors, grad = energy.evaluate(split_points(x))
            self.assertAlmostEqual(loss, 2 * (3 - x) / (5 * (5 - x)))
            assert_allclose(colors[0], 0)
            assert_allclose(colors[1], 2 / (5 - x))
            expected = np.zeros_like(grad)
            expected[[1, 4], 0] = -2 / (5 * (5 - x) ** 2)
            assert_allclose(grad, expected, atol=1e-14)

    def test_jump_symmetric_derivative(self):
        """A grid-aligned discontinuity has different one-sided derivatives."""
        image = np.zeros((3, 5, 3))
        image[:, 1] = .5
        image[:, 2:] = 1
        for horizontal in [False, True]:
            if horizontal:
                energy = Energy(image.transpose(1, 0, 2), [f[::-1] for f in SPLIT])
                cut = lambda x: split_points(x)[:, ::-1]
            else:
                energy, cut = Energy(image, SPLIT), split_points
            loss, _, grad = energy.evaluate(cut(2))
            eps = 1e-6
            left = (loss - energy.evaluate(cut(2 - eps))[0]) / eps
            right = (energy.evaluate(cut(2 + eps))[0] - loss) / eps
            self.assertAlmostEqual(left, ((.5 - .25)**2 - (.5 - 1)**2) / 5, places=6)
            self.assertAlmostEqual(right, (1 - .25)**2 / 5, places=6)
            self.assertAlmostEqual(grad[:, int(horizontal)].sum(), (left + right) / 2, places=6)

    def test_diagonal_moments(self):
        """Triangles divide every diagonal pixel exactly in half."""
        image = np.random.default_rng(3).random((7, 7, 3))
        energy = Energy(image, [[0, 1, 2], [2, 3, 0]])
        loss, colors, _ = energy.evaluate([[0, 0], [7, 0], [7, 7], [0, 7]])
        weights = (np.triu(np.ones((7, 7))) - .5 * np.eye(7))[:, :, None]
        error = 0
        for i, weight in enumerate([weights, 1 - weights]):
            mean = (image * weight).sum(axis=(0, 1)) / weight.sum()
            assert_allclose(colors[i], mean, atol=1e-14)
            error += np.sum((image - mean)**2 * weight)
        self.assertAlmostEqual(loss, error / image.size)

    def test_concave_and_constant(self):
        """An L-shaped region includes horizontal and vertical subpixel crossings."""
        faces = [[0, 1, 2, 3, 4, 5], [3, 2, 6, 4]]
        points = np.array([[0, 0], [5, 0], [5, 1.5], [1.2, 1.5], [1.2, 3], [0, 3], [5, 3]])
        for image in [np.full((3, 5, 3), .4), np.random.default_rng(7).random((3, 5, 3))]:
            energy = Energy(image, faces)
            loss, colors, grad = energy.evaluate(points)
            w = np.outer([0, .5, 1], [0, .8, 1, 1, 1])[:, :, None]
            for i, weight in enumerate([1 - w, w]):
                mean = (image * weight).sum(axis=(0, 1)) / weight.sum()
                assert_allclose(colors[i], mean, atol=1e-14)
            if image.max() == image.min():
                self.assertAlmostEqual(loss, 0)
                assert_allclose(grad, 0, atol=1e-14)
            check_difference(energy, points, [(2, 1), (3, 0), (3, 1), (4, 0)])

    def test_random_fans(self):
        """Four incident edges contribute to a single movable vertex."""
        rng = np.random.default_rng(1024)
        faces = [[i, (i+1) % 4, 4] for i in range(4)]
        for _ in range(25):
            energy = Energy(rng.random((9, 14, 3)), faces)
            points = np.array([[0, 0], [14, 0], [14, 9], [0, 9], rng.uniform([1, 1], [13, 8])])
            check_difference(energy, points, [(4, 0), (4, 1)])

    def test_invalid_inputs(self):
        """Reject nonfinite colors, malformed geometry and out-of-bounds vertices."""
        image = np.zeros((3, 5, 3))
        with self.assertRaises(ValueError):
            Energy(image + np.nan, SPLIT)
        with self.assertRaises(ValueError):
            Energy(image, [SPLIT[0], SPLIT[1][::-1]])
        energy = Energy(image, SPLIT)
        for x in (0, 5, 6, -1, np.nan, np.inf):
            with self.assertRaises(ValueError):
                energy.evaluate(split_points(x))


if __name__ == "__main__":
    unittest.main()
