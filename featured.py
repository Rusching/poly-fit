"""Resolve only the files selected for the public or private gallery."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
LOCATION = ROOT / '.build' / 'featured'
PUBLIC = ROOT / 'examples' / 'featured'
REVIEWED = tuple('demo-' + name for name in
                 'red noir pink stairs fuji lemon b1 b2 salt zion neon kit'.split())
MODES = ('R', 'G', 'G80', 'G240', 'R80', 'R240', 'M2-240')


def asset(root, relative):
    """Keep each selected asset within its own collection."""
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f'Incomplete gallery file {relative}')
    return path


def local_assets(root=LOCATION):
    """Merge a selection into the study without exposing extra fields or files."""
    root = root.resolve()
    if not (root / 'selection.json').is_file():
        return {}
    selection = asset(root, 'selection.json')
    site = root.parent.parent / 'site'
    catalog = json.loads(asset(site, 'data/catalog.json').read_bytes())
    existing = {item['id'] for item in catalog['items']}
    chosen = []
    assets = {}
    for row in json.loads(selection.read_text(encoding='utf-8-sig')):
        key = row['id']
        if key in chosen:
            raise ValueError('Every featured item must have a distinct ID.')
        chosen.append(key)
        if key in existing:
            continue
        if not re.fullmatch('demo-[a-z0-9]+', key):
            raise ValueError('Expected a demo ID.')
        for relative in (f'gallery/{key}.png', f'data/{key}.pf', f'data/{key}-edits.pf'):
            assets[relative] = asset(root, relative)
        info = json.loads(asset(root, f'data/{key}.json').read_bytes())
        if info['id'] != key or set(info['final']) != set(MODES):
            raise ValueError(f'Incomplete results for {key}')
        item = {field: info[field] for field in ('id', 'width', 'height', 'final')}
        item.update(title=row['title'], category=row['category'], lines=[])
        catalog.setdefault('examples', []).append(item)
    if not chosen:
        return {}
    catalog['featured'] = chosen
    assets['data/catalog.json'] = json.dumps(catalog, allow_nan=False, separators=(',', ':')).encode()
    return assets


def public_assets(root=PUBLIC):
    """Use only the reviewed collection, regardless of any private preview."""
    if root.resolve() != root.absolute():
        raise ValueError('Public collection cannot redirect to another directory')
    assets = local_assets(root)
    if not assets or json.loads(assets['data/catalog.json'])['featured'] != list(REVIEWED):
        raise ValueError('Expected the complete reviewed gallery in publication order')
    return assets


def preview_assets():
    """A local override is optional on clean installations."""
    return local_assets(LOCATION) or public_assets(PUBLIC)
