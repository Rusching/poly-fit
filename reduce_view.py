"""Package six lossless trajectories and evaluate shadow changes outside optimization."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np

from energy import _edges
from pair_export import WEB, encode
from reduce_trials import METHODS
from repair_view import save_csv
from shadows import measure, references, samples
from topology_view import source


def frame(states):
    """Keep full coordinate precision even at hit and visibility thresholds."""
    return [dict(count=int(s['count']), loss=s['loss'], seconds=s['seconds'],
                 dof=int(s['dof']), events=s['events'],
                 data=encode(b''.join(np.asarray(s[k], dtype='<f8').tobytes()
                                      for k in ('points', 'colors')))) for s in states]


def first_frame(case):
    """Provide display references only once the simulations exist."""
    return dict(**source(case.image, case.initial_faces, case.steps),
                refs=references(case.image) if case.kind == 'portrait' else None,
                frames=[frame(case.states)])


def merged(faces, before, a, k):
    """Reconstruct a single candidate by patching old IDs before compaction."""
    p = np.array(before['points'])
    c = np.array(before['colors'])
    step = a['trace'][k]
    if a['moved']:
        p[a['moved']] = step['xy']
    c[a['painted']] = step['colors']
    rings = faces.copy()
    for i, ring in zip(a['ids'], a['newFaces']):
        rings[i] = ring
    drop = a['src'][1]
    rings.pop(drop)
    ids = np.ones(len(p), dtype=bool)
    ids[a['uv']] = False
    index = (np.cumsum(ids)-1).tolist()
    return ([[index[v] for v in ring] for ring in rings], p[ids], np.delete(c, drop, axis=0))


def differences(before, after):
    """Hit IDs are ordered by the frozen reference file, starting at zero."""
    return dict(held=int((before & after).sum()), lost=int((before & ~after).sum()),
                gained=int((~before & after).sum()), hits=int(after.sum()))


def measure_event(ref, faces, e, seed, method, order):
    """Keep actual changes separate from the hypothetical immediate merge."""
    p, c = (np.asarray(e['before'][name]) for name in ('points', 'colors'))
    prior = measure(ref, p, c, _edges(faces))[:, 0].astype(bool)
    selected = e['winner']
    a = e['attempts'][selected] if selected >= 0 else None
    rings, instant, chosen = faces, prior, prior
    if a:
        for k in dict.fromkeys([0, a['best']]):
            rings, p, c = merged(faces, e['before'], a, k)
            chosen = measure(ref, p, c, _edges(rings))[:, 0].astype(bool)
            if not k:
                instant = chosen
    before = e['before']['loss']
    direct = a['trace'][0]['loss'] if a else before
    after = a['trace'][a['best']]['loss'] if a else before
    row = dict(seed=seed, method=method, step=e['step'], order=order, faces_before=len(faces),
               faces_after=len(rings), winner=selected, best=a['best'] if a else '',
               src=' '.join(map(str, a['src'])) if a else '', before=before, direct=direct,
               after=after, cost=after-before, hits_before=int(prior.sum()),
               **{'direct_'+k:v for k,v in differences(prior, instant).items()},
               **differences(prior, chosen))
    for label, mask in [('lost', prior & ~chosen), ('gained', chosen & ~prior)]:
        row[label+'_ids'] = ' '.join(map(str, np.flatnonzero(mask)))
        for i, name in enumerate(('eye','nose','cheek','jaw')):
            row[name+'_'+label] = int(mask[ref[:, 4] == i].sum())
    return rings, row


def recorded(path, scores, changes, candidates):
    """Measure all events and paired checkpoints in one chronological pass."""
    seed = int(path.stem.split('_')[1])
    with np.load(path) as archive:
        d = {key: archive[key] for key in archive.files}
    image = d['image']
    refs = references(image)
    if not refs:
        raise ValueError(f'参考图不匹配 {path}')
    ref = samples(refs)
    initial, events = (json.loads(d[k].item()) for k in ('faces','events'))
    budget = d['seconds'][:, -1].min()
    steps = d['counts'].shape[1]
    frames = [[] for _ in range(steps)]
    for i, name in enumerate(METHODS):
        faces = initial[i].copy()
        buckets = [[] for _ in frames]
        for event in events[i]:
            buckets[event['step']].append(event)
        limit = int(np.searchsorted(d['seconds'][i], budget, side='right'))-1
        checkpoints = [('warm', 20), ('target', 120), ('final', 200), ('budget', limit)]
        origin = None
        pending = []
        for t, group in enumerate(buckets):
            order = 0
            for e in group:
                if e.get('kind') != 'merge':
                    for j, ring in zip(e['ids'], e['newFaces']):
                        if j == len(faces):
                            faces.append(ring)
                        else:
                            faces[j] = ring
                    continue
                order += 1
                faces, change = measure_event(ref, faces, e, seed, name, order)
                changes.append(change)
                e['change'] = [change[k] for k in ('held','lost','gained')]
                for j, a in enumerate(e['attempts']):
                    candidates.append(dict(seed=seed, method=name, step=t, order=order,
                        candidate=j, selected=int(j == e['winner']), best=a['best'],
                        src=' '.join(map(str, a['src'])), before=e['before']['loss'],
                        **{'trial'+str(k):v['loss'] for k,v in enumerate(a['trace'])}))
            n = len(faces)
            if n != d['counts'][i,t]:
                raise ValueError('历史与逐步面数不符')
            p, c = d['points'][i,t,:2*n+2], d['colors'][i,t,:n]
            state = dict(points=p, colors=c, count=n, events=group,
                         **{k:d[k][i,t] for k in ('loss','seconds','dof')})
            frames[t].extend(frame([state]))
            phases = [phase for phase, step in checkpoints if t == step]
            if not phases:
                continue
            measures = measure(ref, p, c, _edges(faces))
            hits = measures[:,0].astype(bool)
            if t == 20:
                origin = hits
            for phase in phases:
                row = dict(seed=seed, method=name, phase=phase, step=t, actual=n,
                           reached=int(n == 30), budget=budget, mse=state['loss'],
                           **{k:d[k][i,t] for k in ('seconds','dof','left','right','top','bottom')})
                for j, key in enumerate(('', 'eye_', 'nose_', 'cheek_', 'jaw_')):
                    values = measures if j == 0 else measures[ref[:,4] == j-1]
                    for metric, v in zip(('hit2', 'hit4', 'distance'), values.mean(axis=0)):
                        row[key+metric] = v
                pending.append((row, hits))
        for row, hits in pending:
            if row['step'] >= 20:
                row.update(differences(origin, hits))
                row['retention'] = row['held']/int(origin.sum()) if origin.any() else ''
            scores.append(row)
    return dict(**source(image, initial, steps-1), refs=refs, frames=frames)


def export(directory, target):
    """Compress each seed separately so the browser only loads one run at a time."""
    def asset(name):
        return (WEB/name).read_text(encoding='utf-8')

    page = asset('reduce.html')
    for sheet in ('growth.css','reduce.css'):
        page = page.replace(f'<link rel="stylesheet" href="{sheet}">',
                            '<style>'+asset(sheet)+'</style>')
    head, tail = page.split('<script type="module" src="reduce.js"></script>')
    scripts = ('views.js','record.js','inspect.js','merge.js','reduce.js')
    files = sorted(directory.glob('portrait_*.npz'), key=lambda p: (p.stem != 'portrait_42',p.name))
    if not files:
        raise ValueError('没有实验存档')
    scores, changes, candidates, seeds = [], [], [], []
    with target.open('w', encoding='utf-8') as out:
        out.write(head)
        for path in files:
            run = recorded(path, scores, changes, candidates)
            seed = int(path.stem.split('_')[1])
            seeds.append(seed)
            payload = json.dumps(run, allow_nan=False, separators=(',',':')).encode()
            out.write(f'<script id="case{seed}" type="application/octet-stream">')
            out.write(encode(gzip.compress(payload, compresslevel=4, mtime=0))+'</script>\n')
            print(path.name, 'ok', flush=True)
        payload = dict(seeds=seeds, scores=scores)
        out.write('<script id="data" type="application/json">'+json.dumps(
            payload, separators=(',',':'), allow_nan=False, default=int)+'</script>')
        out.write('<script type="module">\n')
        for name in scripts:
            for line in asset(name).splitlines():
                if not line.startswith('import '):
                    out.write(line.removeprefix('export ')+'\n')
        out.write('</script>'+tail)
    for label, rows in [('Shadows', scores), ('Events', changes), ('Candidates', candidates)]:
        save_csv(target.with_name('Reduce-'+label+'.csv'), rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path)
    parser.add_argument('html', type=Path)
    args = parser.parse_args()
    export(args.runs, args.html)
