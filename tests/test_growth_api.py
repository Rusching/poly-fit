"""Verify live growing meshes, forked paths and archived playback over HTTP."""
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

import numpy as np

from growth_trials import run_case
from growth_view import event_rows, recorded
from server import LabServer
from tests import test_topology_api


class GrowthApiTests(unittest.TestCase):
    """Check the public wire format against independent full-precision runs."""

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

    def test_live_fork_and_archive_precision(self):
        """Cross the shared-path boundary inside a batch and compare every frame."""
        live = self.post('growth/start', kind='bands', count=30, start=1, seed=42)
        sid = live.pop('id')
        self.assertEqual(live['steps'], 200)
        for steps in [3] + [4]*49 + [1]:
            batch = self.post('growth/advance', id=sid, steps=steps)['frames']
            self.assertEqual(len(batch), steps)
            live['frames'].extend(batch)
        self.post('growth/advance', 400, id=sid, steps=1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'bands_42_30_1.npz'
            run_case((None, path.parent, 'bands', 30, 42, 1))
            offline = recorded(path)
            with np.load(path) as archive:
                points, colors = archive['points'], archive['colors']
                losses, counts = archive['loss'], archive['counts']
        self.assertEqual(len(live['frames']), 201)
        for step, row in enumerate(live['frames']):
            self.assertEqual(len(row), 2 if step <= 120 else 4)
            for i, state in enumerate(row):
                n = state['count']
                self.assertEqual(n, counts[i, step])
                self.assertEqual(state['loss'], losses[i, step])
                packed = np.frombuffer(base64.b64decode(state['data']), dtype='<f4')
                expected = np.concatenate((points[i, step, :2*n+2].ravel(),
                                           colors[i, step, :n].ravel()))
                np.testing.assert_array_equal(packed, expected.astype('<f4'))
                self.assertGreaterEqual(state.pop('seconds'), 0)
                self.assertGreaterEqual(offline['frames'][step][i].pop('seconds'), 0)
        self.assertEqual(live, offline)

    def test_multiple_splits_are_logged_once_in_order(self):
        """An event row reports its own intermediate count, even within one step."""
        rgb = base64.b64encode(bytes(48*36*3)).decode()
        run = self.post('growth/start', kind='custom', count=240, start=1, seed=3,
                        width=48, height=36, rgb=rgb)
        self.assertIsNone(run['refs'])
        self.assertEqual(run['rgb'], rgb)
        self.assertEqual([len(faces) for faces in run['faces']], [240, 1, 240, 1])
        for steps in (4, 4, 4, 4, 4, 3):
            run['frames'].extend(self.post('growth/advance', id=run['id'], steps=steps)['frames'])
        rows = [r for r in event_rows(run, {}) if r['event'] == 'split']
        self.assertEqual([r['count'] for r in rows], list(range(2, 9)))
        self.assertEqual([r['step'] for r in rows], [21, 21, 22, 22, 23, 23, 23])
        self.assertEqual([r['order'] for r in rows], [1, 2, 1, 2, 1, 2, 3])
        for row in rows:
            self.assertEqual(row['lane'], 'G1+G2')
            self.assertTrue(row['neutral'])
            cut = run['frames'][row['step']][1]['events'][row['order']-1]
            self.assertEqual(row['chosen'], cut['chosen'])
            self.assertEqual(row['candidates'], len(cut['candidates']))
            self.assertEqual(row['after'], cut['newTrace'][cut['best']]['loss'])

    def test_input_ranges_and_unrelated_portrait(self):
        """A different raster of the portrait's exact dimensions has no references."""
        request = dict(kind='bands', count=30, start=8, seed=42)
        for invalid in (dict(count=31), dict(start=3), dict(start=True), dict(start=0),
                        dict(kind='circle'), dict(kind='custom', width=64, height=24, rgb='')):
            with self.subTest(fields=invalid):
                self.post('growth/start', 400, **{**request, **invalid})
        rgb = base64.b64encode(bytes(384*512*3)).decode()
        run = self.post('growth/start', kind='portrait', width=384, height=512,
                        rgb=rgb, count=30, start=8, seed=42)
        self.assertIsNone(run['refs'])
        self.assertEqual([s['count'] for s in run['frames'][0]], [30, 8])

    def test_session_isolation_and_close(self):
        sid = self.post('growth/start', kind='bands', count=30, start=1, seed=0)['id']
        for mode, kind in [('topology', 'circle'), ('allocation', 'bands')]:
            prior = self.post(mode+'/start', kind=kind, count=30, steps=1, seed=0)['id']
            self.post('growth/advance', 400, id=prior, steps=1)
            self.post(mode+'/advance', 400, id=sid, steps=1)
            frame, = self.post(mode+'/advance', id=prior, steps=1)['frames']
            self.assertEqual(len(frame), 4)
        self.post('growth/advance', 400, id=sid, steps=5)
        frame, = self.post('growth/advance', id=sid, steps=1)['frames']
        self.assertEqual(len(frame), 2)
        self.post('close', id=sid)
        self.post('growth/advance', 400, id=sid, steps=1)
