"""Exercise the topology wire format against an actual loopback server."""
import base64
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

import numpy as np

from server import LabServer
from topology_trials import run_case
from topology_view import recorded


class TopologyApiTests(unittest.TestCase):
    """Check synchronized runs, endpoint isolation and reproducible playback."""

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

    def post(self, route, status=200, **params):
        """Use JSON over HTTP so type coercion and serialization are exercised."""
        conn = http.client.HTTPConnection(self.server.host, timeout=20)
        try:
            conn.request('POST', '/api/'+route, json.dumps(params),
                         {'Content-Type': 'application/json'})
            response = conn.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, status, str(body)[:120])
            if status == 200 and 'id' in body:
                self.addCleanup(self.post, 'close', id=body['id'])
            if status != 200:
                self.assertTrue(body['error'])
            return body
        finally:
            conn.close()

    def test_custom_source_and_common_start(self):
        raw = np.arange(32*24*3, dtype=np.uint8).tobytes()
        rgb = base64.b64encode(raw).decode()
        run = self.post('topology/start', kind='custom', width=32, height=24,
                        rgb=rgb, count=8, seed=0, steps=1)
        self.assertEqual(base64.b64decode(run['rgb']), raw)
        self.assertEqual((run['width'], run['height'], len(run['faces'])), (32, 24, 8))
        self.assertEqual(len(run['frames']), 1)
        lanes = run['frames'][0]
        self.assertEqual(len(lanes), 4)
        self.assertTrue(all(s == lanes[0] for s in lanes))
        self.assertEqual((lanes[0]['attempts'], lanes[0]['events']), (0, []))
        n = len(set(i for ring in run['faces'] for i in ring))
        packed = np.frombuffer(base64.b64decode(lanes[0]['data']), dtype='<f4')
        self.assertEqual(packed.size, 2*n + 8*3)
        self.assertTrue(np.isfinite(packed).all())

    def test_four_regions_tenth_step(self):
        run = self.post('topology/start', kind='four', count=4, seed=42, steps=10)
        history = run['frames']
        for steps in (4, 4, 2):
            batch = self.post('topology/advance', id=run['id'], steps=steps)['frames']
            self.assertEqual(len(batch), steps)
            history.extend(batch)
        self.assertFalse(any(s['events'] for row in history[:-1] for s in row))
        a, b, c, d = history[10]
        self.assertEqual(a['data'], b['data'])
        self.assertEqual(a['events'], b['events'])
        self.assertEqual(a['attempts'], 0)
        for lane, length in ((c, 1), (d, 7)):
            event, = lane['events']
            self.assertEqual(event['step'], 10)
            self.assertEqual(event['before']['loss'], a['loss'])
            self.assertEqual(len(event['oldTrace']), length)
            self.assertEqual(len(event['newTrace']), length)
            self.assertEqual(event['newTrace'][event['best']]['loss'], lane['loss'])
            self.assertLess(lane['loss'], min(x['loss'] for x in event['oldTrace']) - 1e-12)
            self.assertEqual(event['oldFaces'], [run['faces'][i] for i in event['ids']])

    def test_limits_and_batch_atomicity(self):
        valid = dict(kind='line', count=10, seed=42, steps=5)
        for invalid in (dict(seed=-1), dict(kind='four'), dict(count=3), dict(count=501),
                        dict(steps=501), dict(steps=False), dict(kind='bad'),
                        dict(kind='custom', width=513, height=10, rgb='')):
            with self.subTest(fields=invalid):
                self.post('topology/start', 400, **{**valid, **invalid})
        sid = self.post('topology/start', **valid)['id']
        for steps in (0, 5, True):
            self.post('topology/advance', 400, id=sid, steps=steps)
        self.post('topology/advance', id=sid, steps=4)
        self.post('topology/advance', 400, id=sid, steps=2)
        self.post('topology/advance', id=sid, steps=1)
        self.post('topology/advance', 400, id=sid, steps=1)

    def test_session_isolation_and_close(self):
        single = self.post('start', count=8, seed=0, optimizer='adam', lr=.65,
                           width=16, height=16, rgb=base64.b64encode(bytes(768)).decode())
        multi = self.post('topology/start', kind='circle', count=12, seed=0, steps=1)
        self.post('topology/advance', 400, id=single['id'], steps=1)
        self.post('action', 400, id=multi['id'], action='step', steps=1)
        self.post('topology/advance', id=multi['id'], steps=1)
        self.post('close', id=multi['id'])
        self.post('topology/advance', 400, id=multi['id'], steps=1)
        step = self.post('action', id=single['id'], action='step', steps=1)
        self.assertEqual(step['frames'][0]['iteration'], 1)

    def test_recorded_matches_live(self):
        """Only elapsed times may differ between two independent runs."""
        live = self.post('topology/start', kind='circle', count=30, seed=42, steps=20)
        sid = live.pop('id')
        for _ in range(5):
            live['frames'].extend(self.post('topology/advance', id=sid, steps=4)['frames'])
        with TemporaryDirectory() as folder:
            run_case((None, Path(folder), 'circle', 30, 42, 20))
            offline = recorded(Path(folder) / 'circle_42_30.npz')
        for run in (live, offline):
            self.assertTrue(any(len(s['events']) > 1 for row in run['frames'] for s in row))
            for row in run['frames']:
                for lane in row:
                    self.assertGreaterEqual(lane.pop('seconds'), lane.pop('exchange_seconds'))
        self.assertEqual(offline, live)
