"""Check synchronized repair sessions, archived branches and trial exports over HTTP."""
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import numpy as np

from growth_view import recorded
from repair_trials import run_case
from repair_view import trials
from server import LabServer
from tests import test_topology_api


class RepairApiTests(unittest.TestCase):
    """Distinguish formal frames from the complete list of proposed corrections."""

    post = test_topology_api.TopologyApiTests.post

    @classmethod
    def setUpClass(cls):
        cls.server = LabServer()
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.worker.join()
        cls.server.server_close()

    def advance(self, run, n):
        """Cross schedule boundaries in batches of four or fewer steps per request."""
        while n:
            steps = min(n, 4)
            batch = self.post('repair/advance', id=run['id'], steps=steps)['frames']
            self.assertEqual(len(batch), steps)
            run['frames'].extend(batch)
            n -= steps

    def test_live_archive_and_repair_prefix(self):
        """The compact prefix sends A and C, then switches to all four branches."""
        live = self.post('repair/start', kind='bands', count=30, start=1, seed=42)
        self.advance(live, 3)
        self.advance(live, 197)
        self.post('repair/advance', 400, id=live.pop('id'), steps=1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'bands_42_30_1.npz'
            run_case((None, path.parent, 'bands', 30, 42, 1))
            offline = recorded(path, prefix=(0, 2))
            with np.load(path) as archive:
                losses, counts = archive['loss'], archive['counts']
                points, colors = archive['points'], archive['colors']
        self.assertEqual(len(live['frames']), 201)
        rounds = []
        for step, row in enumerate(live['frames']):
            branches = (0, 2) if step <= 120 else (0, 1, 2, 3)
            self.assertEqual(len(row), len(branches))
            for i, (branch, state) in enumerate(zip(branches, row)):
                self.assertEqual(state['loss'], losses[branch, step])
                n = state['count']
                self.assertEqual(n, counts[branch, step])
                wire = np.frombuffer(base64.b64decode(state['data']), dtype='<f4')
                geometry = np.concatenate((points[branch, step, :2*n+2].ravel(),
                                           colors[branch, step, :n].ravel()))
                np.testing.assert_array_equal(wire, geometry.astype('<f4'))
                self.assertGreaterEqual(state.pop('seconds'), 0)
                self.assertGreaterEqual(offline['frames'][step][i].pop('seconds'), 0)
                for event in state['events']:
                    if event.get('kind') == 'repair':
                        rounds.append((step, branch))
                        self.assertIs(event, state['events'][-1])
        expected = [(t, 2) for t in range(26, 118, 13)]
        expected += [(t, i) for t in range(130, 201, 10) for i in (1, 3)]
        self.assertEqual(rounds, expected)
        self.assertEqual(live, offline)
        rows = list(trials(offline, {}))
        self.assertEqual({r['method'] for r in rows}, {'CD', 'B', 'D'})
        self.assertEqual(len({(r['method'], r['step']) for r in rows}), 24)
        self.assertTrue(any(r.get('selected') for r in rows))
        for r in rows:
            if 'candidate' not in r:
                continue
            best = min(r['new'+str(i)] for i in range(7))
            old = min(r['old'+str(i)] for i in range(7))
            self.assertEqual(r['selected'], int(r['candidate'] == r['winner']))
            self.assertEqual(r['margin'], old - best)
            self.assertAlmostEqual(r['net'], r['split_gain']-r['merge_cost'], places=14)
            if r['selected']:
                self.assertEqual(best, r['after'])
                self.assertGreater(r['margin'], 1e-12)

    def test_rejected_trials_on_uploaded_image(self):
        """An uninformative image records alternatives without changing the mesh."""
        rgb = base64.b64encode(bytes(48*32*3)).decode()
        run = self.post('repair/start', kind='custom', width=48, height=32, rgb=rgb,
                        count=30, start=1, seed=42)
        self.assertEqual(run['rgb'], rgb)
        self.assertIsNone(run['refs'])
        self.advance(run, 26)
        ab, cd = run['frames'][26]
        self.assertEqual(ab['data'], cd['data'])
        self.assertEqual(ab['events'], [])
        repair, = cd['events']
        self.assertEqual(repair['winner'], -1)
        self.assertTrue(repair['reason'])
        rows = list(trials(run, {}))
        self.assertEqual(len(rows), 3)
        for row, attempt in zip(rows, repair['attempts']):
            self.assertEqual(row['method'], 'CD')
            self.assertEqual(row['selected'], 0)
            self.assertEqual(row['before'], row['after'])
            for i in range(7):
                self.assertEqual(row['old'+str(i)], attempt['oldTrace'][i]['loss'])
                self.assertEqual(row['new'+str(i)], attempt['newTrace'][i]['loss'])

    def test_no_eligible_edge_is_still_logged(self):
        run = self.post('repair/start', kind='bands', count=30, start=1, seed=0)
        with patch('repair.RepairSimulation.grow', return_value=None):
            self.advance(run, 26)
        row, = trials(run, {})
        self.assertEqual((row['step'], row['faces'], row['winner']), (26, 1, -1))
        self.assertNotIn('candidate', row)
        self.assertEqual(row['before'], row['after'])
        self.assertTrue(row['reason'])

    def test_growth_and_repair_sessions_cannot_be_swapped(self):
        request = dict(kind='bands', start=8, count=80, seed=42)
        for change in (dict(start=2), dict(start=4), dict(count=240), dict(start=True)):
            self.post('repair/start', 400, **{**request, **change})
        old = self.post('growth/start', **request)
        new = self.post('repair/start', **request)
        self.assertEqual([len(f) for f in old['faces']], [80, 8, 80, 8])
        self.assertEqual([len(f) for f in new['faces']], [8, 8, 8, 8])
        self.post('growth/advance', 400, id=new['id'], steps=1)
        self.post('repair/advance', 400, id=old['id'], steps=1)
        self.post('repair/advance', 400, id=new['id'], steps=5)
        self.advance(new, 1)
        first, = self.post('growth/advance', id=old['id'], steps=1)['frames']
        self.assertEqual(first[1]['data'], new['frames'][1][0]['data'])
        self.post('close', id=new['id'])
        self.post('repair/advance', 400, id=new['id'], steps=1)
