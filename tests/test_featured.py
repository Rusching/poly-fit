"""Test the optional local gallery with an isolated, synthetic site."""
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from featured import local_assets
from server import LabServer


class FeaturedTests(unittest.TestCase):
    """Keep both the public catalog and every private input inside one temporary tree."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name) / 'site'
        self.root = Path(tmp.name) / '.build' / 'featured'
        self.catalog = self.site / 'data' / 'catalog.json'
        self.selection = self.root / 'selection.json'
        for folder in (self.catalog.parent, self.site / 'gallery',
                       self.root / 'data', self.root / 'gallery'):
            folder.mkdir(parents=True)
        self.base = dict(items=[dict(id='study', lines=[[[0, 1], [1, 1]]])], summary=[42])
        self.catalog.write_text(json.dumps(self.base), encoding='utf-8')
        (self.site / 'gallery/study.png').write_bytes(b'study')
        redirect = patch('server.SITE', self.site.resolve())
        redirect.start()
        self.addCleanup(redirect.stop)

    def select(self, *keys):
        """Simulate a local selection containing fields that must stay private."""
        rows = [dict(id=k, title=k.upper(), category='test', source='private-input') for k in keys]
        self.selection.write_text(json.dumps(rows), encoding='utf-8-sig')

    def demo(self, key):
        """Use sentinel bytes to distinguish image, replay and event responses."""
        for name in (f'gallery/{key}.png', f'data/{key}.pf', f'data/{key}-edits.pf'):
            (self.root / name).write_bytes(name.encode())
        final = {mode: {} for mode in ('R', 'G', 'G80', 'G240', 'R80', 'R240', 'M2-240')}
        info = dict(id=key, width=3, height=3, final=final, source='private-output')
        (self.root / f'data/{key}.json').write_text(json.dumps(info), encoding='utf-8')

    def serve(self, assets=None):
        """Bind a real ephemeral loopback listener with only the supplied assets."""
        lab = LabServer(featured=assets)
        self.addCleanup(lab.server_close)
        self.assertEqual(lab.server_address[0], '127.0.0.1')
        self.host = lab.host
        thread = threading.Thread(target=lab.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(lab.shutdown)

    def get(self, path, status=200, **headers):
        """Return the body only after checking the HTTP status and cache policy."""
        conn = http.client.HTTPConnection(self.host, timeout=5)
        try:
            conn.request('GET', path, headers=headers)
            response = conn.getresponse()
            self.assertEqual(response.status, status, path)
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            return response.read()
        finally:
            conn.close()

    def test_absent_and_empty_selection(self):
        self.assertEqual(local_assets(self.root), {})
        self.select()
        self.assertEqual(local_assets(self.root), {})

    def test_without_opt_in_uses_only_public_files(self):
        self.demo('demo-a')
        self.select('demo-a')
        self.serve()
        self.assertEqual(self.get('/site/data/catalog.json'), self.catalog.read_bytes())
        self.assertEqual(self.get('/site/gallery/study.png'), b'study')
        self.get('/site/gallery/demo-a.png', 404)

    def test_order_reuse_and_catalog_isolation(self):
        self.demo('demo-a')
        self.demo('demo-b')
        self.select('demo-b', 'study', 'demo-a')
        assets = local_assets(self.root)
        catalog = json.loads(assets['data/catalog.json'])
        self.assertEqual(catalog['featured'], ['demo-b', 'study', 'demo-a'])
        self.assertEqual([e['id'] for e in catalog['examples']], ['demo-b', 'demo-a'])
        self.assertEqual(catalog['items'], self.base['items'])
        self.assertEqual(catalog['summary'], self.base['summary'])
        self.assertNotIn('gallery/study.png', assets)
        self.assertNotIn(b'private-', assets['data/catalog.json'])
        for item in catalog['examples']:
            self.assertEqual(item['lines'], [])
            self.assertEqual(item['title'], item['id'].upper())
            self.assertEqual(item['category'], 'test')
        self.assertEqual(json.loads(self.catalog.read_bytes()), self.base)

    def test_invalid_and_duplicate_ids(self):
        self.demo('demo-a')
        self.demo('notdemo')
        self.demo('demo-X')
        for keys in [('study', 'study'), ('demo-a', 'demo-a'), ('notdemo',),
                     ('demo-../x',), ('demo-X',), ('demo-',)]:
            with self.subTest(keys=keys):
                self.select(*keys)
                with self.assertRaises(ValueError):
                    local_assets(self.root)

    def test_partial_collection_fails_closed(self):
        self.select('demo-a')
        for name in ('gallery/demo-a.png', 'data/demo-a.pf', 'data/demo-a-edits.pf',
                     'data/demo-a.json'):
            with self.subTest(name=name):
                self.demo('demo-a')
                (self.root / name).unlink()
                with self.assertRaises((ValueError, FileNotFoundError)):
                    local_assets(self.root)

    def test_invalid_endpoint_metadata(self):
        self.select('demo-a')
        path = self.root / 'data/demo-a.json'
        for field in ('id', 'final'):
            with self.subTest(field=field):
                self.demo('demo-a')
                info = json.loads(path.read_bytes())
                if field == 'id':
                    info['id'] = 'demo-b'
                else:
                    del info['final']['G80']
                path.write_text(json.dumps(info), encoding='utf-8')
                with self.assertRaises(ValueError):
                    local_assets(self.root)

    def test_loopback_allowlist(self):
        self.demo('demo-a')
        self.demo('demo-b')
        self.select('demo-a', 'study')
        assets = local_assets(self.root)
        paths = {'gallery/demo-a.png', 'data/demo-a.pf', 'data/demo-a-edits.pf'}
        self.assertEqual(set(assets), paths | {'data/catalog.json'})
        self.serve(assets)
        self.assertEqual(self.get('/site/data/catalog.json'), assets['data/catalog.json'])
        self.assertEqual(self.get('/site/gallery/study.png'), b'study')
        for name in paths:
            self.assertEqual(self.get('/site/' + name + '?v=1'), name.encode())
        for path in ('/site/selection.json', '/site/data/demo-a.json', '/site/gallery/demo-b.png',
                     '/site/data/demo-b.pf', '/site/data/demo-b-edits.pf', '/gallery/demo-a.png',
                     '/site/../.build/featured/selection.json', '/site/%2e%2e/.build/featured/selection.json'):
            with self.subTest(path=path):
                self.get(path, 404)
        self.get('/site/gallery/demo-a.png', 403, Host='unrelated.invalid')
