"""Record ordered trial losses and the meshes surrounding individual edits."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

from bench.benchmark import ROOT, frame
from energy import load_library
from growth import GrowthSimulation
from growth_trials import FORK, STEPS, WARMUP
from reduce import ReduceSimulation
from reduce_trials import scheduled
from topology_trials import INTERVAL, search


def mesh(sim, *, display=False):
    """Freeze face rings and positions before the next solver mutation."""
    state = dict(points=sim.points.round(3) if display else sim.points, colors=sim.colors,
                 loss=sim.loss, seconds=0)
    snapshot = frame(state, [list(map(int, ring)) for ring in sim.faces])
    del snapshot['seconds']
    return snapshot


def verify(sim, stored):
    """Reject a replay that diverges from any original untimed full-step state."""
    actual = mesh(sim)
    for field, value in actual.items():
        if value != stored[field]:
            raise ValueError(f'Step {sim.iteration} diverged in {field}')


def edit(sim, seed, growing):
    """Observe a single transaction, before any additional edit at the same step."""
    before = mesh(sim, display=True)
    if growing:
        event = sim.grow(seed)
        if event is None:
            raise ValueError('Expected a legal split in the frozen benchmark')
        finalists = event['finalists']
        winner = next(i for i, f in enumerate(finalists) if f['index'] == event['chosen'])
        trials = [[t[-1] for t in f['trace']] for f in finalists]
        best, uv = event['best'], event['uv']
    else:
        event = sim.reduce_one('M2', seed)
        winner = event['winner']
        if winner < 0:
            raise ValueError('Expected a legal merge in the frozen benchmark')
        selected = event['attempts'][winner]
        trials = [[t['loss'] for t in a['trace']] for a in event['attempts']]
        best, uv = selected['best'], selected['uv']
    after = mesh(sim, display=True)
    seam = [(after if growing else before)['p'][i] for i in uv]
    if abs(trials[winner][best]-after['loss']) > 1e-12:
        raise ValueError('Recorded local choice differs from accepted RGB loss')
    return dict(step=sim.iteration, before=before, after=after, seam=seam,
                trials=trials, winner=winner, best=best)


def record(image, name, frames):
    """Keep the benchmark ordering of Adam, T1, and individual scheduled edits."""
    seed = 42
    growing = name == 'G'
    start = 1 if growing else 240
    solver = GrowthSimulation if growing else ReduceSimulation
    sim = solver(image / 255., start, seed, 'adam', .65)
    verify(sim, frames[0])
    events = []
    for step in range(1, STEPS + 1):
        sim.step()
        if step % INTERVAL == 0:
            search(sim, 'D', seed)
        if WARMUP < step <= FORK:
            for _ in range(abs(scheduled(start, step) - len(sim.faces))):
                events.append(edit(sim, seed, growing))
        verify(sim, frames[step])
    if len(frames) != STEPS+1 or len(events) != abs(30-start):
        raise ValueError(f'Unexpected benchmark length for {name}')
    return events


def encode(events):
    """Produce compact browser-readable gzip without platform paths or timestamps."""
    raw = json.dumps(events, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return gzip.compress(raw, compresslevel=6, mtime=0)


def export(job):
    """Only publish a file after both paths match the benchmark."""
    image_id, cache, out = job
    with Image.open(ROOT / 'site' / 'gallery' / f'{image_id}.png') as src:
        image = np.array(src.convert('RGB'))
    stored = json.loads((cache / f'{image_id}.json').read_text(encoding='utf-8'))
    paths = {name: record(image, name, stored[name]) for name in ('G', 'M2-240')}
    payload = encode(paths)
    (out / f'{image_id}-edits.pf').write_bytes(payload)
    return image_id, len(payload)


def main():
    """Rerun only the displayed paths after the A/B experiment has completed."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / '.build' / 'ab')
    parser.add_argument('--out', type=Path, default=ROOT / 'site' / 'data')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--images', nargs='+')
    args = parser.parse_args()
    items = json.loads((ROOT / 'corpus' / 'manifest.json').read_text(encoding='utf-8'))
    names = [item['id'] for item in items]
    if args.images:
        if not set(args.images) <= set(names) or len(set(args.images)) != len(args.images):
            parser.error('Unknown or repeated image ID')
        names = args.images
    if args.jobs < 1:
        parser.error('Expected a positive job count')
    for var in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
        os.environ[var] = '1'
    args.out.mkdir(parents=True, exist_ok=True)
    for lib in ('energy', 'mesh_native'):
        load_library(lib)
    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = [(name, args.cache, args.out) for name in names]
        for name, size in pool.map(export, jobs):
            print(f'{name} verified and exported ({size} bytes)', flush=True)


if __name__ == '__main__':
    main()
