"""Bundle the static study and optional curated examples into one offline HTML."""
import argparse
from base64 import b64encode
import json
from pathlib import Path

from bench.pages import content, release_assets, study_assets
from featured import ROOT, local_assets


def bundle(output, *, local=False, featured=False):
    """Embed relative assets used by the gallery, downloads and replay controls."""
    if local and featured:
        raise ValueError('Choose one collection to include')
    files = release_assets() if featured else study_assets(ROOT / 'site')
    if local:
        extra = local_assets()
        if not extra:
            raise ValueError('No private collection configured.')
        files.update(extra)
    page = content(files['index.html']).decode()
    script = content(files['app.js']).decode()
    style = content(files['style.css']).decode()
    media = {'.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json',
             '.pf': 'application/octet-stream', '.csv': 'text/csv', '.md': 'text/markdown'}
    assets = {}
    for key, value in files.items():
        suffix = Path(key).suffix
        if suffix not in media or key.startswith('assets/growth-'):
            continue
        encoded = b64encode(content(value)).decode()
        assets[key] = f'data:{media[suffix]};base64,{encoded}'
    page = page.replace('assets/mark.svg', assets['assets/mark.svg'])
    page = page.replace('<link rel="stylesheet" href="style.css">', '<style>'+style+'</style>')
    page = page.replace('<script src="app.js" defer></script>', '')
    boot = '<script>window.offlineAssets='+json.dumps(assets, separators=(',', ':'))+'</script>'
    page = page.replace('</body>', boot+'<script>'+script+'</script></body>')
    output.write_text(page, encoding='utf8')
    print(f'{len(assets)} assets, {output.stat().st_size:,} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    collection = parser.add_mutually_exclusive_group()
    collection.add_argument('--local', action='store_true', help='Include the private local selection')
    collection.add_argument('--featured', action='store_true', help='Include the reviewed public examples')
    args = parser.parse_args()
    bundle(args.output, local=args.local, featured=args.featured)
