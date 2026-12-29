"""Verify every exported seam and the ordering of edits within global steps."""
import gzip
import json
import unittest

import numpy as np

from bench.events import ROOT, edit, encode, mesh, verify
from growth import GrowthSimulation
from reduce import ReduceSimulation


def seam_degree(frame, seam):
    """Count both directions of the highlighted edge on the displayed mesh."""
    points = frame['p']
    return sum([points[a], points[b]] in (seam, seam[::-1]) for ring in frame['f']
               for a, b in zip(ring, ring[1:] + ring[:1]))


class EditTests(unittest.TestCase):
    """Exercise a real solver transaction and all generated static views."""

    def test_original_drift(self):
        image = np.random.default_rng(0).random((64, 64, 3))
        sim = GrowthSimulation(image, 1, 42, 'adam', .65)
        first = mesh(sim)
        verify(sim, dict(first, seconds=5.))
        result = edit(sim, 42, True)
        self.assertEqual(result['before'], first)
        self.assertEqual(seam_degree(result['after'], result['seam']), 2)
        with self.assertRaisesRegex(ValueError, 'diverged'):
            verify(sim, first)

    def test_ordered_merges(self):
        image = np.random.default_rng(0).random((64, 64, 3))
        sim = ReduceSimulation(image, 20, 42, 'adam', .65)
        sim.step()
        pair = [edit(sim, 42, False), edit(sim, 42, False)]
        self.assertEqual(pair[0]['after'], pair[1]['before'])
        binary = encode(pair)
        self.assertEqual(binary[4:8], bytes(4))
        self.assertEqual(json.loads(gzip.decompress(binary)), pair)

    @unittest.skipUnless(any((ROOT / 'site/data').glob('*-edits.pf')), 'Build edits first')
    def test_all_records(self):
        corpus = json.loads((ROOT / 'corpus/manifest.json').read_text(encoding='utf-8'))
        for item in corpus:
            path = ROOT / 'site/data' / (item['id'] + '-edits.pf')
            data = json.loads(gzip.decompress(path.read_bytes()))
            for key, growing in [('G', True), ('M2-240', False)]:
                edits = data[key]
                self.assertEqual(len(edits), 29 if growing else 210)
                previous = None
                for event in edits:
                    before, after = event['before'], event['after']
                    self.assertEqual(len(after['f']) - len(before['f']), 1 if growing else -1)
                    if previous:
                        self.assertGreaterEqual(event['step'], previous['step'])
                        if event['step'] == previous['step']:
                            self.assertEqual(previous['after'], before)
                    host = after if growing else before
                    self.assertEqual(seam_degree(host, event['seam']), 2)
                    self.assertTrue(1 <= len(event['trials']) <= 3)
                    for trace in event['trials']:
                        self.assertEqual(len(trace), 7)
                    choice = event['trials'][event['winner']]
                    self.assertAlmostEqual(choice[event['best']], after['loss'], places=12)
                    self.assertAlmostEqual(min(choice), after['loss'], places=12)
                    previous = event
