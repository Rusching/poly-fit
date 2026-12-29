"""End-to-end checks against a real ephemeral loopback listener."""
import base64
import http.client
import json
import threading
import unittest

import numpy as np

from server import LabServer


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = LabServer()
        cls.worker = threading.Thread(target=cls.lab.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.lab.shutdown()
        cls.lab.server_close()
        cls.worker.join()

    def request(self, endpoint, body=None, status=200, **headers):
        """Send one command with a genuine HTTP request and check its status."""
        conn = http.client.HTTPConnection(self.lab.host, timeout=15)
        if body is not None:
            headers.setdefault('Content-Type', 'application/json')
            conn.request('POST', '/api/'+endpoint, json.dumps(body), headers)
        else:
            conn.request('GET', '/'+endpoint, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        self.assertEqual(response.status, status, raw[:300])
        conn.close()
        return json.loads(raw) if body is not None else raw

    def settings(self):
        """A vertical luminance jump inside a 40×40 square."""
        image = np.zeros((40,40,3), dtype=np.uint8)
        image[:, 24:] = 255
        return dict(width=40, height=40, rgb=base64.b64encode(image).decode(),
                    count=12, seed=3, optimizer='adam', lr=0.4)

    def test_live(self):
        start = self.request('start', self.settings())
        sid = start['id']
        self.addCleanup(self.request, 'close', dict(id=sid))
        points = np.array(start['frame']['points'])
        i = int(np.nonzero(((points > 0) & (points < 40)).all(1))[0][0])
        x,y = points[i]
        self.request('action', dict(id=sid,action='move',index=i,x=0,y=0),400)
        moved = self.request('action', dict(id=sid,action='move',index=i,x=x+.001,y=y))
        self.assertEqual(moved['frames'][0]['iteration'],0)
        self.assertEqual(moved['frames'][0]['event'],'move')
        self.request('action',dict(id=sid,action='pin',index=i))
        batch = self.request('action',dict(id=sid,action='step',steps=10,compact=True))['frames']
        self.assertEqual([f['iteration'] for f in batch],list(range(1,11)))
        self.assertLess(batch[-1]['loss'],start['frame']['loss'])
        for f in batch:
            self.assertEqual(f['pins'],[i])
            packed=np.frombuffer(base64.b64decode(f['data']),dtype='<f8')
            self.assertEqual(len(packed),len(points)*6+36)
            self.assertEqual(list(packed[2*i:2*i+2]),[x+.001,y])
        self.request('close',dict(id=sid))
        self.request('action',dict(id=sid,action='step',steps=1),400)

    def test_matched_start(self):
        """Both branches must start identically and be independent."""
        body = self.settings()
        group, local = [self.request('start', {**body, 'strategy': k}) for k in ('group', 'local')]
        for run in group, local:
            self.addCleanup(self.request, 'close', dict(id=run['id']))
        self.assertEqual(group['faces'], local['faces'])
        self.assertEqual(group['frame'], local['frame'])
        self.assertNotEqual(group['id'], local['id'])
        for run in group, local:
            result = self.request('action', dict(id=run['id'], action='step', steps=10))
            self.assertEqual(result['frames'][-1]['iteration'], 10)

    def test_invalid_config(self):
        for change in [dict(rgb='*'),dict(count=1001),dict(count=True),dict(width=0),
                       dict(seed=-1),dict(optimizer='other'),dict(lr=float('inf')),dict(strategy='unknown')]:
            with self.subTest(change=change):
                self.request('start',{**self.settings(),**change},400)

    def test_loopback_and_files(self):
        self.request('start',self.settings(),403,Origin='https://example.org')
        self.request('start',self.settings(),400,**{'Content-Type':'text/plain'})
        self.request('server.py',status=404)
        self.request('../.git/config',status=404)
        self.request('',status=403,Host='external.invalid')
