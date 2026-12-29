"""Independently replay scheduled corrections from recorded meshes and the initial seed."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mesh import _validator
from tests.verify_allocation import area, audit, chain, same_cycle
from tests.verify_growth import TIMES, frame, initial, layout, schedule, split, trial_check
from tests.verify_topology import adjacency, close, geometry, require

EARLY = range(26, 118, 13)
LATE = range(130, 201, 10)


def partition(sim, faces, points, unused=()):
    """Check topology against the frame, omitting only the two released endpoints."""
    model, flat, pairs = layout(sim._energy, faces, len(points))
    edge = model.edges
    adjacency(edge)
    expected = 3 - sim.fixed.all(axis=1)
    if unused:
        expected[unused] = 0
    degree = np.bincount(pairs.ravel(), minlength=len(points))
    require(np.array_equal(degree, expected) and len(edge) == 3*len(faces)+1, 'vertex or edge budget')
    p, q = points[edge[edge[:, 3] < 0, :2]].transpose(1, 0, 2)
    sides = ((p == 0) | (p == sim.size)) & (p == q)
    require(sides.any(axis=1).all(), 'unpaired edge inside the image')
    signed = (p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum()
    close(signed, 2*model.w*model.h, 'frame area', 1e-7)
    return model, flat, pairs


def integrate(mesh, points, indices, state):
    """Recompute each stored state by integrating the complete partition."""
    model, flat, edges = mesh
    bad = np.zeros(len(points), bool)
    _validator()(points, flat, model.nf, edges, len(edges), bad)
    require(not bad.any(), 'invalid trial geometry')
    loss, colors, gradient = model.evaluate(points)
    close(loss, state['loss'], 'trial MSE')
    close(colors[indices], state['colors'], 'trial colors')
    return loss, colors, gradient


def reconstruct(sim, event):
    """Remove the old seam, then derive both insertion sites from the children's cycles."""
    a, b = event['src']
    s, ids, uv = event['target'], event['ids'], event['uv']
    u, v = uv
    old = sim.faces
    require(a != b and b != s and event['mode'] == ('local' if s == a else 'remote'), 'mode')
    require(len(set(ids)) == len(ids) and min(ids) >= 0 and max(ids) < len(old)
            and {a, b, s} <= set(ids), 'invalid edit IDs')
    require(len(ids) == len(event['mergedFaces']) == len(event['newFaces']), 'ring count')
    require([old[i] for i in ids] == event['oldFaces'], 'incorrect old rings')
    require(u != v and not sim.fixed[uv].all(axis=1).any(), 'invalid source endpoints')
    merged, new = old.copy(), old.copy()
    for i, mid, end in zip(ids, event['mergedFaces'], event['newFaces']):
        merged[i], new[i] = mid, end
    require(not merged[b], 'released face still present')
    same_cycle(merged[a], chain(old[a], v, u) + chain(old[b], u, v))
    touched = {a, b}
    for k, ring in enumerate(old):
        if k not in (a, b):
            if u in ring or v in ring:
                touched.add(k)
            same_cycle(merged[k], [p for p in ring if p not in uv])

    first, second = chain(new[s], u, v), chain(new[b], v, u)
    same_cycle(merged[s], first + second)
    hosts = [(second[-1], first[0]), (first[-1], second[0])]
    expected = [r.copy() for r in merged]
    destination = {s}
    for (p, q), point in zip(hosts, uv):
        for k, ring in enumerate(merged):
            if k != s and p in ring and ring[ring.index(p)-1] == q:
                expected[k].insert(expected[k].index(p), point)
                destination.add(k)
    for k, ring in enumerate(expected):
        if k not in (s, b):
            same_cycle(new[k], ring)
    require(touched | destination == set(ids), 'wrong affected face list')
    return merged, new, hosts, bool(touched & destination)


def attempt(sim, e, stats):
    """Verify a reversible merge and both branches without modifying the incumbent."""
    uv, ids, b = e['uv'], e['ids'], e['src'][1]
    mid, new, hosts, overlap = reconstruct(sim, e)
    before, merged = e['before'], e['merged']
    old, trial, best = e['oldTrace'], e['newTrace'], e['best']
    require(len(old) == len(trial) == 7 and 0 <= best < 7 and old[0] == before, 'trial origin or budget')
    close(sim.points[uv], before['xy'], 'incumbent coordinates')
    close(sim.loss, before['loss'], 'incumbent MSE')
    close(sim.colors[ids], before['colors'], 'incumbent colors')
    require(merged['xy'] == [] and merged['colors'][ids.index(b)] == []
            and len(merged['colors']) == len(ids), 'merged placeholders')
    reduced = partition(sim, [r for r in mid if r], sim.points, uv)
    indices = [k-int(k > b) for k in ids if k != b]
    merge_loss = integrate(reduced, sim.points, indices, {
        'loss': merged['loss'], 'colors': [c for k, c in zip(ids, merged['colors']) if k != b]})[0]

    fixed = sim.fixed[uv]
    points = sim.points.copy()
    for state in old:
        points[uv] = state['xy']
        require(np.all(np.where(fixed, points[uv] == sim.points[uv],
                                (points[uv] > 0) & (points[uv] < sim.size))), 'old side changed')
        integrate((sim._energy, sim._rings, sim._edges), points, ids, state)

    points[uv] = trial[0]['xy']
    mesh = partition(sim, new, points)
    p, q = sim.points[hosts].transpose(1, 0, 2)
    d = q-p
    walls = ((p == 0) | (p == sim.size)) & (p == q)
    require(walls.sum() == fixed.sum(), 'changed number of free coordinates')
    for index, state in enumerate(trial):
        points[uv] = state['xy']
        r = points[uv]-p
        t = (r*d).sum(axis=1) / (d*d).sum(axis=1)
        require(((0 < t) & (t < 1)).all(), 'endpoint left its host')
        close(r, t[:, None]*d, 'off-segment trial', 1e-9)
        require(np.array_equal((points[uv] == 0) | (points[uv] == sim.size), walls), 'new side')
        loss, colors, gradient = integrate(mesh, points, ids, state)
        s = e['target']
        i, j = area(new[b], points), area(new[s], points)
        variance = i*j/(i+j)*np.sum((colors[b]-colors[s])**2)/(3*sim.size.prod())
        close(merge_loss-loss, variance, 'split gain after merging')
        if index == best:
            result = loss, colors, gradient
    close(result[0], min(s['loss'] for s in trial), 'new-branch minimum')
    stats['attempts'] += 1
    stats['repair branch states'] += 14
    stats['remote overlaps'] += int(overlap and e['mode'] == 'remote')
    stats[f'{int(fixed.sum())} frame endpoints'] += 1
    return result, mesh, new, walls


def repair(sim, record, stats):
    """Compare every eligible challenger and commit only the recorded global winner."""
    choices = record['attempts']
    modes = Counter(e['mode'] for e in choices)
    require(modes['local'] <= 3 and modes['remote'] <= 3 and isinstance(record['reason'], str),
            'invalid round')
    selected = record['winner']
    winner, minimum = -1, np.inf
    for i, e in enumerate(choices):
        result, mesh, rings, walls = attempt(sim, e, stats)
        threshold = min(state['loss'] for state in e['oldTrace']) - 1e-12
        if result[0] < threshold and result[0] < minimum:
            minimum, winner = result[0], i
            accepted = result, mesh, rings, walls, e
    require(winner == selected, 'wrong acceptance decision or candidate')
    stats['rounds'] += 1
    if winner < 0:
        stats['rejected rounds'] += 1
        return
    result, mesh, rings, walls, e = accepted
    uv = e['uv']
    stats['accepted '+e['mode']] += 1
    stats['sum of immediate MSE gains'] += sim.loss-result[0]
    stats['uphill openings'] += int(e['newTrace'][0]['loss'] > sim.loss)
    stats['first cut replaced'] += int(len(rings) == 2)
    sim.points[uv] = e['newTrace'][e['best']]['xy']
    sim.fixed[uv] = walls
    sim.faces = rings
    sim._energy, sim._rings, sim._edges = mesh
    sim.loss, sim.colors, sim.gradient = result
    sim._m[uv] = sim._v[uv] = 0
    if np.isscalar(sim._t):
        sim._t = np.full((len(sim.points), 1), sim._t, np.int64)
    sim._t[uv] = 0


def rounds(method, events, lane, start, target):
    """Check repair timing, regular event order and all method-specific counters."""
    regular = [e for e in events if e.get('kind') != 'repair']
    blocks = schedule('G1', regular, lane, start, target)
    repairs = [e for e in events if e.get('kind') == 'repair']
    expected = (list(EARLY) if method in 'CD' else []) + (list(LATE) if method in 'BD' else [])
    require([e['step'] for e in repairs] == expected, 'incorrect repair schedule')
    for e in repairs:
        blocks[e['step']].append(e)
    require(events == [e for block in blocks for e in block], 'incorrect intra-step order')
    totals = dict.fromkeys(('repair_rounds', 'repair_attempts', 'local_count', 'remote_count'), 0)
    for k, block in enumerate(blocks):
        if k in expected:
            record = block[-1]
            totals['repair_rounds'] += 1
            totals['repair_attempts'] += len(record['attempts'])
            if record['winner'] >= 0:
                mode = record['attempts'][record['winner']]['mode']
                totals[mode+'_count'] += 1
        for key, count in totals.items():
            require(lane[key][k] == count, key)
    return blocks


def control(reference, image, faces, events, data):
    """The no-repair arm must reproduce the historical G1 trajectory exactly."""
    with np.load(reference, allow_pickle=False) as old:
        require(np.array_equal(old['image'], image), 'different reference input')
        require(json.loads(old['faces'].item())[1] == faces, 'different G1 start')
        require(json.loads(old['events'].item())[1] == events, 'different G1 events')
        for key in old.files:
            if not key.endswith('seconds') and key not in ('image', 'faces', 'events'):
                require(np.array_equal(old[key][1], data[key][0]), 'G1 mismatch '+key)


def summary(path, data):
    """Compare the trajectory to endpoint and last affordable step columns if exported."""
    table = path.parent/'summary.csv'
    if not table.exists():
        return
    with table.open(encoding='utf-8-sig', newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if path.stem ==
                '_'.join(r[key] for key in ('kind', 'seed', 'count', 'start'))]
    require(sorted(r['method'] for r in rows) == list('ABCD'), 'missing CSV method')
    budget = data['seconds'][:, -1].min()
    for row in rows:
        i = 'ABCD'.index(row['method'])
        k = int(np.sum(data['seconds'][i] <= budget))-1
        expected = {key: values[i, -1] for key, values in data.items() if values.ndim == 2}
        expected.pop('counts')
        expected.update(budget=budget, budget_step=k, loss120=data['loss'][i, 120],
                        faces=data['counts'][i, -1], faces120=data['counts'][i, 120],
                        reached=int(data['counts'][i, 120] == int(row['count'])))
        if k >= 0:
            expected.update(budget_count=data['counts'][i, k], budget_loss=data['loss'][i, k])
        for key, value in expected.items():
            require(float(row[key]) == value, 'CSV mismatch '+row['method']+' '+key)


def verify(path, reference=None, check_all=False, shapely=True):
    """Replay only distinct branches and match every duplicated prefix exactly."""
    stats = Counter(files=1)
    seed, target, start = map(int, path.stem.rsplit('_', 3)[1:])
    with np.load(path, allow_pickle=False) as archive:
        data = dict(archive)
    faces, events = (json.loads(data.pop(key).item()) for key in ('faces', 'events'))
    image = data.pop('image')
    require(len(events) == len(faces) == 4 and all(f == faces[0] for f in faces), 'initial rings')
    require(data['points'].shape == (4, 201, 2*target+2, 2)
            and data['colors'].shape == (4, 201, target, 3), 'incorrect padded geometry')
    for key, arr in data.items():
        require(arr.shape[:2] == (4, 201) and np.isfinite(arr).all(), 'invalid '+key)
        require((arr[:, :26] == arr[0, :26]).all()
                and np.array_equal(arr[::2, :121], arr[1::2, :121]), 'prefix '+key)
        if key.endswith('seconds'):
            require(arr.min() >= 0 and (np.diff(arr) >= 0).all(), 'invalid timing '+key)
    close(sum(data[k] for k in (*TIMES, 'repair_seconds')), data['seconds'], 'total time')
    summary(path, data)
    if reference:
        control(reference/path.name, image, faces[0], events[0], data)
        stats['G1 comparisons'] += 1

    image = image/255.
    state = initial(image, start, seed)
    require(state.faces == faces[0], 'wrong initial Voronoi')
    lanes = [{key: val[i] for key, val in data.items()} for i in range(4)]
    histories = [rounds(m, events[i], lanes[i], start, target) for i, m in enumerate('ABCD')]
    for i, j in ((0, 1), (2, 3)):
        require(histories[i][:121] == histories[j][:121], 'prefix through 120')
    require(histories[0][:26] == histories[2][:26] and histories[0][26] == histories[2][26][:-1],
            'first fork before repair')
    starts = [state, None, None, None]
    for i, first in enumerate((0, 121, 26, 121)):
        sim = starts[i]
        stats['shared frames checked'] += first
        for k in range(first, 201):
            try:
                block = histories[i][k]
                if i == 2 and k == 26:
                    block = block[-1:]
                elif k:
                    sim.step()
                for event in block:
                    kind = event.get('kind', 't1')
                    if kind == 'repair':
                        repair(sim, event, stats)
                    elif kind == 'split':
                        split(sim, event, stats, check_all)
                    else:
                        audit(sim, event, stats, trial_check(sim, event))
                stats['multi-event steps'] += int(len(block) > 1)
                frame(sim, lanes[i], k)
                stats['frames replayed'] += 1
                if shapely and (k in (120, 200) or (i == 2 and k == 26)):
                    geometry(sim.points, sim.faces, image)
                    stats['Shapely checks'] += 1
                if (i == 0 and k == 26) or k == 120:
                    branch = 2 if k == 26 else i+1
                    starts[branch] = deepcopy(sim, {id(sim._energy): sim._energy})
            except Exception as exc:
                raise ValueError(f'{"ABCD"[i]} step {k}: {exc}') from exc
    return stats


def main():
    """Audit a single file or a directory of paired comparisons without writing data."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--reference', type=Path, help='Directory of archived G1 controls')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--all-candidates', action='store_true', help='Recompute every growth candidate')
    parser.add_argument('--no-shapely', action='store_true', help='Skip extra sampled coverage tests')
    args = parser.parse_args()
    paths = sorted(args.path.glob('*.npz')) if args.path.is_dir() else [args.path]
    if not paths:
        parser.error('No NPZ archives found')
    total = Counter()
    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = [pool.submit(verify, p, args.reference, args.all_candidates, not args.no_shapely)
                for p in paths]
        for path, job in zip(paths, jobs):
            try:
                stats = job.result()
            except Exception as exc:
                raise SystemExit(f'FAIL {path.name}: {exc}') from exc
            print(f'PASS {path.name}: {dict(stats)}', flush=True)
            total.update(stats)
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
