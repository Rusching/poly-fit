"""Verify live lossless frames and step-internal merge and shadow accounting."""
import base64
import threading
import unittest

import numpy as np

from reduce_view import differences, merged
from server import LabServer
from tests import test_topology_api


class ReduceApiTests(unittest.TestCase):
    """Compare independent patch reconstruction and returned HTTP frame data."""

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

    def test_multiple_merges(self):
        run = self.post('reduce/start', kind='bands', seed=42)
        self.assertIsNone(run['refs'])
        self.assertEqual(list(map(len, run['faces'])), [30, 1, 80, 240, 80, 240])
        for n in [4]*5+[1]:
            rows = self.post('reduce/advance', id=run['id'], steps=n)['frames']
            run['frames'].extend(rows)
        for i in (3, 5):
            faces = run['faces'][i]
            for row in run['frames'][:21]:
                for event in row[i]['events']:
                    for j, ring in zip(event['ids'], event['newFaces']):
                        faces[j] = ring
            end = run['frames'][-1][i]
            self.assertEqual(end['count'], 238)
            first, second = end['events']
            for event, following in [(first, second), (second, None)]:
                best = event['attempts'][event['winner']]
                faces, p, c = merged(faces, event['before'], best, best['best'])
                if following:
                    np.testing.assert_allclose(p, following['before']['points'], atol=1e-12)
                    np.testing.assert_allclose(c, following['before']['colors'], atol=1e-12)
            data = np.frombuffer(base64.b64decode(end['data']), dtype='<f8')
            np.testing.assert_allclose(data, np.r_[p.ravel(), c.ravel()], atol=1e-12)

    def test_session_and_reference_isolation(self):
        rgb = base64.b64encode(bytes(50*60*3)).decode()
        run = self.post('reduce/start', kind='portrait', seed=2, width=50, height=60, rgb=rgb)
        self.assertIsNone(run['refs'])
        self.post('growth/advance', 400, id=run['id'], steps=1)
        self.post('reduce/advance', 400, id=run['id'], steps=5)
        self.post('reduce/start', 400, kind='bands', seed=True)
        self.post('reduce/start', 400, kind='custom', seed=3)

    def test_same_total_can_hide_lost_and_gained_hits(self):
        prior = np.array([True, True, False, False])
        result = np.array([False, True, True, False])
        self.assertEqual(differences(prior, result), dict(held=1, lost=1, gained=1, hits=2))
