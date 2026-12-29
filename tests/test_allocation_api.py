"""Exercise allocation playback and route isolation over loopback HTTP."""
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import numpy as np

from allocation_trials import run_case
from server import LabServer
from tests import test_topology_api
from topology_view import recorded


class AllocationApiTests(unittest.TestCase):
    """Check the extended frame schema without changing existing topology sessions."""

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

    def test_live_matches_archive_with_mixed_events(self):
        """Only wall times may change when regrouping events across batch boundaries."""
        live = self.post('allocation/start', kind='bands', count=30, seed=42, steps=30)
        sid = live.pop('id')
        for steps in (4, 4, 4, 4, 4, 4, 4, 2):
            batch = self.post('allocation/advance', id=sid, steps=steps)['frames']
            self.assertEqual(len(batch), steps)
            live['frames'].extend(batch)
        with TemporaryDirectory() as folder:
            run_case((None, Path(folder), 'bands', 30, 42, 30))
            path = Path(folder) / 'bands_42_30.npz'
            offline = recorded(path)
            with np.load(path) as archive:
                counts = [[s['right_count'] for s in row] for row in live['frames']]
                np.testing.assert_array_equal(counts, archive['right_count'].T)
        mixed = False
        for step, row in enumerate(live['frames']):
            events = row[3]['events']
            if len(events) > 1 and events[-1].get('kind') == 'move':
                mixed = True
                self.assertTrue(all(e['step'] == step for e in events))
                self.assertTrue(all(e.get('kind') != 'move' for e in events[:-1]))
                last = events[-2]
                self.assertEqual(last['newTrace'][last['best']]['loss'], events[-1]['before']['loss'])
        self.assertTrue(mixed)
        for run in (live, offline):
            for row in run['frames']:
                for lane in row:
                    exchange = lane.pop('exchange_seconds')
                    self.assertGreaterEqual(lane.pop('seconds'), exchange)
                    self.assertGreaterEqual(exchange, lane.pop('move_seconds'))
        self.assertEqual(live, offline)

    def test_uploaded_source_and_original_topology_schema(self):
        """Both pages must use the exact same RGB samples and control initial state."""
        rgb = base64.b64encode(bytes(range(256)) * 9).decode()
        params = dict(kind='custom', width=32, height=24, rgb=rgb, count=12, seed=1, steps=1)
        self.post('allocation/start', 400, **{**params, 'rgb': rgb[:-4]})
        old = self.post('topology/start', **params)
        new = self.post('allocation/start', **params)
        self.assertEqual((new['rgb'], new['width'], new['height']), (rgb, 32, 24))
        self.assertEqual(new['faces'], old['faces'])
        fields = {'move_seconds', 'right_count', 'move_count', 'move_attempts', 't1_count'}
        baseline = old['frames'][0][0]
        self.assertTrue(fields.isdisjoint(baseline))
        for lane in new['frames'][0]:
            self.assertEqual(set(lane), set(baseline) | fields)
            self.assertEqual({k: lane[k] for k in baseline}, baseline)
            self.assertTrue(0 < lane['right_count'] < params['count'])
            self.assertTrue(all(lane[k] == 0 for k in fields - {'right_count'}))

    def test_crossed_routes_do_not_consume_steps(self):
        params = dict(count=12, seed=0, steps=1)
        self.post('allocation/start', 400, kind='circle', **params)
        self.post('topology/start', 400, kind='bands', **params)
        old = self.post('topology/start', kind='circle', **params)['id']
        new = self.post('allocation/start', kind='bands', **params)['id']
        self.post('topology/advance', 400, id=new, steps=1)
        self.post('allocation/advance', 400, id=old, steps=1)
        self.post('allocation/advance', 400, id=new, steps=2)
        self.post('topology/advance', id=old, steps=1)
        self.post('allocation/advance', id=new, steps=1)
        self.post('allocation/advance', 400, id=new, steps=1)

    def test_failed_batch_expires_only_its_own_session(self):
        """A partial batch cannot be resumed from a hidden intermediate state."""
        params = dict(kind='bands', count=12, seed=1, steps=4)
        first, other = [self.post('allocation/start', **params)['id'] for _ in range(2)]
        case = self.server.sessions[first][0]
        advance = case.advance

        def fail_second_step():
            if case.iteration == 1:
                raise ValueError('injected failure')
            return advance()

        with patch.object(case, 'advance', fail_second_step):
            failed = self.post('allocation/advance', 400, id=first, steps=2)
        self.assertEqual(failed, {'error': 'injected failure'})
        self.post('allocation/advance', 400, id=first, steps=1)
        self.post('allocation/advance', id=other, steps=4)
