"""Pack live or archived variable-size meshes and the real per-cut trials."""
import argparse
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from pair_export import WEB, encode
from shadows import references, report
from topology_view import source


def frame(states):
    """Store one copy per distinct path before the refinement fork."""
    return [dict(count=int(s['count']), loss=s['loss'], seconds=s['seconds'],
                 events=s['events'], dof=int(s['dof']),
                 data=encode(b''.join(np.asarray(s[k], dtype='<f4').tobytes()
                                     for k in ('points', 'colors')))) for s in states]


def first_frame(case):
    """Attach annotations only to display data, after constructing the experiment."""
    return dict(**source(case.image, case.initial_faces, case.steps),
                refs=references(case.image) if case.kind == 'portrait' else None,
                frames=[frame(case.states[:2])])


def recorded(path, prefix=(0, 1)):
    """Discard padding and group events by step without changing their order."""
    with np.load(path) as data:
        image = data['image']
        steps = data['loss'].shape[1]-1
        out = source(image, json.loads(data['faces'].item()), steps)
        out['refs'] = references(image) if path.name.startswith('portrait_') else None
        values = {k: data[k] for k in ('counts','loss','seconds','points','colors','dof')}
        buckets = [[[] for _ in range(steps+1)] for _ in range(4)]
        for i, lane in enumerate(json.loads(data['events'].item())):
            for event in lane:
                buckets[i][event['step']].append(event)
    out['frames'] = []
    for t in range(steps+1):
        states = []
        for i in (prefix if t <= 120 else range(4)):
            n = values['counts'][i,t]
            states.append(dict(count=n, events=buckets[i][t], points=values['points'][i,t,:2*n+2],
                               colors=values['colors'][i,t,:n],
                               **{k:values[k][i,t] for k in ('loss','seconds','dof')}))
        out['frames'].append(frame(states))
    return out


def event_rows(run, condition):
    """Count each shared cut once and label subsequent fixed-size edits separately."""
    for t, row in enumerate(run['frames']):
        for method, snap in zip(('R1','G1','R2','G2'), row):
            for order, event in enumerate(snap['events'], 1):
                kind = event.get('kind','t1')
                ids = event['ids']
                chosen = event['newTrace'][event['best']]
                yield dict(**condition, lane=method if t>120 else method[0]+'1+'+method[0]+'2',
                           step=t, order=order, event=kind, affected=' '.join(map(str,ids)),
                           parent=ids[0] if kind=='split' else ids[4] if kind=='move' else '',
                           child=ids[1] if kind in ('split','move') else '',
                           count=ids[1]+1 if kind=='split' else snap['count']-sum(
                               e.get('kind')=='split' for e in snap['events'][order:]),
                           candidates=len(event.get('candidates', [])), chosen=event.get('chosen',''),
                           trial=event['best'], neutral=event.get('neutral',''),
                           before=event['before']['loss'], after=chosen['loss'],
                           gain=event['before']['loss']-chosen['loss'],
                           x1=chosen['xy'][0][0], y1=chosen['xy'][0][1],
                           x2=chosen['xy'][1][0], y2=chosen['xy'][1][1])


def export(directory, target, events):
    """Embed each compressed case separately so playback opens only the selected one."""
    def asset(name):
        return (WEB/name).read_text(encoding='utf-8')

    page = asset('growth.html').replace('<link rel="stylesheet" href="growth.css">',
                                         '<style>'+asset('growth.css')+'</style>')
    before, after = page.split('<script type="module" src="growth.js"></script>')
    manifest = []
    files = sorted(directory.glob('portrait_*.npz'))
    if not files:
        raise ValueError('没有人像记录')
    with target.open('w', encoding='utf-8') as out, events.open('w', encoding='utf-8-sig', newline='') as log:
        out.write(before)
        writer = None
        for idx, path in enumerate(files):
            kind, seed, count, start = path.stem.split('_')
            condition = dict(kind=kind, seed=int(seed), target=int(count), start=int(start))
            scores = {120:[], 200:[]}
            for result in report(path):
                if result['phase'] != 'budget':
                    scores[result['step']].append({k:v for k,v in result.items()
                                                   if 'hit' in k or k == 'reached'})
            manifest.append(dict(**condition, scores=scores))
            run = recorded(path)
            for row in event_rows(run, condition):
                if writer is None:
                    writer = csv.DictWriter(log, list(row))
                    writer.writeheader()
                writer.writerow(row)
            payload = json.dumps(run, separators=(',',':'), allow_nan=False).encode()
            out.write(f'<script type="application/octet-stream" id="run{idx}">')
            out.write(encode(gzip.compress(payload, compresslevel=3, mtime=0))+'</script>\n')
        out.write('<script type="application/json" id="manifest">'+json.dumps(manifest)+'</script>')
        out.write('<script type="module">\n')
        for name in ('views.js','record.js','inspect.js','growth.js'):
            for line in asset(name).splitlines():
                if not line.startswith('import '):
                    out.write(line.removeprefix('export ')+'\n')
        out.write('</script>'+after)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('html', type=Path)
    parser.add_argument('events', type=Path)
    args = parser.parse_args()
    export(args.results, args.html, args.events)
