"""Validate the growth schedule, shared prefix and full-precision archive."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np

from energy import Energy
from growth import GrowthSimulation
from growth_trials import make_case, run_case


class GrowthTrialTests(unittest.TestCase):
    """Check measurements with explicit schedules and independent mesh reconstruction."""

    def test_inputs_and_single_rectangle(self):
        for start in (1, 2, 4, 8):
            case = make_case('bands', 30, 42, start)
            self.assertEqual([len(r) for r in case.initial_faces], [30, start, 30, start])
            self.assertEqual([s['count'] for s in case.states], [30, start, 30, start])
            if start == 1:
                self.assertEqual(case.states[1]['dof'], 0)
                self.assertEqual(case.states[1]['vertices'], 4)
        for args in [('other', 30, 0, 1), ('bands', 8, 0, 1), ('bands', 30, 0, True),
                     ('portrait', 30, 0, 1), ('custom', 30, 0, 1, np.zeros((4, 4, 3)))]:
            with self.assertRaises(ValueError):
                make_case(*args)

    def test_multiple_cuts_and_reproducibility(self):
        image = np.zeros((36, 48, 3), np.uint8)
        a, b = [make_case('custom', 240, 3, 1, image) for _ in range(2)]
        for step in range(1, 24):
            first, other = a.advance()[1], b.advance()[1]
            for key in ('points', 'loss', 'colors', 'events'):
                np.testing.assert_equal(first[key], other[key])
            self.assertEqual(first['count'], 1 if step <= 20 else [3, 5, 8][step-21])
            self.assertEqual(first['neutral_count'], first['count']-1)
        cuts = first['events']
        self.assertEqual([e['ids'][1] for e in cuts], [5, 6, 7])
        self.assertEqual([e['uv'] for e in cuts], [[12, 13], [14, 15], [16, 17]])

    def test_fork_preserves_adam_and_rng(self):
        case = make_case('bands', 30, 1, 8)
        for step in range(1, 131):
            states = case.advance()
            for a, b in zip(states[:2], states[2:]):
                if step <= 120:
                    self.assertEqual(a['seconds'], b['seconds'])
                    self.assertEqual(a['events'], b['events'])
                if step < 130:
                    np.testing.assert_array_equal(a['points'], b['points'])
                    self.assertEqual(a['loss'], b['loss'])
            if step == 121:
                for a, b in zip(case.sims[:2], case.sims[2:]):
                    for key in ('_t', '_m', '_v'):
                        x, y = getattr(a, key), getattr(b, key)
                        np.testing.assert_array_equal(x, y)
                        self.assertFalse(np.shares_memory(x, y))
                    self.assertGreater(np.max(a._t), 100)
        for state in states[:2]:
            self.assertEqual(state['move_seconds'], 0.)
        for state in states[2:]:
            self.assertGreater(state['move_seconds'], 0.)

    def test_failed_cut_can_catch_up(self):
        case = make_case('bands', 30, 42, 1)
        for _ in range(23):
            case.advance()
        with patch.object(GrowthSimulation, 'grow', return_value=None) as grow:
            self.assertEqual(case.advance()[1]['count'], 1)
            grow.assert_called_once()
        state = case.advance()[1]
        self.assertEqual(state['failed_rounds'], 1)
        self.assertEqual(state['count'], 2)

    def test_missed_target_retains_actual_counts(self):
        with TemporaryDirectory() as root, patch.object(GrowthSimulation, 'grow', return_value=None):
            rows = run_case((None, Path(root), 'bands', 30, 42, 1))
            self.assertEqual([r['reached'] for r in rows], [1, 0, 1, 0])
            for row in rows[1::2]:
                self.assertEqual(row['faces120'], 1)
                self.assertEqual(row['faces'], 1)
                self.assertEqual(row['failed_rounds'], 97)

    def test_full_archive_and_replay(self):
        with TemporaryDirectory() as root:
            path = Path(root) / 'bands_42_30_1.npz'
            rows = run_case((None, path.parent, 'bands', 30, 42, 1))
            with ZipFile(path) as z:
                self.assertTrue(all(item.compress_type == ZIP_DEFLATED for item in z.infolist()))
            with np.load(path) as archive:
                d = dict(archive)
        self.assertEqual([r['method'] for r in rows], ['R1', 'G1', 'R2', 'G2'])
        self.assertEqual(d['events'].dtype.kind, 'S')
        self.assertEqual(d['points'].dtype, np.float64)
        self.assertEqual(d['colors'].dtype, np.float64)
        self.assertEqual(d['counts'].shape, (4, 201))
        events = json.loads(d['events'].item())
        rings = json.loads(d['faces'].item())
        for i, row in enumerate(rows):
            target = np.arange(201).clip(20, 120)-20
            expected = 1 + target*29//100 if i % 2 else np.full(201, 30)
            np.testing.assert_array_equal(d['counts'][i], expected)
            np.testing.assert_array_equal(d['vertices'][i], expected*2+2)
            t = np.flatnonzero(d['seconds'][i] <= d['seconds'][:, -1].min())[-1]
            self.assertEqual(row['budget_step'], t)
            self.assertEqual(row['budget_loss'], d['loss'][i, t])
            self.assertEqual(row['budget_count'], expected[t])
            self.assertEqual(row['loss120'], d['loss'][i, 120])
            self.assertEqual(row['loss'], d['loss'][i, 200])
            offset = 0
            for step, n in enumerate(expected):
                p, c = d['points'][i, step], d['colors'][i, step]
                self.assertFalse(p[2*n+2:].any() or c[n:].any())
                p = p[:2*n+2]
                walls = np.hstack((p == 0, p == 256))
                self.assertEqual((walls.sum(axis=1) == 2).sum(), 4)
                self.assertEqual(d['dof'][i, step], p.size-walls.sum())
                for name, hits in zip(('left', 'top', 'right', 'bottom'), walls.T):
                    self.assertEqual(d[name][i, step], hits.sum()-2)
                last_loss, last_kind = None, 't1'
                while offset < len(events[i]) and events[i][offset]['step'] == step:
                    event = events[i][offset]
                    offset += 1
                    kind = event.get('kind', 't1')
                    if kind == 't1':
                        self.assertEqual(last_kind, 't1')
                    if kind == 'move':
                        self.assertGreaterEqual(step, 130)
                        self.assertGreaterEqual(i, 2)
                        self.assertEqual(last_kind, 't1')
                    if last_loss is not None:
                        self.assertEqual(event['before']['loss'], last_loss)
                    last_loss = event['newTrace'][event['best']]['loss']
                    self.assertLessEqual(last_loss, event['before']['loss']+1e-12)
                    last_kind = kind
                    for j, old, new in zip(event['ids'], event['oldFaces'], event['newFaces']):
                        if j == len(rings[i]):
                            rings[i].append([])
                        self.assertEqual(rings[i][j], old)
                        rings[i][j] = new
                if last_loss is not None:
                    self.assertEqual(last_loss, d['loss'][i, step])
                if step in (0, 120, 200, t):
                    loss, means, _ = Energy(d['image']/255., rings[i]).evaluate(p)
                    self.assertAlmostEqual(loss, d['loss'][i, step], places=13)
                    np.testing.assert_allclose(means, c[:n], atol=1e-12)
            self.assertEqual(offset, len(events[i]))
