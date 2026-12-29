"""Regression tests for the timing of paired merge-and-recut searches."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from energy import Energy
from growth import GrowthSimulation
from repair_trials import make_case, run_case


class RepairTrialTests(unittest.TestCase):
    """Exercise shared prefixes, real and empty searches, and the complete archive."""

    def test_input_validation(self):
        for args in [('portrait', 30, 0, 1), ('bands', 240, 0, 1), ('bands', 80, 0, True),
                     ('bands', 30, 0, 4), ('custom', 30, 1, 1, np.zeros((8, 8, 3)))]:
            with self.assertRaises(ValueError):
                make_case(*args)

    def test_first_search_follows_split_and_repeats(self):
        cases = [make_case('bands', 80, 42, 1) for _ in range(2)]
        for step in range(1, 27):
            a, b = [case.advance() for case in cases]
            self.assertEqual(a[0]['count'], 1+79*max(step-20, 0)//100)
            if step < 26:
                self.assertEqual(a[0]['seconds'], a[3]['seconds'])
            np.testing.assert_array_equal(a[2]['points'], b[2]['points'])
            self.assertEqual(a[2]['events'], b[2]['events'])
        self.assertEqual([e['kind'] for e in a[2]['events']], ['split', 'repair'])
        self.assertEqual(a[2]['events'][0], a[0]['events'][0])
        self.assertEqual(a[2]['dof'], a[0]['dof'])
        self.assertEqual(a[2]['repair_rounds'], 1)
        self.assertEqual(a[0]['repair_rounds'], 0)
        self.assertEqual(cases[0].sims[0]._order_rng.bit_generator.state,
                         cases[0].sims[1]._order_rng.bit_generator.state)

    def test_empty_search_is_recorded(self):
        case = make_case('bands', 30, 42, 1)
        with patch.object(GrowthSimulation, 'grow', return_value=None):
            for _ in range(26):
                a, _, c, _ = case.advance()
        event, = c['events']
        self.assertEqual(event['attempts'], [])
        self.assertEqual(event['winner'], -1)
        self.assertTrue(event['reason'])
        self.assertEqual(c['repair_rounds'], 1)
        self.assertEqual(c['repair_attempts'], 0)
        np.testing.assert_array_equal(c['points'], a['points'])
        self.assertEqual(c['count'], 1)

    def test_no_gain_keeps_the_original_trajectory(self):
        case = make_case('custom', 30, 0, 1, np.zeros((48, 64, 3), np.uint8))
        for _ in range(27):
            a, _, c, _ = case.advance()
            np.testing.assert_array_equal(a['points'], c['points'])
            self.assertEqual(a['loss'], c['loss'])
            if case.iteration == 26:
                event = c['events'][-1]
                self.assertTrue(event['attempts'])
                self.assertEqual(event['winner'], -1)
        self.assertEqual(c['local_count'] + c['remote_count'], 0)

    def test_archive_timing_and_replay(self):
        with TemporaryDirectory() as root:
            rows = run_case((None, Path(root), 'bands', 30, 42, 8))
            with np.load(Path(root) / 'bands_42_30_8.npz') as archive:
                data = dict(archive)
        self.assertEqual([r['method'] for r in rows], list('ABCD'))
        self.assertEqual(data['events'].dtype.kind, 'S')
        self.assertEqual(data['points'].dtype, np.float64)
        self.assertEqual(data['colors'].dtype, np.float64)
        for key, array in data.items():
            if key in ('events', 'faces', 'image'):
                continue
            np.testing.assert_array_equal(array[::2, :121], array[1::2, :121])
            np.testing.assert_array_equal(array[0, :26], array[2, :26])
        total = sum(data[k+'_seconds'] for k in ('init', 'step', 'grow', 't1', 'repair'))
        np.testing.assert_allclose(total, data['seconds'], rtol=1e-12)
        early = [26, 39, 52, 65, 78, 91, 104, 117]
        late = list(range(130, 201, 10))
        events = json.loads(data['events'].item())
        faces = json.loads(data['faces'].item())
        for i, expected in enumerate(([], late, early, early+late)):
            rounds = [e for e in events[i] if e.get('kind') == 'repair']
            self.assertEqual([e['step'] for e in rounds], expected)
            row = rows[i]
            self.assertEqual(row['repair_rounds'], len(expected))
            self.assertEqual(row['repair_attempts'], sum(len(e['attempts']) for e in rounds))
            self.assertEqual(row['local_count'] + row['remote_count'],
                             sum(e['winner'] >= 0 for e in rounds))
            targets = 8+22*(np.arange(201).clip(20, 120)-20)//100
            np.testing.assert_array_equal(data['counts'][i], targets)
            t = np.flatnonzero(data['seconds'][i] <= data['seconds'][:, -1].min())[-1]
            self.assertEqual(t, row['budget_step'])
            self.assertEqual(data['loss'][i, t], row['budget_loss'])
            self.assertEqual(data['counts'][i, t], row['budget_count'])
            self.assert_replay(data, i, faces[i], events[i])

    def assert_replay(self, data, side, rings, events):
        """Rebuild only the committed edits and measure each completed repair step."""
        def check_frame(t):
            n = len(rings)
            model = Energy(data['image']/255., rings)
            loss, means, _ = model.evaluate(data['points'][side, t, :2*n+2])
            self.assertAlmostEqual(loss, data['loss'][side, t], places=13)
            np.testing.assert_allclose(means, data['colors'][side, t, :n], atol=1e-11)

        for k, event in enumerate(events):
            t = event['step']
            repair = event.get('kind') == 'repair'
            if repair:
                self.assertTrue(k+1 == len(events) or events[k+1]['step'] > t)
                if event['winner'] < 0:
                    check_frame(t)
                    continue
                event = event['attempts'][event['winner']]
            for j, old, new in zip(event['ids'], event['oldFaces'], event['newFaces']):
                if j == len(rings):
                    rings.append([])
                self.assertEqual(rings[j], old)
                rings[j] = new
            if repair:
                check_frame(t)
        check_frame(200)
