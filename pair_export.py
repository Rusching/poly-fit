"""Package paired trajectories into a local, standalone comparison page."""
import argparse
import base64
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from trials import SIZES

WEB = Path(__file__).with_name('web')


def encode(data):
    return base64.b64encode(data).decode('ascii')


def packed(path):
    """XOR adjacent frames so unchanged cells compress to zeroes losslessly."""
    with np.load(path) as dataset:
        points, colors, loss = (dataset[k] for k in ('points', 'colors', 'loss'))
        if not (np.array_equal(points[0, 0], points[1, 0]) and
                np.array_equal(colors[0, 0], colors[1, 0]) and loss[0, 0] == loss[1, 0]):
            raise ValueError(f'首帧不同 {path}')
        sides, length, vertices, _ = points.shape
        matrix = np.concatenate([a.reshape(sides, length, -1) for a in (points, colors)], axis=2)
        words = matrix.astype('<f4', copy=False).view('<u4')
        words[:, 1:] = words[:, 1:] ^ words[:, :-1]
        raw = loss.astype('<f8').tobytes() + words.tobytes()
        return dict(v=vertices, faces=json.loads(str(dataset['faces'])), steps=length-1,
                    data=encode(gzip.compress(raw, compresslevel=4, mtime=0)))


def export(directory, target):
    """Inline the assets and defer each compressed payload until selection."""
    def source(name):
        return (WEB/name).read_text(encoding='utf-8')
    with (directory/'summary.csv').open(encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    pairs = {(r['case'], r['seed'], r['count']) for r in rows}
    if len(pairs) != 40 or len(rows) != 80:
        raise ValueError('需要 A、B 两项完整的 40 对实验')
    images = {k:dict(width=w, height=h, rgb=encode((directory/f'{k}.rgb').read_bytes()))
              for k,(h,w) in SIZES.items()}
    page = source('pair.html').replace('<link rel="stylesheet" href="pair.css">',
                                      '<style>'+source('pair.css')+'</style>')
    before, after = page.split('<script type="module" src="pair.js"></script>')
    with target.open('w', encoding='utf-8') as out:
        out.write(before)
        manifest = json.dumps(dict(rows=rows, images=images), separators=(',', ':'))
        out.write('<script type="application/json" id="manifest">'+manifest.replace('<', r'\u003c')+'</script>')
        for key in sorted(pairs):
            name = '_'.join(key)
            payload = packed(directory/(name+'.npz'))
            out.write(f'<script type="application/json" id="run_{name}">')
            out.write(json.dumps(payload,separators=(',', ':'))+'</script>')
        out.write('<script type="module">\n')
        for asset in ('views.js','record.js','pair.js'):
            for line in source(asset).splitlines():
                if not line.startswith('import '):
                    out.write(line.removeprefix('export ')+'\n')
        out.write('</script>'+after)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('html', type=Path)
    args = parser.parse_args()
    export(args.results, args.html)
