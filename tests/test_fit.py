"""Check public exports and parity with the independent six-lane experiment."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

import numpy as np
from PIL import Image

import polyfit
from reduce_trials import make_case


class FitTests(unittest.TestCase):
    def setUp(self):
        self.image = np.random.default_rng(8).integers(256, size=(30, 48, 3), dtype=np.uint8)

    def test_exports(self):
        with TemporaryDirectory() as root:
            result = polyfit.fit(self.image, 6, steps=12)
            self.assertEqual(len(result.frames), 13)
            self.assertEqual(len(result.frames[0]['f']), 1)
            out = Path(root) / 'out'
            result.save(out.with_suffix('.svg'))
            self.assertEqual(len(ElementTree.parse(out.with_suffix('.svg')).getroot()), 6)
            result.save(out.with_suffix('.png'))
            with Image.open(out.with_suffix('.png')) as png:
                self.assertEqual(png.size, (48, 30))
            result.export_replay(out.with_suffix('.html'))
            self.assertNotIn('/*DATA*/', out.with_suffix('.html').read_text(encoding='utf-8'))

    def test_original_six_lane_prefix(self):
        case = make_case('custom', 3, self.image)
        for _ in range(24):
            case.advance()
        for method, start, index in [('random',30,0), ('growth',1,1), ('reduction',80,4)]:
            sim = polyfit.Session(self.image, 30, method, start, seed=3)
            for _ in range(24):
                frame = sim.advance()
            np.testing.assert_array_equal(frame['p'], case.states[index]['points'])
            self.assertAlmostEqual(frame['loss'], case.states[index]['loss'], places=13)

    def test_reduction(self):
        end = polyfit.fit(self.image, 4, 'reduction', 10, steps=12, merge='M1')
        self.assertEqual(len(end.faces), 4)
        self.assertEqual(len(end.frames[7]['f']), 4)

    def test_invalid_combinations(self):
        for kwargs in [dict(polygons=1),dict(steps=1),dict(method='growth',initial_polygons=30),
                       dict(method='reduction',initial_polygons=29),dict(seed=-1)]:
            with self.assertRaises(ValueError):
                polyfit.fit(self.image, **kwargs)
        with self.assertRaises(ValueError):
            polyfit.fit(self.image.astype(float))
