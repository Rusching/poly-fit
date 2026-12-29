"""Exercise six-way timing, face schedules, dense forks and compacted replays."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from energy import Energy
from growth_trials import make_case as growth_case
from reduce import ReduceSimulation
from reduce_trials import make_case, run_case, scheduled, summarize


class ReduceTrialTests(unittest.TestCase):
    """Use actual dense meshes and independent vertex remapping on archived events."""

    def test_schedule_breakpoints_and_inputs(self):
        steps = (0, 20, 21, 22, 24, 30, 119, 120, 200)
        for start, expected in [
            (1, [1, 1, 1, 1, 2, 3, 29, 30, 30]),
            (80, [80, 80, 80, 79, 78, 75, 31, 30, 30]),
            (240, [240, 240, 238, 236, 232, 219, 33, 30, 30]),
        ]:
            self.assertEqual([scheduled(start, t) for t in steps], expected)
        for args in [('portrait', 42), ('invalid', 42), ('bands', -1),
                     ('custom', 42, np.zeros((64, 64, 3)))]:
            with self.assertRaises(ValueError):
                make_case(*args)

    def test_fork_and_failed_attempt_catch_up(self):
        case = make_case('custom', 0, np.zeros((64, 64, 3), np.uint8))
        for _ in range(20):
            case.advance()
        with patch.object(ReduceSimulation, '_ranked', return_value=()):
            failed = case.advance()
        for i in (3, 5):
            self.assertEqual(failed[i]['count'], 240)
            self.assertEqual(failed[i]['failed_rounds'], 1)
            self.assertEqual(failed[i]['events'][0]['winner'], -1)
        for a, b in zip(case.sims[2:4], case.sims[4:]):
            for name in ('points', '_m', '_v'):
                left, right = getattr(a, name), getattr(b, name)
                np.testing.assert_array_equal(left, right)
                self.assertFalse(np.shares_memory(left, right))
            self.assertEqual(a._order_rng.bit_generator.state, b._order_rng.bit_generator.state)
        states = case.advance()
        for i in (3, 5):
            self.assertEqual(states[i]['count'], 236)
            self.assertEqual(states[i]['merge_count'], 4)
            self.assertEqual(len(states[i]['events']), 4)

    def test_unreached_and_uninitialized_budget(self):
        counts = np.full((6, 201), 30)
        counts[-1, :] = 31
        times = np.tile(np.arange(1, 202, dtype=float), (6, 1))
        times[-1] += 210
        times[1] *= 2
        traces = dict(seconds=times, loss=times / 1000.)
        for key in ('vertices', 'left', 'right', 'top', 'bottom', 'dof'):
            traces[key] = np.zeros_like(counts)
        rows = summarize('custom', 0, counts, traces)
        self.assertEqual(rows[1]['budget_step'], 99)
        self.assertEqual(rows[-1]['reached'], 0)
        self.assertEqual(rows[-1]['budget_step'], -1)
        self.assertEqual(rows[-1]['budget_count'], '')
        self.assertEqual(rows[-1]['budget_loss'], '')

    def test_archive_schedule_control_and_replay(self):
        with TemporaryDirectory() as root:
            rows = run_case((None, Path(root), 'bands', 42))
            with np.load(Path(root) / 'bands_42.npz') as archive:
                d = dict(archive)
        self.assertEqual([r['method'] for r in rows], ['R', 'G', 'M1-80', 'M1-240', 'M2-80', 'M2-240'])
        self.assertEqual(d['points'].shape, (6, 201, 482, 2))
        self.assertEqual(d['colors'].shape, (6, 201, 240, 3))
        for key, arr in d.items():
            if key not in ('image', 'faces', 'events'):
                np.testing.assert_array_equal(arr[2:4, :21], arr[4:6, :21])
        total = sum(d[key+'_seconds'] for key in ('init', 'step', 't1', 'grow', 'merge'))
        np.testing.assert_allclose(total, d['seconds'], rtol=1e-12)
        events, faces = [json.loads(d[key].item()) for key in ('events', 'faces')]
        for i, start in enumerate((30, 1, 80, 240, 80, 240)):
            expected = [scheduled(start, step) for step in range(201)]
            np.testing.assert_array_equal(d['counts'][i], expected)
            self.assertEqual(rows[i]['merge_count'], max(0, start-30))
            t = np.flatnonzero(d['seconds'][i] <= d['seconds'][:, -1].min())[-1]
            self.assertEqual(rows[i]['budget_step'], t)
            self.assertEqual(rows[i]['budget_loss'], d['loss'][i, t])
            self.assertEqual(rows[i]['budget_count'], expected[t])
            self.assert_replay(d, i, faces[i], events[i], sorted({20, 21, 30, 120, 200, t}))
        previous = growth_case('bands', 30, 42, 1)
        for k in range(201):
            states = previous.advance() if k else previous.states
            for i, state in enumerate(states[:2]):
                n = state['count']
                self.assertEqual(state['loss'], d['loss'][i, k])
                np.testing.assert_array_equal(state['points'], d['points'][i, k, :2*n+2])
                np.testing.assert_array_equal(state['colors'], d['colors'][i, k, :n])

    def assert_replay(self, data, i, faces, events, checkpoints):
        """Apply events in order and integrate the reconstructed mesh at each checkpoint."""
        j = 0
        for t in checkpoints:
            while j < len(events) and events[j]['step'] <= t:
                e = events[j]
                j += 1
                merge = e.get('kind') == 'merge'
                edit = e['attempts'][e['winner']] if merge else e
                for face, ring in zip(edit['ids'], edit['newFaces']):
                    if face == len(faces):
                        faces.append([])
                    faces[face] = ring
                if merge:
                    self.assertEqual(len(e['before']['colors']), len(faces))
                    self.assertEqual(len(edit['trace']), 1 if i < 4 else 7)
                    faces.pop(edit['src'][1])
                    faces = [[v-sum(x < v for x in edit['uv']) for v in ring] for ring in faces]
            n = len(faces)
            self.assertEqual(n, data['counts'][i, t])
            p = data['points'][i, t]
            self.assertFalse(p[2*n+2:].any() or data['colors'][i, t, n:].any())
            loss, means, _ = Energy(data['image']/255., faces).evaluate(p[:2*n+2])
            self.assertAlmostEqual(loss, data['loss'][i, t], places=13)
            np.testing.assert_allclose(means, data['colors'][i, t, :n], atol=1e-11)
