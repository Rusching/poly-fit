"""Serve live frames and embed verified topology trajectories for local playback."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np

from pair_export import WEB, encode

ALLOCATION_FIELDS = ('right_count', 'move_seconds', 't1_count', 'move_count', 'move_attempts')


def source(image, faces, steps):
    """Preserve the exact working image and the common initial rings."""
    h, w = image.shape[:2]
    return dict(width=w, height=h, rgb=encode(image.tobytes()), faces=faces, steps=steps)


def frame(states):
    """Keep display geometry compact and all event snapshots at full precision."""
    return [dict(loss=s['loss'], seconds=s['seconds'], attempts=int(s['attempts']),
                 exchange_seconds=s['exchange_seconds'], events=s['events'],
                 **{k: float(s[k]) if k in ('right_count','move_seconds') else int(s[k])
                    for k in ALLOCATION_FIELDS if k in s},
                 data=encode(b''.join(np.asarray(s[k], dtype='<f4').tobytes()
                                      for k in ('points', 'colors')))) for s in states]


def first_frame(case):
    """Send the same schema as an offline run."""
    return dict(**source(case.image, case.initial_faces, case.steps), frames=[frame(case.states)])


def recorded(path):
    """Regroup ordered exchanges by global iteration, including multiple T1s in one step."""
    with np.load(path) as dataset:
        keys = ('loss', 'points', 'colors', 'seconds', 'attempts', 'exchange_seconds')
        if 'right_count' in dataset:
            keys += ALLOCATION_FIELDS
        values = {key: dataset[key] for key in keys}
        steps = values['loss'].shape[1]-1
        data = source(dataset['image'], json.loads(str(dataset['faces'])), steps)
        events = [[[] for _ in range(steps+1)] for _ in range(4)]
        for i, lane in enumerate(json.loads(str(dataset['events']))):
            for e in lane:
                events[i][e['step']].append(e)
        data['frames'] = [frame([dict(events=events[i][k], **{j: a[i, k] for j, a in values.items()})
                                 for i in range(4)]) for k in range(steps+1)]
    return data


def export(directory, target, allocation=False):
    """Inline each independent condition and decompress the selected one on demand."""
    def asset(name):
        return (WEB/name).read_text(encoding='utf-8')

    page = asset('allocation.html' if allocation else 'topology.html')
    for sheet in ('topology.css', 'allocation.css'):
        tag = f'<link rel="stylesheet" href="{sheet}">'
        if tag in page:
            page = page.replace(tag, '<style>'+asset(sheet)+'</style>')
    before, after = page.split('<script type="module" src="topology.js"></script>')
    files = sorted(directory.glob('*.npz'))
    if not files:
        raise ValueError('目录中没有实验结果')
    manifest = []
    with target.open('w', encoding='utf-8') as out:
        out.write(before)
        for i, path in enumerate(files):
            kind, seed, count = path.stem.split('_')
            if kind not in (('portrait', 'bands') if allocation else ('portrait', 'four', 'circle', 'line')):
                raise ValueError('不支持的样本')
            manifest.append(dict(kind=kind, seed=int(seed), count=int(count)))
            run = recorded(path)
            if ('move_count' in run['frames'][0][0]) != allocation:
                raise ValueError('实验类型与 --allocation 选项不匹配')
            payload = json.dumps(run, allow_nan=False, separators=(',', ':')).encode()
            out.write(f'<script type="application/octet-stream" id="run{i}">')
            out.write(encode(gzip.compress(payload, compresslevel=3, mtime=0))+'</script>\n')
        out.write('<script type="application/json" id="manifest">'+json.dumps(manifest)+'</script>')
        out.write('<script type="module">\n')
        for name in ('views.js', 'record.js', 'allocation.js', 'topology.js'):
            for line in asset(name).splitlines():
                if not line.startswith('import '):
                    out.write(line.removeprefix('export ')+'\n')
        out.write('</script>'+after)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('html', type=Path)
    parser.add_argument('--allocation', action='store_true')
    args = parser.parse_args()
    export(args.results, args.html, args.allocation)
