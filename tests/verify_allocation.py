"""Replay A/D/E/F archives from seed without calling either topology optimizer."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import copy
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energy import _edges
from mesh import Simulation, _validator
from tests.verify_topology import adjacency, check_state, close, geometry, require, switched


def area(ring, points):
    """Use a local origin for thin polygons."""
    x, y = (points[ring] - points[ring[0]]).T
    return (x[:-1] @ y[1:] - y[:-1] @ x[1:]) * .5


def right_mass(edges, points, count, mid):
    """Integrate max(0, x-mid) dy independently on each oriented half-edge."""
    a, b, i, j = edges.T
    x, y = points[a].T
    u, v = points[b].T
    x, u = x-mid, u-mid
    pos = x.clip(0) + u.clip(0)
    crosses = (x*u < 0)
    pos[crosses] *= pos[crosses] / np.abs(x[crosses]-u[crosses])
    inside = j >= 0

    def sums(weights):
        return (np.bincount(i, weights, count)
                - np.bincount(j[inside], weights[inside], count))

    total = sums((x+u)*(v-y))
    right = sums(pos*(v-y))
    require(np.all(total > 0) and np.all(right >= -1e-7) and np.all(right <= total+1e-7),
            'invalid face area or half-image area')
    return (right/total).sum()


def same_cycle(ring, expected):
    """Compare oriented rings up to rotation."""
    k = ring.index(expected[0])
    require(ring[k:] + ring[:k] == expected, 'unexpected ring edit')


def chain(ring, start, end):
    """Collect the path opposite an oriented shared edge."""
    k = ring.index(start)
    path = ring[k:] + ring[:k]
    require(path[-1] == end, 'missing common edge')
    return path[1:-1]


def relocation(sim, event):
    """Check the seven-ring edit and integrate an intermediate merge-only mesh."""
    ids, uv = event['ids'], event['uv']
    require(len(set(ids)) == len(ids) == 7 and min(ids) >= 0 and max(ids) < len(sim.faces),
            'invalid relocation faces')
    a, b, c, d, s, x, y = ids
    u, v = uv
    old = sim.faces
    require(len(event['newFaces']) == 7, 'missing relocation rings')
    new = old.copy()
    for i, ring in zip(ids, event['newFaces']):
        new[i] = ring
    candidate = copy(sim._energy)
    candidate.edges = _edges(new)
    same_cycle(new[a], chain(old[a], v, u) + chain(old[b], u, v))
    lines = []
    for point, source, dest in ((u, c, x), (v, d, y)):
        require(point in old[source] and point not in new[source], 'source endpoint not released')
        same_cycle(new[source], [i for i in old[source] if i != point])
        ring = new[dest]
        same_cycle(old[dest], [i for i in ring if i != point])
        k = ring.index(point)
        p, q = ring[k-1], ring[(k+1) % len(ring)]
        require(old[s][old[s].index(p)-1] == q,
                'missing original cut edge')
        lines.append((p, q))
    same_cycle(old[s], chain(new[s], u, v) + chain(new[b], v, u))
    merged = old.copy()
    for i in (a, c, d):
        merged[i] = new[i]
    del merged[b]
    reduced = copy(sim._energy)
    reduced.edges = _edges(merged)
    reduced.nf -= 1
    merge_loss = reduced.evaluate(sim.points)[0]
    close(merge_loss-sim.loss, event['mergeCost'], 'real merge cost')
    return new, candidate, (lines, merge_loss)


def split_check(event, model, rings, points, colors, loss, merge):
    """Every trial of the new chord must stay on its two original edge segments."""
    lines, merge_loss = merge
    for point, (p, q) in zip(event['uv'], lines):
        d, r = points[q]-points[p], points[point]-points[p]
        t = (r @ d) / (d @ d)
        require(0 < t < 1, 'endpoint left the open segment')
        close(r, t*d, 'endpoint off original line', 1e-9)
    b, s = event['ids'][1], event['ids'][4]
    i, j = area(rings[b], points), area(rings[s], points)
    gain = i*j/(i+j)*np.sum((colors[b]-colors[s])**2)/(3*model.w*model.h)
    close(gain, merge_loss-loss, 'chord variance reduction')


def topology(sim, rings, model):
    """Validate every new connectivity once, before using its native arrays."""
    edges = model.edges
    require(len(rings) == model.nf and edges.shape == sim._energy.edges.shape, 'mesh count changed')
    uv = edges[:, :2]
    require(uv.max() < len(sim.points), 'vertex out of range')
    degree = np.bincount(uv.ravel(), minlength=model.nv)
    require(np.array_equal(degree, 3-sim.fixed.all(axis=1)), 'vertex lost or degree changed')
    frame = lambda e: set(map(tuple, e[e[:, 3] < 0, :2]))
    require(frame(edges) == frame(sim._energy.edges), 'boundary changed')
    adjacency(edges)
    flat = np.array([v for ring in rings for v in [len(ring), *ring]], np.int32)
    return flat, np.ascontiguousarray(uv)


def audit(sim, event, stats, check_trial=check_state):
    """Measure both seven-state traces against the whole image and commit only the winner."""
    uv, ids = event['uv'], event['ids']
    require(len(set(uv)) == len(uv) == 2 and min(uv) >= 0 and max(uv) < len(sim.points)
            and not sim.fixed[uv].any(), 'invalid free endpoints')
    require([sim.faces[i] for i in ids] == event['oldFaces'], 'event order or old rings')
    check_state(sim.points, sim.colors, sim.loss, event, event['before'])
    old, trial, k = event['oldTrace'], event['newTrace'], event['best']
    require(len(old) == len(trial) == 7 and 0 <= k <= 6 and event['before'] == old[0],
            'incorrect trial origin or budget')
    best = trial[k]['loss']
    close(best, min(s['loss'] for s in trial), 'best trial')
    require(min(s['loss'] for s in old) - best > 1e-12, 'acceptance threshold')
    if event.get('kind') == 'move':
        after, new, merge = relocation(sim, event)
        close(merge[1]-best, event['splitGain'], 'accepted split gain')
        stats['negative merge cost'] += event['mergeCost'] < 0
        stats['uphill move openings'] += int(trial[0]['loss'] > sim.loss)
        stats['moves'] += 1
    else:
        after, new = switched(sim.faces, sim._energy, event)
        merge = None
        stats['T1'] += 1
    flat, pairs = topology(sim, after, new)
    points = sim.points.copy()
    for model, rings, edges, states in ((sim._energy, sim._rings, sim._edges, old),
                                        (new, flat, pairs, trial)):
        for state in states:
            points[uv] = state['xy']
            require(np.all((points[uv] > 0) & (points[uv] < sim.size)), 'endpoint on frame')
            invalid = np.zeros(len(points), dtype=bool)
            _validator()(points, rings, model.nf, edges, len(edges), invalid)
            require(not invalid.any(), 'invalid trial mesh')
            loss, colors, _ = model.evaluate(points)
            check_trial(points, colors, loss, event, state)
            if merge and model is new:
                split_check(event, model, after, points, colors, loss, merge)
            stats['trace states'] += 1

    # The next continuous step must agree with a reset restricted to the two reused IDs.
    sim.faces, sim._energy, sim._rings, sim._edges = after, new, flat, pairs
    sim.points[uv] = trial[k]['xy']
    sim.loss, sim.colors, sim.gradient = new.evaluate(sim.points)
    sim._m[uv] = sim._v[uv] = 0
    if np.isscalar(sim._t):
        sim._t = np.full((len(sim.points), 1), sim._t, np.int64)
    sim._t[uv] = 0


def schedule(method, records, values, steps):
    """Check method eligibility and exact cumulative counters, including empty rounds."""
    blocks = [[] for _ in range(steps)]
    previous = 0
    for e in records:
        k = e['step']
        require(previous <= k < steps and k > 0 and k % 10 == 0, 'event outside search round')
        previous = k
        blocks[k].append(e)
    rounds = (np.arange(steps) % 10 == 0) & (np.arange(steps) > 0)
    moves = np.zeros(steps, int)
    for k, block in enumerate(blocks):
        kinds = [e.get('kind', 't1') for e in block]
        moves[k] = kinds.count('move')
        require(moves[k] <= 1 and (not moves[k] or kinds[-1] == 'move'), 'move must be last')
    t1 = np.array(list(map(len, blocks))) - moves
    for name, counts in (('scans', rounds*(method != 'A')), ('move_count', moves),
                         ('t1_count', t1), ('accepted', t1+moves)):
        require(np.array_equal(values[name], counts.cumsum()), name)
    move_tries = np.diff(values['move_attempts'], prepend=0)
    t1_tries = np.diff(values['attempts'], prepend=0) - move_tries
    for count, tries, allowed in ((moves, move_tries, 3 if method in 'EF' else 0),
                                  (t1, t1_tries, 12 if method in 'DF' else 0)):
        require(np.all((count <= tries) & (tries <= allowed*rounds)), 'attempt budget or method')
    total, search, move = [np.diff(values[n], prepend=0) for n in
                           ('seconds', 'exchange_seconds', 'move_seconds')]
    require(np.all((total >= search) & (search >= move) & (move >= 0)), 'invalid timing')
    return blocks


def verify(path, shapely=True):
    """Rebuild each trajectory using ordinary Adam steps and the stored ring edits."""
    stats = Counter(files=1)
    _, seed, count = path.stem.rsplit('_', 2)
    with np.load(path, allow_pickle=False) as archive:
        data = dict(archive)
    initial = json.loads(str(data.pop('faces')))
    events = json.loads(str(data.pop('events')))
    image = data.pop('image') / 255.
    points, colors = data.pop('points64'), data.pop('colors64')
    for name, arr in (('points', points), ('colors', colors)):
        require(np.array_equal(data.pop(name), arr.astype('f4')), name+' display rounding')
    n, steps = data['loss'].shape
    require(len(events) == n == 4 and steps > 0, 'missing arms or frames')
    for field in (points, colors, *data.values()):
        require(field.shape[:2] == (n, steps) and np.isfinite(field).all(), 'non-finite or bad shape')
        require(np.all(field[:, 0] == field[0, 0]), 'different initial values')
    for arm, method in enumerate('ADEF'):
        sim = Simulation(image, int(count), int(seed), 'adam', .65, strategy='local')
        require(sim.faces == initial, 'initial rings differ from seed')
        sizes = len(initial), len(sim.points), len(sim._edges)
        topology(sim, initial, sim._energy)
        values = {name: field[arm] for name, field in data.items()}
        blocks = schedule(method, events[arm], values, steps)
        first_move = next((i for i, x in enumerate(blocks) if x and x[-1].get('kind') == 'move'), -1)
        for k, block in enumerate(blocks):
            try:
                if k:
                    sim.step()
                for e in block:
                    audit(sim, e, stats)
                stats['mixed steps'] += int(len(block) > 1 and block[-1].get('kind') == 'move')
                require((len(sim.faces), len(sim.points), len(sim._edges)) == sizes, 'counts changed')
                require(not sim._violations(sim.points).any(), 'illegal end frame')
                close(sim.points, points[arm, k], 'continuous replay coordinates')
                close(sim.colors, colors[arm, k], 'frame colors', 1e-8)
                close(sim.loss, values['loss'][k], 'frame MSE')
                mass = right_mass(sim._energy.edges, sim.points, int(count), sim.size[0]/2)
                close(mass, values['right_count'][k], 'right-side distribution', 1e-6)
                if shapely and (k == steps-1 or k == first_move or (arm == k == 0)):
                    geometry(sim.points, sim.faces, image)
                    stats['Shapely checks'] += 1
                stats['frames'] += 1
            except Exception as exc:
                raise ValueError(f'{method} step {k}: {exc}') from exc
    return stats


def main():
    """Stop at the first mismatch and report the file, lane and iteration."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--no-shapely', action='store_true', help='Skip additional coverage samples')
    args = parser.parse_args()
    files = sorted(args.path.glob('*.npz')) if args.path.is_dir() else [args.path]
    if not files:
        parser.error('No NPZ archives found')
    total = Counter()
    with ProcessPoolExecutor(args.jobs) as pool:
        futures = [pool.submit(verify, path, not args.no_shapely) for path in files]
        for path, result in zip(files, futures):
            try:
                stats = result.result()
            except Exception as exc:
                raise SystemExit(f'FAIL {path.name}: {exc}') from exc
            print(f'PASS {path.name}: {dict(stats)}', flush=True)
            total.update(stats)
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
