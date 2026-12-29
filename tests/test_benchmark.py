"""Checks for experimental sampling, replay fidelity, weighting and cache identity."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from bench import benchmark as ab
from energy import _edges


class BenchmarkTest(unittest.TestCase):
    """Use known reference segments and short real trajectories."""

    def test_visible_segment(self):
        points = np.asarray([[0, 0], [5, 0], [10, 0], [0, 10], [5, 10], [10, 10]], float)
        edges = _edges([[0, 1, 4, 3], [1, 2, 5, 4]])
        colors = np.asarray([[0., 0., 0.], [1., 1., 1.]])
        line = ab.reference([[[7, 0], [7, 5], [7, 10]]])
        self.assertEqual(len(line[0]), 10)
        self.assertEqual(ab.coverage(line, points, colors, edges), 1)
        self.assertEqual(ab.coverage(line, points, colors*.079, edges), 0)
        far = ab.reference([[[7.01, 0], [7.01, 10]]])
        self.assertEqual(ab.coverage(far, points, colors, edges), 0)
        tilted = ab.reference([[[4, 0], [6, 2]]])
        self.assertEqual(ab.coverage(tilted, points, colors, edges), 0)
        with self.assertRaises(ValueError):
            ab.reference([[[4, 1], [4, 1]]])

    def test_replay_shared_prefix(self):
        image = np.random.default_rng(42).integers(0, 255, (64, 48, 3), np.uint8)
        with patch.object(ab.growth, 'STEPS', 21):
            paths, checks, replay = ab.solve(image, 42, 30)
        self.assertEqual(paths['M1-240'][:21], paths['M2-240'][:21])
        self.assertEqual(len(replay['M2-240']), 22)
        self.assertEqual(len(replay['M2-240'][20]['f']), 240)
        self.assertEqual(len(replay['M2-240'][21]['f']), 238)
        for name, frames in replay.items():
            p, c, f, _ = checks[name, 21]
            self.assertEqual(frames[-1]['f'], f)
            np.testing.assert_array_equal(frames[-1]['p'], p)
            np.testing.assert_allclose(np.array(frames[-1]['c'])/255, c, atol=.5/255)

    def test_checkpoint_identity(self):
        with TemporaryDirectory() as tmp, patch.object(ab, 'ROOT', Path(tmp)):
            cache = Path(tmp)
            folder = cache / 'site' / 'gallery'
            folder.mkdir(parents=True)
            Image.new('RGB', (16, 12), 'white').save(folder / 'sample.png')
            item = dict(id='sample', lines=[[[0, 8], [8, 8]]])
            with patch.object(ab, 'solve', return_value=({}, {}, {})), \
                 patch.object(ab, 'measure', return_value=[]):
                self.assertFalse(ab.execute(item, 42, cache, 'v1')[1])
                self.assertTrue(ab.execute(item, 42, cache, 'v1')[1])
                self.assertFalse(ab.execute(item, 42, cache, 'v2')[1])
                item['lines'][0][0][0] = 1
                self.assertFalse(ab.execute(item, 42, cache, 'v2')[1])
                (cache / 'sample.json').write_text('unusable')
                self.assertFalse(ab.execute(item, 42, cache, 'v2')[1])

    def test_equal_image_weights(self):
        rows = [dict(id=name, target=30, method='G', reached=ok, loss=k, coverage=.25, seconds=1)
                for name, ok, k in [('a', 1, 1), ('a', 1, 3), ('b', 1, 4), ('b', 0, 8)]]
        result, = ab.aggregates(rows)
        self.assertEqual(result['loss'], 3)
        self.assertEqual(result['loss_sd'], .5)
        self.assertEqual(result['images'], 2)
        self.assertEqual(result['failures'], 1)

    @unittest.skipUnless((ab.ROOT / 'site/data/results.csv').is_file(), 'Run A and B first')
    def test_published_measurements(self):
        with (ab.ROOT / 'site/data/results.csv').open(encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
        manifest = json.loads((ab.ROOT / 'corpus/manifest.json').read_text(encoding='utf-8'))
        by_key = {(r['id'], int(r['seed']), int(r['target']), r['method']): r for r in rows}
        self.assertEqual(len(by_key), 600)
        self.assertEqual(len(rows), len(by_key))
        for item in manifest:
            for seed in ab.SEEDS:
                for n in ab.TARGETS:
                    methods = ab.reduction.METHODS if n == 30 else ('R', 'G')
                    group = [by_key[item['id'], seed, n, method] for method in methods]
                    deadline = min(float(r['seconds']) for r in group)
                    for row in group:
                        self.assertEqual(float(row['budget']), deadline)
                        self.assertEqual(int(row['reached']),
                                         int(row['faces120']) == n == int(row['faces']))
                        self.assertTrue(0 <= float(row['coverage']) <= 1)
                        self.assertLessEqual(float(row['seconds120']), float(row['seconds']))
                        self.assertTrue(np.isfinite(float(row['loss'])))
