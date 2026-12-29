"""Synchronized fixed-topology and three T1 policies, with measured trajectories."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from energy import load_library
from t1 import TopologySimulation
from trials import (check_start, coverage, diagonal, line_reference, portrait,
                    portrait_reference)


METHODS = 'ABCD'
COUNTS = {'portrait': (240, 80, 30), 'line': (10,), 'circle': (30,), 'four': (4,)}
INTERVAL = 10
LIMIT = 12


def circle():
    """Black disk in a white field, sampled at pixel centers."""
    y, x = np.indices((256, 256)) - 127.5
    white = x*x + y*y >= 80**2
    return np.repeat(white[..., None], 3, axis=2).astype(np.uint8) * 255


def four_regions():
    """Return four colored wedges and a mesh with the opposite central adjacency."""
    y, x = np.indices((256, 256)) + .5
    span = 88 * np.minimum(y, 256 - y) / 128
    labels = np.where(x < span, 0, np.where(x > 256-span, 1, np.where(y < 128, 2, 3)))
    palette = np.array([[14, 112, 126], [249, 168, 51], [30, 43, 80], [237, 86, 88]], np.uint8)
    points = np.array([[0, 0], [256, 0], [256, 256], [0, 256], [128, 122], [128, 134]], float)
    faces = [[0, 4, 5, 3], [2, 5, 4, 1], [1, 4, 0], [3, 5, 2]]
    return palette[labels], (points, faces)


def candidates(sim, method, seed):
    """Rank short edges first, then sample without replacement in C and D."""
    edges = [tuple(sorted(pair)) for pair in sim.eligible()]
    if not edges:
        return []
    u, v = np.asarray(edges, dtype=int).T
    lengths = np.linalg.norm(sim.points[u] - sim.points[v], axis=1)
    shorts = np.flatnonzero(lengths < 1.)
    ranked = shorts[np.argsort(lengths[shorts], kind='stable')]
    if method == 'B':
        return [edges[k] for k in ranked[:LIMIT]]
    # The stream is independent of earlier search decisions and vertex updates.
    stream = np.random.SeedSequence(seed, spawn_key=(1, sim.iteration))
    rng = np.random.default_rng(stream)
    priority = ranked[:LIMIT//2]
    remaining = np.delete(np.arange(len(edges)), priority)
    order = np.concatenate((priority, rng.permutation(remaining)))
    return [edges[k] for k in order[:LIMIT]]


def search(sim, method, seed):
    """Apply accepted moves immediately. Each trial checks the current neighborhood."""
    events = []
    attempts = 0
    for u, v in candidates(sim, method, seed):
        if method == 'B' and np.linalg.norm(sim.points[u] - sim.points[v]) >= 1.:
            continue
        attempts += 1
        event = sim.exchange(int(u), int(v), trials=6 if method == 'D' else 0)
        if event is not None:
            events.append(event)
    return attempts, events


def _state(sim, seconds=0., exchange_seconds=0., attempts=0, scans=0, events=None):
    """Copy the dynamic state after all exchanges at this iteration."""
    return dict(points=sim.points.copy(), colors=sim.colors.copy(), loss=sim.loss,
                seconds=seconds, exchange_seconds=exchange_seconds, attempts=attempts,
                scans=scans, events=events or [])


class Experiment:
    """Four independent optimizers sharing only their input and fixed settings."""

    def __init__(self, image, initial, count, seed, steps):
        self.image = image
        self.seed = seed
        self.steps = steps
        self.iteration = 0
        rgb = image/255.
        self.sims = []
        for _ in METHODS:
            mesh = None
            if initial is not None:
                p, f = initial
                mesh = p.copy(), [ring.copy() for ring in f]
            sim = TopologySimulation(rgb, count, seed, 'adam', .65, initial=mesh)
            if self.sims:
                check_start(self.sims[0], sim)
                if not np.array_equal(self.sims[0]._energy.prefix, sim._energy.prefix):
                    raise ValueError('四组起点图像不一致')
            self.sims.append(sim)
        self.initial_faces = [ring.copy() for ring in self.sims[0].faces]
        self.states = [_state(sim) for sim in self.sims]

    def advance(self):
        """Time optimization and search only. Publish complete, validated steps."""
        if self.iteration >= self.steps:
            raise ValueError('已达到设置的总步数')
        states = []
        for method, sim, previous in zip(METHODS, self.sims, self.states):
            seconds = previous['seconds']
            exchange_seconds = previous['exchange_seconds']
            attempts, scans = previous['attempts'], previous['scans']
            events = []
            start = perf_counter()
            sim.step()
            if method != 'A' and sim.iteration % INTERVAL == 0:
                exchange_start = perf_counter()
                scans += 1
                tried, events = search(sim, method, self.seed)
                attempts += tried
                exchange_seconds += perf_counter() - exchange_start
            seconds += perf_counter() - start
            if (sim.iteration != self.iteration+1 or not np.isfinite(sim.loss)
                    or sim._violations(sim.points).any()):
                raise ValueError(f'{method} 第 {self.iteration+1} 步未通过网格检查')
            states.append(_state(sim, seconds, exchange_seconds, attempts, scans, events))
        self.states = states
        self.iteration += 1
        return states


def make_case(kind, count, seed, steps, image=None):
    """Build a live or offline comparison without exposing target geometry to the solver."""
    initial = None
    if kind == 'four':
        if count != 4:
            raise ValueError('四区域对照需要恰好 4 个面')
        image, initial = four_regions()
    elif kind == 'circle':
        image = circle()
    elif kind == 'line':
        image = diagonal()
    elif kind not in ('portrait', 'custom'):
        raise ValueError('未知实验图像')
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != 3 or min(image.shape[:2]) < 2):
        raise ValueError('需提供 H×W×3 uint8 工作图')
    if type(steps) is not int or steps < 1:
        raise ValueError('步数需为正整数')
    return Experiment(image, initial, count, seed, steps)


def reference_for(kind, image):
    """Create test-only reference points after all optimization steps."""
    if kind == 'portrait':
        return portrait_reference(image/255.)
    if kind == 'line':
        return line_reference()
    if kind == 'circle':
        a = np.linspace(0, 2*np.pi, 512, endpoint=False)
        normals = np.column_stack([np.cos(a), np.sin(a)])
        return 128 + 80*normals, normals
    return None


def time_budget(seconds):
    """Compare the last completed step affordable by the fastest final run."""
    budget = float(seconds[:, -1].min())
    return budget, [int(np.searchsorted(row, budget, side='right'))-1 for row in seconds]


def run_case(job):
    """Write full traces and return one endpoint summary per method."""
    path, out, kind, count, seed, steps = job
    image = portrait(path) if kind == 'portrait' else None
    experiment = make_case(kind, count, seed, steps, image=image)
    shape = (4, steps+1)
    points = np.empty((*shape, *experiment.sims[0].points.shape))
    colors = np.empty((*shape, count, 3))
    traces = {k: np.empty(shape) for k in ('seconds', 'exchange_seconds', 'loss')}
    traces.update({k: np.empty(shape, np.int32) for k in ('attempts', 'scans', 'accepted')})
    events = [[] for _ in METHODS]
    for k in range(steps+1):
        states = experiment.advance() if k else experiment.states
        for side, state in enumerate(states):
            points[side, k] = state['points']
            colors[side, k] = state['colors']
            events[side].extend(state['events'])
            for key, data in traces.items():
                data[side, k] = len(events[side]) if key == 'accepted' else state[key]

    np.savez(out / f'{kind}_{seed}_{count}.npz', image=experiment.image,
             faces=json.dumps(experiment.initial_faces), events=json.dumps(events, allow_nan=False),
             points=points.astype(np.float32), colors=colors.astype(np.float32),
             points64=points, colors64=colors, **traces)
    reference = reference_for(kind, experiment.image)
    budget, indices = time_budget(traces['seconds'])
    rows = []
    for side, (method, sim) in enumerate(zip(METHODS, experiment.sims)):
        index = indices[side]
        score = '' if reference is None else coverage(reference, sim.points, sim.colors,
                                                       sim._energy.edges)
        row = dict(kind=kind, seed=seed, count=count, method=method, steps=steps,
                   loss0=traces['loss'][side, 0])
        row.update({key: values[side, -1] for key, values in traces.items()})
        row.update(budget=budget, budget_step=index, budget_loss=traces['loss'][side, index],
                   coverage=score)
        rows.append(row)
    return rows


def main():
    """Run independent conditions in parallel. Each condition times its four paths serially."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, nargs='?', help='384×512 portrait PLAB')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--steps', type=int, default=200)
    parser.add_argument('--seeds', type=int, nargs='+', default=[42, 0, 1, 2, 3])
    parser.add_argument('--kind', choices=COUNTS)
    args = parser.parse_args()
    if args.kind in (None, 'portrait') and not args.record:
        parser.error('人像实验需提供 PLAB 路径')
    if (args.jobs < 1 or args.steps < 1 or min(args.seeds) < 0
            or len(set(args.seeds)) != len(args.seeds)):
        parser.error('请输入正进程数、正步数和互不重复的非负种子')
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [(args.record, args.out, kind, count, seed, args.steps)
            for kind in ([args.kind] if args.kind else COUNTS)
            for count in COUNTS[kind]
            for seed in ([42] if kind == 'four' else args.seeds)]
    for lib in ('energy', 'mesh_native'):
        load_library(lib)
    with ProcessPoolExecutor(args.jobs) as pool, (args.out / 'summary.csv').open(
            'w', newline='', encoding='utf-8') as stream:
        writer = None
        for job, rows in zip(jobs, pool.map(run_case, jobs)):
            if writer is None:
                writer = csv.DictWriter(stream, list(rows[0]))
                writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            print(*job[2:5], *(f"{row['loss']:.7f}" for row in rows), flush=True)


if __name__ == '__main__':
    main()
