"""Package measured, anonymous experiment results for static hosting."""
import argparse
import csv
import gzip
import json
from pathlib import Path

from PIL import Image
from bench.benchmark import ROOT, aggregates
from polyfit import Result


def compact(data):
    """Preserve full solver precision, including pre-edit and final positions."""
    return json.dumps(data, allow_nan=False, separators=(',', ':')).encode()


def package(cache, draft=False):
    """Publish individual gzip streams on demand and a compact gallery index."""
    site = ROOT / 'site'
    data = site / 'data'
    manifest = json.loads((ROOT/'corpus/manifest.json').read_text(encoding='utf-8'))
    items = []
    for meta in manifest:
        name = meta['id']
        with Image.open(site / 'gallery' / f'{name}.png') as source:
            w,h = source.size
        path = cache / f'{name}.json'
        if draft and not path.exists():
            continue
        raw = json.loads(path.read_bytes())
        routes = {key: raw[key] for key in ('R','G','M2-240')}
        for key, frames in routes.items():
            assert len(frames) == 201 and all(len(f['f']) == 30 for f in frames[120:]), (name,key)
        (data / f'{name}.pf').write_bytes(gzip.compress(compact(routes), compresslevel=6,mtime=0))
        items.append(dict(**meta,width=w,height=h,final={key:value[-1] for key,value in raw.items()}))
    (data/'SOURCES.md').write_bytes((ROOT/'corpus/SOURCES.md').read_bytes())
    results = []
    if not draft:
        assert len(items) == 12
        with (data / 'results.csv').open(encoding='utf-8-sig',newline='') as source:
            for row in csv.DictReader(source):
                for key in ('loss','coverage','seconds','target','reached'):
                    row[key] = float(row[key])
                row['target'] = int(row['target'])
                results.append(row)
        assert len(results)==600 and len({(r['id'],r['target'],r['method'],r['seed']) for r in results}) == 600
        for item in items:
            rows = [r for r in results if r['id']==item['id']]
            assert len(rows) == 50
            item['summary'] = list(aggregates(rows))
            for row in rows:
                if int(row['seed'])==42:
                    k = row['method'] + (str(row['target']) if row['target']!=30 else '')
                    assert abs(item['final'][k]['loss'] - row['loss']) < 1e-12
    (data/'catalog.json').write_bytes(compact(dict(items=items,summary=list(aggregates(results)))))
    print(f"{len(items)} subjects, {len(results)} measurements, {len(items)*3*201} replay frames")
    if items:
        item = items[0]
        for key in ('G','G80','G240'):
            Result((item['height'],item['width']), [item['final'][key]]).save(site / 'assets' / f'growth-{key}.png')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=Path,default=ROOT/'.build/ab')
    parser.add_argument('--draft',action='store_true')
    args=parser.parse_args()
    package(args.cache,args.draft)
