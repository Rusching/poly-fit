"""Verify variable-size trials from the seed and recorded edits, without growth solvers."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import copy, deepcopy
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energy import _edges
from mesh import Simulation, _validator
from tests.verify_allocation import area, audit, topology
from tests.verify_topology import close, geometry, require

METHODS = ('R1', 'G1', 'R2', 'G2')
TIMES = ('init_seconds', 'step_seconds', 't1_seconds', 'grow_seconds', 'move_seconds')


def layout(base, rings, vertices):
    """Build fresh rings and edge incidences, sharing only image integrals."""
    model = copy(base)
    model.nf, model.nv = len(rings), vertices
    model.edges = _edges(rings)
    require(model.edges[:, :2].max() < vertices, 'invalid vertex ID')
    flat = np.array([k for ring in rings for k in (len(ring), *ring)], np.int32)
    return model, flat, np.ascontiguousarray(model.edges[:, :2])


def initial(image, count, seed):
    """Start a plain fixed-topology optimizer, including the single-rectangle case."""
    sim = Simulation(image, max(count, 2), seed, 'adam', .65, strategy='local')
    if count == 1:
        w, h = sim.size
        sim.points = np.array([[0, 0], [w, 0], [w, h], [0, h]], float)
        sim.faces = [[0, 1, 2, 3]]
        sim._energy, sim._rings, sim._edges = layout(sim._energy, sim.faces, 4)
        sim.fixed = np.ones((4, 2), bool)
        sim.pinned = np.zeros(4, bool)
        sim.loss, sim.colors, sim.gradient = sim._energy.evaluate(sim.points)
        sim._reset_momentum()
    return sim


def hosts(poly, xy):
    """Recover the two open host segments directly from the recorded endpoints."""
    directions = np.roll(poly, -1, axis=0) - poly
    rel = xy.reshape(-1, 2, 1, 2) - poly
    t = (rel*directions).sum(axis=-1) / (directions**2).sum(axis=-1)
    errors = np.abs(rel - t[..., None]*directions).max(axis=-1)
    errors[(t <= 0) | (t >= 1)] = np.inf
    indices = errors.argmin(axis=-1)
    require(np.all(errors.min(axis=-1) < 1e-9) and np.all(indices[:, 0] < indices[:, 1]),
            'endpoints not on distinct open segments')
    return indices


def children(ring, i, j, u, v):
    """Walk the parent cycle with the chord inserted in both orientations."""
    cycle = ring.copy()
    cycle.insert(j+1, v)
    cycle.insert(i+1, u)
    return [cycle[i+1:j+3], cycle[j+2:] + cycle[:i+2]]


def candidates(sim, event, stats, check_all):
    """Audit all supports, shortlists and local trials. Optionally remeasure every proposal."""
    data = np.asarray(event['candidates'], float)
    require(data.ndim == 2 and data.shape[1] == 6 and np.isfinite(data).all(), 'candidate table')
    parents = data[:, 0].astype(int)
    require(np.array_equal(parents, data[:, 0]) and parents.min() >= 0
            and parents.max() < len(sim.faces) and data[:, 5].min() >= -1e-12, 'candidate IDs or gain')
    chosen, finalists = event['chosen'], {f['index']: f['trace'] for f in event['finalists']}
    top = set(np.argsort(-data[:, 5], kind='stable')[:3])
    require(chosen in finalists and len(finalists) == len(event['finalists'])
            and set(finalists) <= top, 'invalid shortlist')
    stats['candidates'] += len(data)
    stats['finalists'] += len(finalists)
    cache = {}
    supports = np.empty((len(data), 2), int)
    for parent in np.unique(parents):
        group = np.flatnonzero(parents == parent)
        poly = sim.points[sim.faces[parent]]
        supports[group] = hosts(poly, data[group, 1:5])
        if not check_all and not any(k in finalists for k in group):
            continue
        n = len(poly)
        local = np.vstack((poly, np.zeros((2, 2))))
        ring = list(range(n))
        baseline = layout(sim._energy, [ring], n+2)[0].evaluate(local)[0]
        for k in group:
            if k in finalists:
                rows = np.asarray(finalists[k])
                require(rows.shape == (7, 5) and np.isfinite(rows).all(), 'invalid trial rows')
                close(rows[0, :4], data[k, 1:5], 'trial start')
                close(sim.loss-rows[0, 4], data[k, 5], 'initial gain')
                require(np.all(hosts(poly, rows[:, :4]) == supports[k]), 'changed host edges')
            elif check_all:
                rows = [[*data[k, 1:5], sim.loss-data[k, 5]]]
            else:
                continue
            i, j = supports[k]
            if (n, i, j) not in cache:
                rings = children(ring, i, j, n, n+1)
                cache[n, i, j] = layout(sim._energy, rings, n+2)
            model, flat, pairs = cache[n, i, j]
            invalid = np.zeros(n+2, bool)
            for x, y, a, b, loss in rows:
                local[-2:] = ((x, y), (a, b))
                _validator()(local, flat, 2, pairs, len(pairs), invalid)
                require(not invalid.any(), 'illegal chord')
                close(model.evaluate(local)[0]-baseline, loss-sim.loss, 'candidate MSE change')
            stats['remeasured candidates'] += 1
    trace = event['newTrace']
    require(len(trace) == 7 and 0 <= event['best'] <= 6, 'split trial budget')
    close([[*s['xy'][0], *s['xy'][1], s['loss']] for s in trace],
          finalists[chosen], 'winning trial history')
    selected = trace[event['best']]['loss']
    close(selected, min(row[4] for trial in finalists.values() for row in trial), 'winning MSE')
    require(sim.loss-selected >= -1e-12 and event['neutral'] == (sim.loss-selected <= 1e-12),
            'split acceptance')
    return parents[chosen], supports[chosen]


def verify_palette(model, points, rings, full, patch, state):
    """Check the recorded means and independent whole-image RGB integrals on thin faces."""
    close(patch, state['colors'], 'recorded trial colors')
    weights = np.array([area(ring, points) for ring in rings]) / (model.w * model.h)
    close(full*weights[:, None], patch*weights[:, None], 'global RGB integrals')


def trial_check(sim, event):
    """Recover the original edge accumulation order for provisional T1 and move palettes."""
    old, new = event['oldFaces'], event['newFaces']
    move = event.get('kind') == 'move'
    source = layout(sim._energy, old[:4], len(sim.points))[0]
    target = layout(sim._energy, [new[i] for i in (4, 1, 5, 6)] if move else new, len(sim.points))[0]
    if move:
        merged = layout(sim._energy, [new[i] for i in (0, 2, 3)], len(sim.points))[0]
        fixed = merged.evaluate(sim.points)[1]

    def check(points, colors, loss, e, state):
        close(loss, state['loss'], 'trial MSE')
        close(points[e['uv']], state['xy'], 'trial coordinates')
        previous = any(s is state for s in e['oldTrace'])
        full = colors[e['ids']]
        if state is e['oldTrace'][0] or state is e['newTrace'][e['best']]:
            patch = full
        elif previous:
            patch = source.evaluate(points)[1]
            if move:
                patch = np.vstack((patch, sim.colors[e['ids'][4:]]))
        else:
            patch = target.evaluate(points)[1]
            if move:
                patch = np.vstack((fixed, patch))[[0, 4, 1, 2, 3, 5, 6]]
        verify_palette(sim._energy, points, old if previous else new, full, patch, state)
    return check


def split(sim, event, stats, check_all):
    """Rebuild both children and neighboring rings before checking all seven global states."""
    parent, (i, j) = candidates(sim, event, stats, check_all)
    n, u = len(sim.faces), len(sim.points)
    v = u+1
    ring = sim.faces[parent]
    ids = [int(parent), n]
    edits = children(ring, i, j, u, v)
    for index, point in ((i, u), (j, v)):
        a, b = ring[index], ring[(index+1) % len(ring)]
        for face, other in enumerate(sim.faces):
            if face == parent or a not in other or other[other.index(a)-1] != b:
                continue
            ids.append(face)
            new = other.copy()
            new.insert(new.index(a), point)
            edits.append(new)
            break
    before = event['before']
    old = sim.faces + [[]]
    require(ids == event['ids'] and event['uv'] == [u, v], 'split ID allocation')
    require([old[k] for k in ids] == event['oldFaces'] and edits == event['newFaces'],
            'invalid parent, child or neighbor rings')
    require(before['xy'] == [] and before['colors'][1] == [], 'nonempty new IDs before cut')
    close([before['colors'][0], *before['colors'][2:]], sim.colors[[parent, *ids[2:]]],
          'before colors', 1e-8)
    close(sim.loss, before['loss'], 'MSE continuity')
    for face, edited in zip(ids, edits):
        old[face] = edited
    model, flat, pairs = layout(sim._energy, old, v+1)
    patch = layout(sim._energy, edits, v+1)[0]
    require(len(pairs) == len(sim._edges)+3, 'split edge count')
    points = np.vstack((sim.points, np.zeros((2, 2))))
    for t, state in enumerate(event['newTrace']):
        points[u:] = state['xy']
        invalid = np.zeros(v+1, bool)
        _validator()(points, flat, model.nf, pairs, len(pairs), invalid)
        require(not invalid.any(), 'invalid expanded mesh')
        loss, colors, gradient = model.evaluate(points)
        close(loss, state['loss'], 'full-image split MSE')
        # Reversing a shared edge changes roundoff, amplified by tiny face areas.
        # The winner stores global means, while provisional states store patch means.
        palette = colors[ids] if t == event['best'] else patch.evaluate(points)[1]
        verify_palette(model, points, edits, colors[ids], palette, state)
        if t == event['best']:
            sim.points, sim.loss, sim.colors, sim.gradient = points.copy(), loss, colors, gradient
        stats['trace states'] += 1
    sim.faces, sim._energy, sim._rings, sim._edges = old, model, flat, pairs
    sim.fixed = (sim.points == 0) | (sim.points == sim.size)
    sim.pinned = np.zeros(v+1, bool)
    topology(sim, sim.faces, sim._energy)
    sim._m, sim._v = (np.pad(x, ((0, 2), (0, 0))) for x in (sim._m, sim._v))
    sim._t = np.pad(np.broadcast_to(sim._t, (u, 1)), ((0, 2), (0, 0)))
    stats['splits'] += 1
    stats['neutral'] += event['neutral']


def schedule(method, events, lane, start, target):
    """Separate search rounds from growth steps and reconcile cumulative statistics."""
    records = [[] for _ in range(201)]
    prev = 0
    for event in events:
        step = event['step']
        require(prev <= step <= 200 and step > 0, 'out-of-order step')
        records[step].append(event)
        prev = step
    totals = Counter()
    for k, block in enumerate(records):
        actions = [e.get('kind', 't1') for e in block]
        ns, nt, nm = (actions.count(a) for a in ('split', 't1', 'move'))
        require(actions == ['t1']*nt + ['split']*ns + ['move']*nm, 'invalid event order')
        require(nt <= 12 and (not nt or k % 10 == 0), 'T1 outside budget')
        require(nm <= 1 and (not nm or (method.endswith('2') and k > 120 and k % 10 == 0)),
                'unexpected relocation')
        growth = method.startswith('G') and 20 < k <= 120
        require(growth or not ns, 'split outside schedule')
        totals['split_count'] += ns
        totals['move_count'] += nm
        totals['t1_count'] += nt
        totals['neutral_count'] += sum(bool(e.get('neutral')) for e in block)
        count = start+totals['split_count'] if method.startswith('G') else target
        require(count == lane['counts'][k], 'face count differs from growth history')
        if growth:
            limit = start + (target-start)*(k-20)//100
            require(count <= limit, 'exceeded growth budget')
            totals['failed_rounds'] += count < limit
        for key in ('split_count', 'move_count', 't1_count', 'neutral_count', 'failed_rounds'):
            require(totals[key] == lane[key][k], key)
    return records


def frame(sim, lane, k):
    """Check array padding, coordinates, colors, topology budget and free coordinates."""
    n, v = len(sim.faces), len(sim.points)
    require(n == lane['counts'][k] and v == lane['vertices'][k] == 2*n+2
            and len(sim._edges) == 3*n+1, 'frame counts')
    require(not sim._violations(sim.points).any(), 'invalid frame')
    require(not lane['points'][k, v:].any() and not lane['colors'][k, n:].any(), 'nonzero padding')
    close(sim.points, lane['points'][k, :v], 'continuous trajectory')
    close(sim.colors, lane['colors'][k, :n], 'frame colors', 1e-8)
    close(sim.loss, lane['loss'][k], 'frame loss')
    fixed = (sim.points == 0) | (sim.points == sim.size)
    require(np.array_equal(fixed, sim.fixed) and fixed.all(axis=1).sum() == 4, 'corner constraint')
    sides = np.array([*np.sum(sim.points == 0, axis=0),
                      *np.sum(sim.points == sim.size, axis=0)]) - 2
    require(all(lane[key][k] == num for key, num in zip(('left', 'top', 'right', 'bottom'), sides))
            and lane['dof'][k] == 4*n-4-sides.sum(), 'boundary or degrees of freedom')


def verify(path, check_all=False, shapely=True):
    """Replay the shared prefix once, then carry both optimizer states across the fork."""
    stats = Counter(files=1)
    seed, target, start = map(int, path.stem.rsplit('_', 3)[1:])
    with np.load(path, allow_pickle=False) as archive:
        data = dict(archive)
    initial_faces = json.loads(data.pop('faces').item())
    events = json.loads(data.pop('events').item())
    image = data.pop('image') / 255.
    require(len(initial_faces) == len(events) == 4, 'missing arms')
    require(data['points'].shape == (4, 201, 2*target+2, 2)
            and data['colors'].shape == (4, 201, target, 3), 'wrong padded shapes')
    for name, values in data.items():
        require(values.shape[:2] == (4, 201) and np.isfinite(values).all(), name)
        require(np.array_equal(values[:2, :121], values[2:, :121]), 'different prefix '+name)
        if name.endswith('seconds'):
            require((np.diff(values) >= 0).all() and values.min() >= 0, name)
    close(sum(data[name] for name in TIMES), data['seconds'], 'total time')
    for arm in (0, 1):
        require(initial_faces[arm] == initial_faces[arm+2], 'different initial rings')
        prefix = [[e for e in events[i] if e['step'] <= 120] for i in (arm, arm+2)]
        require(prefix[0] == prefix[1], 'different event prefixes')
        base = initial(image, start if arm else target, seed)
        require(base.faces == initial_faces[arm], 'initial rings inconsistent with seed')
        for index in (arm, arm+2):
            method = METHODS[index]
            lane = {name: values[index] for name, values in data.items()}
            blocks = schedule(method, events[index], lane, start, target)
            sim = base
            for k in range(0 if index == arm else 121, 201):
                try:
                    if k:
                        sim.step()
                    for e in blocks[k]:
                        if e.get('kind') == 'split':
                            split(sim, e, stats, check_all)
                        else:
                            audit(sim, e, stats, trial_check(sim, e))
                    frame(sim, lane, k)
                    stats['frames replayed'] += 1
                    stats['multi-cut steps'] += sum(e.get('kind') == 'split' for e in blocks[k]) > 1
                    if shapely and k in (120, 200):
                        geometry(sim.points, sim.faces, image)
                        stats['Shapely checks'] += 1
                    if k == 120:
                        base = deepcopy(sim, {id(sim._energy): sim._energy})
                        stats['shared frames checked'] += 121
                        stats['unreached'] += len(sim.faces) < target
                except Exception as exc:
                    raise ValueError(f'{method} step {k}: {exc}') from exc
    return stats


def main():
    """Audit a directory or a single trial without editing its contents."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--all-candidates', action='store_true', help='Remeasure every non-finalist too')
    parser.add_argument('--no-shapely', action='store_true', help='Skip additional coverage samples')
    args = parser.parse_args()
    files = sorted(args.path.glob('*.npz')) if args.path.is_dir() else [args.path]
    if not files:
        parser.error('No NPZ archives found')
    total = Counter()
    with ProcessPoolExecutor(args.jobs) as pool:
        tasks = [pool.submit(verify, p, args.all_candidates, not args.no_shapely) for p in files]
        for path, task in zip(files, tasks):
            try:
                stats = task.result()
            except Exception as exc:
                raise SystemExit(f'FAIL {path.name}: {exc}') from exc
            print(f'PASS {path.name}: {dict(stats)}', flush=True)
            total.update(stats)
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
