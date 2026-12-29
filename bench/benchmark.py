"""Fit the frozen cross-subject set, measure held-out lines and archive replay data."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import hashlib
import json
import os
from pathlib import Path
from statistics import mean, pstdev
import sys

import numpy as np
from PIL import Image

import growth_trials as growth
import reduce_trials as reduction
from energy import _edges, load_library
from topology_trials import time_budget
from trials import coverage

ROOT = Path(__file__).resolve().parents[1]
SEEDS = (42, 0, 1, 2, 3)
TARGETS = (30, 80, 240)
REPLAY = ('R', 'G', 'M2-240')
SOURCES = ('energy.cpp', 'energy.py', 'mesh_native.cpp', 'mesh.py', 't1.py',
           'relocate.py', 'growth.py', 'reduce.py', 'trials.py', 'topology_trials.py',
           'growth_trials.py', 'reduce_trials.py', 'bench/benchmark.py')


def reference(lines):
    """Place sample centers one pixel apart along each piecewise-linear trace."""
    points, normals = [], []
    for polyline in lines:
        line = np.asarray(polyline, float)
        delta = np.diff(line, axis=0)
        lengths = np.linalg.norm(delta, axis=1)
        if not len(lengths) or np.any(lengths <= 0):
            raise ValueError('Each reference segment must have positive length')
        ends = lengths.cumsum()
        distances = np.arange(.5, ends[-1], 1.)
        indices = np.searchsorted(ends, distances, side='right')
        along = distances - np.r_[0., ends[:-1]][indices]
        tangent = delta[indices]/lengths[indices, None]
        points.append(line[indices] + along[:, None]*tangent)
        normals.append(tangent[:, ::-1]*[-1., 1.])
    if not points or not any(map(len, points)):
        raise ValueError('Missing evaluation geometry')
    return np.vstack(points), np.vstack(normals)


def frame(state, rings):
    """Round colors for display only, retaining original coordinates and loss."""
    return dict(p=state['points'].tolist(), f=rings,
                c=np.clip(np.rint(state['colors']*255), 0, 255).astype(np.uint8).tolist(),
                loss=state['loss'], seconds=state['seconds'])


def solve(image, seed, target):
    """Collect entire 30-face runs and skip the relocation fork at higher targets."""
    if target == 30:
        case = reduction.make_case('custom', seed, image)
        methods = reduction.METHODS
    else:
        case = growth.make_case('custom', target, seed, 1, image)
        methods = ('R', 'G')
    traces = {name: [] for name in methods}
    checkpoints, frames = {}, {}
    for step in range(growth.STEPS + 1):
        if step > 0:
            if target == 30:
                case.advance()
            else:
                case.states = [case._advance(name, sim, old)
                               for name, sim, old in zip(growth.METHODS[:2], case.sims, case.states)]
                case.iteration += 1
        sims = case.sims if len(case.sims) != 4 else case.sims + case.sims[2:]
        for name, state, sim in zip(methods, case.states, sims):
            traces[name].append([state['count'], state['loss'], state['seconds']])
            show = seed == 42 and (step == growth.STEPS or (target == 30 and name in REPLAY))
            measure = step in (growth.FORK, growth.STEPS)
            if measure or show:
                rings = [list(map(int, face)) for face in sim.faces]
            if measure:
                checkpoints[name, step] = (state['points'], state['colors'], rings,
                                           state['failed_rounds'])
            if show:
                key = name if target == 30 else name + str(target)
                frames.setdefault(key, []).append(frame(state, rings))
    return traces, checkpoints, frames


def measure(item, seed, target, traces, checkpoints):
    """Score unrounded states after all candidate searches in this comparison."""
    ref = reference(item['lines'])
    timing = np.asarray(list(traces.values()))[:, :, 2]
    budget, indices = time_budget(timing)
    rows = []
    for (method, steps), at in zip(traces.items(), indices):
        scores = []
        for k in (growth.FORK, growth.STEPS):
            points, colors, rings, failures = checkpoints[method, k]
            scores.append(coverage(ref, points, colors, _edges(rings)))
        start, loss0, _ = steps[0]
        middle, loss120, seconds120 = steps[growth.FORK]
        faces, loss, seconds = steps[-1]
        rows.append(dict(id=item['id'], category=item['category'], difficulty=item['difficulty'],
                         seed=seed, target=target, method=method, start=start, faces120=middle,
                         faces=faces, reached=int(target == middle == faces), loss0=loss0,
                         loss120=loss120, loss=loss, coverage120=scores[0], coverage=scores[1],
                         seconds120=seconds120, seconds=seconds, budget=budget, budget_step=at,
                         budget_count=steps[at][0] if at >= 0 else '',
                         budget_loss=steps[at][1] if at >= 0 else '', failed_rounds=failures))
    return rows


def digest(data):
    """Use normalized JSON so indentation changes do not invalidate checkpoints."""
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode('utf-8')).hexdigest()


def code_version():
    """Invalidate checkpoints if solver sources or numerical runtimes change."""
    import scipy
    sources = [hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES]
    return digest([*sources, np.__version__, scipy.__version__, sys.version, TARGETS])


def save_json(path, obj):
    """Publish only fully serialized, finite checkpoints."""
    pending = path.with_suffix('.pending')
    pending.write_text(json.dumps(obj, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    pending.replace(path)


def execute(item, seed, cache, version):
    """Resume each image/seed separately, exporting the fixed demonstration seed."""
    name = item['id']
    path = ROOT / 'site' / 'gallery' / (name + '.png')
    with Image.open(path) as src:
        image = np.asarray(src.convert('RGB'))
    key = digest([item, image.shape, hashlib.sha256(image.tobytes()).hexdigest(), seed, version])
    archive = cache / f'{name}-{seed}.json'
    replay = cache / f'{name}.json'
    if archive.is_file():
        data = json.loads(archive.read_text(encoding='utf-8'))
        if data['key'] == key and (seed != 42 or (replay.is_file() and
                hashlib.sha256(replay.read_bytes()).hexdigest() == data['replay_hash'])):
            return data['rows'], True
    rows, traces, frames = [], {}, {}
    for target in TARGETS:
        paths, checkpoints, record = solve(image, seed, target)
        rows.extend(measure(item, seed, target, paths, checkpoints))
        traces[target] = paths
        frames.update(record)
    replay_hash = None
    if seed == 42:
        save_json(replay, frames)
        replay_hash = hashlib.sha256(replay.read_bytes()).hexdigest()
    save_json(archive, dict(key=key, rows=rows, traces=traces, replay_hash=replay_hash))
    return rows, False


def aggregates(rows):
    """Average within each image first and weight the image means equally."""
    groups = {}
    for r in rows:
        group = groups.setdefault((r['target'], r['method']), {})
        group.setdefault(r['id'], []).append(r)
    for (target, method), group in groups.items():
        valid = [[r for r in batch if r['reached']] for batch in group.values()]
        failures = sum(map(len, group.values())) - sum(map(len, valid))
        valid = [batch for batch in valid if batch]
        result = dict(target=target, method=method, images=len(valid), failures=failures)
        if valid:
            for key in ('loss', 'coverage', 'seconds'):
                result[key] = mean(mean(r[key] for r in batch) for batch in valid)
                result[key + '_sd'] = mean(pstdev(r[key] for r in batch) for batch in valid)
        yield result


def run(items, seeds, jobs, cache, output):
    """Schedule seeds in round-robin image order and write canonical CSV ordering."""
    cache.mkdir(parents=True, exist_ok=True)
    for name in ('energy', 'mesh_native'):
        load_library(name)
    version = code_version()
    slots = {}
    with ProcessPoolExecutor(jobs) as pool:
        work = {pool.submit(execute, item, seed, cache, version): (item['id'], seed)
                for seed in seeds for item in items}
        for done in as_completed(work):
            pair = work[done]
            slots[pair], cached = done.result()
            print(f'{len(slots)}/{len(work)}', *pair, 'cached' if cached else 'done', flush=True)
    rows = [r for item in items for seed in seeds for r in slots[item['id'], seed]]
    keys = {(r['id'], r['seed'], r['target'], r['method']) for r in rows}
    if len(keys) != len(rows) or len(rows) != 10*len(slots):
        raise ValueError('Incomplete or duplicated experiment')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8', newline='') as f:
        table = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        table.writeheader()
        table.writerows(rows)
    for result in aggregates(rows):
        print(json.dumps(result), flush=True)


def main():
    """Run from the repository root with python -m bench.benchmark."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / '.build' / 'ab')
    parser.add_argument('--csv', type=Path)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--seeds', type=int, nargs='+', default=SEEDS)
    parser.add_argument('--images', nargs='+')
    args = parser.parse_args()
    items = json.loads((ROOT / 'corpus' / 'manifest.json').read_text(encoding='utf-8'))
    if args.images:
        items = [item for item in items if item['id'] in args.images]
        if len(items) != len(args.images):
            parser.error('Unknown or repeated image ID')
    if len({item['id'] for item in items}) != len(items) or not items:
        parser.error('Manifest must contain unique images')
    for item in items:
        reference(item['lines'])
    if args.jobs < 1 or min(args.seeds) < 0 or len(set(args.seeds)) != len(args.seeds):
        parser.error('Use a positive job count and unique non-negative seeds')
    for var in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
        os.environ[var] = '1'
    full = len(items) == 12 and tuple(args.seeds) == SEEDS
    default = ROOT / 'site' / 'data' / 'results.csv' if full else args.cache / 'subset.csv'
    run(items, args.seeds, args.jobs, args.cache, args.csv or default)


if __name__ == '__main__':
    main()
