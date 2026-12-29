"""Black-box checks for independent curve evaluation."""
import unittest

import numpy as np

from shadows import references, samples, measure, rings_at


class ShadowChecks(unittest.TestCase):
    def setUp(self):
        self.q = samples([dict(lines=[[[10, 0], [10, 8]]])])
        self.edges = np.array([[0, 1, 0, 1], [0, 1, 0, -1]])

    def score(self, a, b, contrast=1.):
        return measure(self.q, np.array([a, b]), np.array([[0.]*3, [contrast]*3]), self.edges)

    def test_parallel(self):
        self.assertEqual(len(self.q), 8)
        for d, hit, wide in [(0,1,1), (2,1,1), (3,0,1), (4,0,1), (5,0,0)]:
            np.testing.assert_allclose(self.score([10+d,8],[10+d,0]).mean(0), [hit,wide,d])

    def test_angle_and_length(self):
        cross = self.score([6,4],[14,4])
        self.assertFalse(cross[:, :2].any())
        self.assertAlmostEqual(cross[:,2].mean(), 2)
        self.assertEqual(self.score([10,0],[10,2])[:,0].sum(), 4)

    def test_visibility(self):
        np.testing.assert_allclose(self.score([10,0],[10,8],.079).mean(0), [0,0,640])
        self.assertIsNone(references(np.zeros((512,384,3), np.uint8)))

    def test_two_cuts(self):
        start = [[0,1,2,3]]
        cuts = [dict(step=2, ids=[0,1], newFaces=[[0,4,5,3],[4,1,2,5]]),
                dict(step=2, ids=[1,2], newFaces=[[4,6,7,5],[6,1,2,7]])]
        self.assertEqual(len(rings_at(start, cuts, 2)), 3)
        self.assertEqual(rings_at(start, cuts, 1), [[0,1,2,3]])
