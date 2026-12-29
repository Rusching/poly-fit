"""Build a self-contained, subpath-safe static site with the reviewed examples."""
import argparse
import gzip
import json
import math
from pathlib import Path
import struct
import zlib

from featured import ROOT, asset, public_assets

STUDY = 'collins hopper chelsea raccoon arch pavilion rainier cathedral dahlia espresso sail fox'.split()
FIXTURES = 'slant junction offset island cells-10 cells-30'.split()
SHELL = ('index.html', 'style.css', 'app.js', 'assets/mark.svg',
         'assets/growth-G.png', 'assets/growth-G80.png', 'assets/growth-G240.png')
DATA = ('data/catalog.json', 'data/results.csv', 'data/recovery.json',
        'data/recovery.csv', 'data/SOURCES.md')


def study_assets(site):
    """Enumerate the known static files, never recursively copy a working tree."""
    names = [*SHELL, *DATA]
    for key in STUDY:
        names.extend((f'gallery/{key}.png', f'data/{key}.pf', f'data/{key}-edits.pf'))
    names += [f'gallery/synthetic/{key}.png' for key in FIXTURES]
    return {name: asset(site, name) for name in names}


def content(value):
    """Read a file or return the merged catalog already held in memory."""
    return value if isinstance(value, bytes) else value.read_bytes()


def check_png(data, width, height):
    """Allow only plain, non-interlaced working RGB pixels in published demos."""
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or max(width, height) != 512 or min(width, height) < 2:
        raise ValueError('Expected a working PNG with 512 px long side')
    offset = 8
    pixels = bytearray()
    while offset + 12 <= len(data):
        size, tag = struct.unpack_from('>I4s', data, offset)
        end = offset + size + 12
        if end > len(data) or zlib.crc32(data[offset+4:end-4]) != int.from_bytes(data[end-4:end], 'big'):
            raise ValueError('Damaged PNG chunk')
        body = data[offset+8:end-4]
        if offset == 8:
            if tag != b'IHDR' or body != struct.pack('>II5B', width, height, 8, 2, 0, 0, 0):
                raise ValueError('Unexpected image dimensions or encoding')
        elif tag == b'IDAT':
            pixels.extend(body)
        elif tag == b'IEND' and not size and end == len(data):
            if len(zlib.decompress(pixels)) != height*(1+3*width):
                raise ValueError('Incorrect PNG pixel stream size')
            return
        else:
            raise ValueError('Unexpected PNG metadata or trailing bytes')
        offset = end
    raise ValueError('Truncated PNG')


def check_mesh(frame, n):
    """Validate the recorded count and basic shape of a shared planar mesh."""
    if (len(frame['f']) != n or len(frame['c']) != n or len(frame['p']) != 2*n+2
            or not math.isfinite(frame['loss'])):
        raise ValueError(f'Expected a valid {n}-face state')


def check_paths(item, files):
    """Check every frame against the schedule and each endpoint against the catalog."""
    key = item['id']
    for method, end in item['final'].items():
        count = {'R80': 80, 'G80': 80, 'R240': 240, 'G240': 240}.get(method, 30)
        check_mesh(end, count)
    paths = json.loads(gzip.decompress(content(files[f'data/{key}.pf'])))
    if set(paths) != {'R', 'G', 'M2-240'}:
        raise ValueError(f'Missing replay path for {key}')
    for method, frames in paths.items():
        if len(frames) != 201 or frames[-1] != item['final'][method]:
            raise ValueError(f'Incomplete or inconsistent replay for {key} / {method}')
        for step, state in enumerate(frames):
            elapsed = max(0, min(step-20, 100))
            count = {'R': 30, 'G': 1 + 29*elapsed//100, 'M2-240': 240 - 210*elapsed//100}
            check_mesh(state, count[method])
    edits = json.loads(gzip.decompress(content(files[f'data/{key}-edits.pf'])))
    if set(edits) != {'G', 'M2-240'} or len(edits['G']) != 29 or len(edits['M2-240']) != 210:
        raise ValueError(f'Incomplete operation record for {key}')
    for method, events in edits.items():
        start, direction = (1, 1) if method == 'G' else (240, -1)
        for index, event in enumerate(events):
            check_mesh(event['before'], start + direction*index)
            check_mesh(event['after'], start + direction*(index+1))
            if not 21 <= event['step'] <= 120:
                raise ValueError(f'Invalid operation time for {key}')


def release_assets(root=ROOT):
    """Compose exactly the frozen study and public demos, ignoring private caches."""
    site = root / 'site'
    files = study_assets(site)
    files.update(public_assets(root / 'examples' / 'featured'))
    catalog = json.loads(files['data/catalog.json'])
    examples = catalog['examples']
    if ([item['id'] for item in catalog['items']] != STUDY or
            [item['id'] for item in examples] != catalog['featured']):
        raise ValueError('Inconsistent gallery')
    fixtures = json.loads(content(files['data/recovery.json']))
    if [item['id'] for item in fixtures] != FIXTURES:
        raise ValueError('Inconsistent fixture set')
    for item in examples:
        check_png(content(files["gallery/" + item['id'] + ".png"]), item['width'], item['height'])
    for item in [*catalog['items'], *examples]:
        check_paths(item, files)
    return files


def build(output, root=ROOT):
    """Validate before writing, and never reuse a populated destination."""
    output = Path(output)
    target = output.resolve()
    if (output.is_symlink() or target == root or
            any(target.is_relative_to(root / name) for name in ('site', 'examples', '.git', 'corpus')) or
            (target.exists() and (not target.is_dir() or any(target.iterdir())))):
        raise ValueError('Choose a fresh output folder outside the source assets')
    files = release_assets(root)
    target.mkdir(parents=True, exist_ok=True)
    for relative, value in files.items():
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content(value)
        if relative == 'index.html':
            data = data.replace(b'id="heroPhoto"', b'id="heroPhoto" src="gallery/demo-red.png"', 1)
        with path.open('xb') as dest:
            dest.write(data)
    return len(files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(f'{build(args.output)} public files in {args.output}')
