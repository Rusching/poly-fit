"""Audit six-way reduction archives from the image, seed and event history."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import copy, deepcopy
import csv
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.verify_allocation import audit, chain
from tests.verify_growth import TIMES, frame, initial, split, trial_check
from tests.verify_repair import partition
from tests.verify_topology import close, geometry, require

METHODS = ('R', 'G', 'M1-80', 'M1-240', 'M2-80', 'M2-240')
STARTS = (30, 1, 80, 240, 80, 240)
GEOMETRY = ('vertices', 'left', 'top', 'right', 'bottom', 'dof')


def contract(sim, uv, src):
    """Remove the common edge by following both exterior chains in the old numbering."""
    u, v = uv
    a, b = src
    require(0 <= u < v < len(sim.points) and not sim.fixed[uv].all(axis=1).any()
            and not sim.pinned[uv].any(), 'invalid deletion')
    require(a != b and 0 <= min(src) and max(src) < len(sim.faces), 'invalid sources')
    rings = sim.faces.copy()
    rings[a] = chain(rings[a], v, u) + chain(rings[b], u, v)
    rings[b] = []
    ids = list(src)
    for p in uv:
        third = [i for i, r in enumerate(sim.faces) if i not in src and p in r]
        require(len(third) == int(not sim.fixed[p].any()), 'wrong endpoint incidence')
        for i in third:
            require(i not in ids, 'repeated third face')
            ids.append(i)
            rings[i] = [q for q in rings[i] if q != p]

    keep = np.delete(np.arange(len(sim.points)), uv)
    index = dict(zip(keep.tolist(), range(len(keep))))
    reduced = copy(sim)
    reduced.faces = [[index[p] for p in r] for i, r in enumerate(rings) if i != b]
    reduced.points, reduced.fixed = sim.points[keep], sim.fixed[keep]
    reduced.pinned = sim.pinned[keep]
    reduced._energy, reduced._rings, reduced._edges = partition(reduced, reduced.faces, reduced.points)
    require(not reduced._violations(reduced.points).any(), 'invalid contraction')
    reduced.loss, reduced.colors, reduced.gradient = reduced._energy.evaluate(reduced.points)
    return reduced, ids, rings, keep


def ranking(sim, limit, stats):
    """Independently test every internal edge by integrating the entire compact mesh."""
    scores = []
    stats['full rankings'] += 1
    for u, v, a, b in sim._energy.edges.tolist():
        if b < 0:
            continue
        stats['ranked edges tested'] += 1
        try:
            if u > v:
                u, v, a, b = v, u, b, a
            scores.append(contract(sim, [u, v], [a, b])[0].loss)
        except ValueError:
            continue
    stats['legal edges'] += len(scores)
    return sorted(scores)[:limit]


def attempt(sim, entry, mode, seed, stats):
    """Check every trial, retaining ordinary optimizer history only for stationary vertices."""
    uv, src = entry['uv'], entry['src']
    trial, ids, rings, keep = contract(sim, uv, src)
    require(entry['ids'] == ids and entry['newFaces'] == [rings[i] for i in ids], 'incorrect rings')
    movable = set()
    if mode == 'M2':
        movable = {p for i in ids for p in rings[i] if not sim.fixed[p].all() and not sim.pinned[p]}
    painted = [i for i, ring in enumerate(rings) if ring and (i in ids or movable.intersection(ring))]
    require(entry['moved'] == sorted(movable) and entry['painted'] == painted, 'trial support')
    mask = np.isin(keep, list(movable))
    colors = [i-int(i > src[1]) for i in painted]
    trace = entry['trace']
    require(len(trace) == (1 if mode == 'M1' else 7), 'trial budget')
    trial.pinned = ~mask
    trial._reset_momentum()
    stream = np.random.SeedSequence(seed, spawn_key=(6, sim.iteration, len(sim.faces), *uv))
    trial._order_rng = np.random.default_rng(stream)
    best = None
    for i, state in enumerate(trace):
        if i:
            trial.step()
        if movable:
            close(trial.points[mask], state['xy'], 'trial coordinates')
        else:
            require(state['xy'] == [], 'unexpected trial coordinates')
        close(trial.loss, state['loss'], 'trial MSE')
        close(trial.colors[colors], state['colors'], 'trial colors')
        if best is None or trial.loss < best.loss:
            best, step = copy(trial), i
    require(step == entry['best'], 'wrong best step')
    best.pinned, best._order_rng = sim.pinned[keep], sim._order_rng
    best.iteration = sim.iteration
    best._m, best._v = sim._m[keep], sim._v[keep]
    best._t = np.broadcast_to(sim._t, (len(sim.points), 1))[keep]
    best.delta = best.points - sim.points[keep]
    changed = np.any(best.delta != 0, axis=1)
    best._m[changed] = best._v[changed] = best._t[changed] = 0
    stats['merge candidates'] += 1
    stats['merge trial states'] += len(trace)
    return best


def merge(sim, event, seed, stats, rank=False):
    """Audit a complete merge round, including unsuccessful and losing attempts."""
    before, mode = event['before'], event['mode']
    require(mode in ('M1', 'M2') and event['step'] == sim.iteration, 'merge mode or step')
    close(sim.points, before['points'], 'pre-merge points')
    close(sim.loss, before['loss'], 'pre-merge MSE')
    close(sim.colors, before['colors'], 'pre-merge colors')
    choices = event['attempts']
    limit = 1 if mode == 'M1' else 3
    require(isinstance(event['reason'], str) and len(choices) <= limit
            and len(set(tuple(e['uv']) for e in choices)) == len(choices), 'merge shortlist')
    trials = [attempt(sim, e, mode, seed, stats) for e in choices]
    opening = [e['trace'][0]['loss'] for e in choices]
    require(np.all(np.diff(opening) >= -1e-12), 'unsorted shortlist')
    if rank or len(choices) < limit:
        expected = ranking(sim, limit, stats)
        require(len(expected) == len(opening), 'shortlist length')
        if expected:
            close(opening, expected, 'shortlist MSE')
    winner = min(range(len(trials)), key=lambda i: trials[i].loss, default=-1)
    require(event['winner'] == winner, 'wrong merge winner')
    if winner < 0:
        stats['failed merges'] += 1
        return sim
    best = trials[winner]
    stats['merges'] += 1
    stats['uphill merges'] += int(best.loss > sim.loss)
    stats['nonfirst winners'] += int(winner > 0)
    return best


def rounds(method, start, events, lane):
    """Check cumulative counters against the planned changes, including failed retries."""
    blocks = [[] for _ in range(201)]
    previous = 0
    for event in events:
        step = event['step']
        require(0 < step <= 200 and previous <= step, 'out-of-order step')
        blocks[step].append(event)
        previous = step
    count = start
    totals = dict.fromkeys(('t1_count', 'move_count', 'merge_count', 'merge_attempts',
                            'split_count', 'neutral_count', 'failed_rounds'), 0)
    for k, block in enumerate(blocks):
        actions = [e.get('kind', 't1') for e in block]
        t1 = actions.count('t1')
        require(t1 <= 12 and (not t1 or k % 10 == 0), f'step {k} T1 budget')
        totals['t1_count'] += t1
        edits = block[t1:]
        active = 20 < k <= 120 and method != 'R'
        kind = 'split' if method == 'G' else 'merge'
        require(actions == ['t1']*t1 + [kind]*len(edits) and (active or not edits),
                f'step {k} invalid order')
        if active:
            change = abs(start-30)*(k-20)//100
            if method == 'G':
                count += len(edits)
                require(count <= start+change, f'step {k} excess splits')
                totals['failed_rounds'] += int(count < start+change)
                totals['split_count'] += len(edits)
                totals['neutral_count'] += sum(e['neutral'] for e in edits)
            else:
                target = start-change
                for i, event in enumerate(edits):
                    require(count > target and event['mode'] == method[:2], f'step {k} unexpected merge')
                    totals['merge_attempts'] += len(event['attempts'])
                    if event['winner'] == -1:
                        require(i == len(edits)-1, f'step {k} retried on failure')
                        totals['failed_rounds'] += 1
                    else:
                        count -= 1
                        totals['merge_count'] += 1
                require(count == target or edits and edits[-1]['winner'] == -1,
                        f'step {k} missing merge')
        require(count == lane['counts'][k], f'step {k} face count')
        for key, value in totals.items():
            require(value == lane[key][k], f'step {k} {key}')
    return blocks


def control(path, data, image, faces, events):
    """Compare both paths exactly against the historical arrays before extra padding."""
    with np.load(path, allow_pickle=False) as old:
        require(np.array_equal(image, old['image']), 'different reference image')
        for key, rows in (('faces', faces), ('events', events)):
            require(json.loads(old[key].item())[:2] == rows[:2], 'R1/G1 mismatch '+key)
        for key in old.files:
            if key.endswith('seconds') or key in ('image', 'faces', 'events'):
                continue
            expected, actual = old[key][:2], data[key][:2]
            if key in ('points', 'colors'):
                actual = actual[:, :, :expected.shape[2]]
            require(np.array_equal(actual, expected), 'R1/G1 mismatch '+key)


def summary(path, data):
    """Recalculate checkpoint and wall-time comparisons from unrounded trajectories."""
    table = path.parent/'summary.csv'
    if not table.exists():
        return
    with table.open(encoding='utf-8-sig', newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if path.stem == r['kind']+'_'+r['seed']]
    require(sorted(r['method'] for r in rows) == sorted(METHODS), 'missing CSV route')
    budget = data['seconds'][:, -1].min()
    for row in rows:
        i = METHODS.index(row['method'])
        k = int((data['seconds'][i] <= budget).sum())-1
        expected = {name: values[i, -1] for name, values in data.items() if values.ndim == 2}
        expected.update(start=STARTS[i], count=30, faces=expected.pop('counts'),
                        faces0=STARTS[i], loss0=data['loss'][i, 0], budget_step=k,
                        budget=budget, reached=int(data['counts'][i, 120] == 30))
        for step in (20, 120):
            expected[f'faces{step}'] = data['counts'][i, step]
            expected.update({f'{name}{step}': data[name][i, step]
                             for name in ('loss', 'seconds', *GEOMETRY)})
        if k >= 0:
            expected.update(budget_count=data['counts'][i, k], budget_loss=data['loss'][i, k])
        else:
            require(row['budget_count'] == row['budget_loss'] == '', 'uninitialized result')
        for key, value in expected.items():
            require(float(row[key]) == value, 'CSV mismatch '+row['method']+' '+key)


def verify(path, reference=None, check_all=False, shapely=True):
    """Replay each distinct trajectory and require identical shared prefixes."""
    stats = Counter(files=1)
    seed = int(path.stem.rsplit('_', 1)[1])
    with np.load(path, allow_pickle=False) as archive:
        data = dict(archive)
    faces, events = (json.loads(data.pop(key).item()) for key in ('faces', 'events'))
    image = data.pop('image')
    require(len(events) == len(faces) == 6 and faces[2:4] == faces[4:], 'initial rings')
    require(image.dtype == np.uint8 and image.ndim == 3 and image.shape[2] == 3, 'input image')
    require(data['points'].shape == (6, 201, 482, 2)
            and data['colors'].shape == (6, 201, 240, 3), 'padded geometry')
    for name, values in data.items():
        require(values.shape[:2] == (6, 201) and np.isfinite(values).all(), name)
        require(np.array_equal(values[2:4, :21], values[4:, :21]), 'prefix '+name)
        if name.endswith('seconds'):
            require(values.min() >= 0 and (np.diff(values) >= 0).all(), 'invalid '+name)
    close(sum(data[name] for name in (*TIMES, 'merge_seconds')), data['seconds'], 'total time')
    require(not data['move_seconds'].any() and not data['merge_seconds'][:2].any()
            and not data['grow_seconds'][[0, 2, 3, 4, 5]].any(), 'unexpected search timing')
    summary(path, data)
    if reference:
        control(reference/(path.stem+'_30_1.npz'), data, image, faces, events)
        stats['R1/G1 comparisons'] += 2

    rgb, forks = image / 255., {}
    for i, (method, start) in enumerate(zip(METHODS, STARTS)):
        k = 0
        try:
            lane = {name: values[i] for name, values in data.items()}
            blocks = rounds(method, start, events[i], lane)
            if i < 4:
                sim, first = initial(rgb, start, seed), 0
                require(sim.faces == faces[i], 'wrong initial mesh')
            else:
                sim, shared = forks[start]
                require(shared == blocks[:21], 'different prefix events')
                first = 21
                stats['shared frames checked'] += first
            total = sum(e.get('kind') == 'merge' for e in events[i])
            index = 0
            for k in range(first, 201):
                if k:
                    sim.step()
                previous = index
                for event in blocks[k]:
                    kind = event.get('kind', 't1')
                    if kind == 'merge':
                        rank = index in (0, total//2, total-1)
                        sim = merge(sim, event, seed, stats, rank)
                        index += 1
                    elif kind == 'split':
                        split(sim, event, stats, check_all)
                    else:
                        audit(sim, event, stats, trial_check(sim, event))
                frame(sim, lane, k)
                stats['frames replayed'] += 1
                stats['multi-merge steps'] += int(index - previous > 1)
                if k == 120:
                    stats['unreached'] += int(len(sim.faces) != 30)
                if shapely and k in (20, 120, 200):
                    geometry(sim.points, sim.faces, rgb)
                    stats['Shapely checks'] += 1
                if i in (2, 3) and k == 20:
                    forks[start] = deepcopy(sim, {id(sim._energy): sim._energy}), blocks[:21]
        except Exception as exc:
            raise ValueError(f'{method} step {k}: {exc}') from exc
    return stats


def main():
    """Read one NPZ or all NPZ files in a directory without rewriting the archives."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--reference', type=Path, help='Directory of prior R1/G1 archives')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--all-candidates', action='store_true', help='Remeasure unselected G chords too')
    parser.add_argument('--no-shapely', action='store_true', help='Skip extra coverage samples')
    args = parser.parse_args()
    paths = sorted(args.path.glob('*.npz')) if args.path.is_dir() else [args.path]
    if not paths or args.jobs < 1:
        parser.error('Expected NPZ archives and a positive number of workers')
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
