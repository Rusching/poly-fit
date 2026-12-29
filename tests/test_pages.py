"""Verify the public build and isolation from the local gallery."""
import gzip
import json
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

from bench import pages, portable
import featured


class PagesTests(unittest.TestCase):
    """Use only standard library dependencies, including on a fresh clone."""

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def test_hosted_tree_is_complete_and_isolated(self):
        """A nearby private override must not affect any published bytes."""
        for tree in ('site', 'examples/featured'):
            shutil.copytree(featured.ROOT / tree, self.root / tree)
        local = self.root / '.build/featured'
        local.mkdir(parents=True)
        (local / 'selection.json').write_text('invalid private content', encoding='utf-8')
        for relative in ('site/data/notes.json', 'site/gallery/extra.png',
                         'examples/featured/gallery/demo-unlisted.png'):
            (self.root / relative).write_bytes(b'private')
        out = self.root / 'output'
        out.mkdir()
        count = pages.build(out, self.root)
        files = {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()}
        self.assertEqual(count, len(files))
        expected = set(pages.study_assets(self.root / 'site'))
        for key in featured.REVIEWED:
            expected.update((f'gallery/{key}.png', f'data/{key}.pf', f'data/{key}-edits.pf'))
        self.assertEqual(files, expected)
        self.assertIn('src="gallery/demo-red.png"', (out / 'index.html').read_text(encoding='utf-8'))
        catalog = json.loads((out / 'data/catalog.json').read_bytes())
        original = json.loads((self.root / 'site/data/catalog.json').read_bytes())
        self.assertEqual({k: catalog[k] for k in original}, original)
        self.assertEqual(catalog['featured'], list(featured.REVIEWED))
        self.assertEqual(len(catalog['examples']) + len(catalog['items']), 24)
        self.assertFalse(any(item['lines'] for item in catalog['examples']))
        for path in pages.study_assets(self.root / 'site'):
            if path not in ('index.html', 'data/catalog.json'):
                self.assertEqual((out / path).read_bytes(), (self.root / 'site' / path).read_bytes())

    def test_unsafe_output_is_rejected_before_copy(self):
        source = self.root / 'site'
        source.mkdir()
        note = source / 'important.txt'
        note.write_bytes(b'keep')
        for target in (self.root, source, note, source / 'nested',
                       self.root / 'examples/out', self.root / '.git/tmp'):
            with self.subTest(target=target), self.assertRaises(ValueError):
                pages.build(target, self.root)
        self.assertEqual(note.read_bytes(), b'keep')
        with self.assertRaises(ValueError):
            portable.bundle(self.root / 'demo.html', local=True, featured=True)

    def test_public_selection_and_local_priority(self):
        private = self.root / '.build/featured'
        with patch.object(featured, 'LOCATION', private):
            fallback = featured.preview_assets()
            self.assertEqual(json.loads(fallback['data/catalog.json'])['featured'],
                             list(featured.REVIEWED))
            private.mkdir(parents=True)
            data = self.root / 'site/data'
            data.mkdir(parents=True)
            (data / 'catalog.json').write_bytes(b'{"items":[{"id":"test"}]}')
            (private / 'selection.json').write_bytes(b'[{"id":"test"}]')
            self.assertEqual(json.loads(featured.preview_assets()['data/catalog.json'])['featured'],
                             ['test'])
            with self.assertRaises(ValueError):
                featured.public_assets(private)

    def test_png_metadata_and_damage_are_rejected(self):
        image = (featured.PUBLIC / 'gallery/demo-red.png').read_bytes()
        pages.check_png(image, 512, 512)
        chunk = b'tEXtComment\x00local'
        extra = struct.pack('>I', len(chunk)-4) + chunk + struct.pack('>I', zlib.crc32(chunk))
        for data in (image[:-1], image + b'junk', image[:33] + extra + image[33:]):
            with self.assertRaises(ValueError):
                pages.check_png(data, 512, 512)

    def test_truncated_replay_and_events_are_rejected(self):
        item = json.loads((featured.PUBLIC / 'data/demo-red.json').read_bytes())
        files = featured.public_assets()
        for path, key in [('data/demo-red.pf', 'G'), ('data/demo-red-edits.pf', 'M2-240')]:
            payload = json.loads(gzip.decompress(files[path].read_bytes()))
            payload[key].pop()
            shortened = gzip.compress(json.dumps(payload).encode('utf-8'), compresslevel=1)
            with self.assertRaises(ValueError):
                pages.check_paths(item, {**files, path: shortened})
