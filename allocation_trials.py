"""A/D/E/F trials of topology changes at fixed face and vertex counts."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from energy import load_library
from relocate import AllocationSimulation
from t1 import TopologySimulation
from topology_trials import INTERVAL, search, time_budget
from trials import check_start, coverage, portrait, portrait_reference


METHODS = 'ADEF'
COUNTS = {'portrait': (240, 80, 30), 'bands': (30,)}
TIMES = ('seconds', 'exchange_seconds', 'move_seconds')
COUNTERS = ('attempts', 'move_attempts', 'scans', 'accepted', 't1_count', 'move_count')


def bands():
    """Use a uniform left half and alternating high-contrast bands on the right."""
    widths = [9, 16, 6, 13, 20, 8, 11, 17, 7, 12, 9]
    palette = np.array([[255, 196, 53], [26, 48, 86]], np.uint8)
    image = np.empty((256, 256, 3), np.uint8)
    image[:, :128] = [34, 127, 124]
    image[:, 128:] = np.repeat(palette[np.arange(len(widths)) % 2], widths, axis=0)
    return image


def right_count(points, edges, width):
    """Integrate the fraction of each face inside the right half, including concave faces."""
    u, v, a, b = edges.T
    x = points[:, 0] - width/2
    left, right = np.minimum(x[u], x[v]), np.maximum(x[u], x[v])
    dy = points[v, 1] - points[u, 1]
    # Green's theorem: the area right of the cut is the integral of max(x,0) dy.
    # Straddling edges contribute a triangle instead of a full trapezoid.
    full = left + right
    part = np.where(left >= 0, full, 0.)
    crosses = (left < 0) & (right > 0)
    part[crosses] = right[crosses]**2 / (right[crosses]-left[crosses])
    internal = b >= 0
    ids = np.concatenate([a, b[internal]])

    def areas(twice_mean):
        flux = twice_mean * dy
        return np.bincount(ids, np.concatenate([flux, -flux[internal]]))

    return float(np.clip(areas(part) / areas(full), 0., 1.).sum())


def snapshot(sim, stats, events):
    """Measure the partition after solving, without changing any proposals."""
    return dict(points=sim.points.copy(), colors=sim.colors.copy(), loss=sim.loss,
                events=events, right_count=right_count(sim.points, sim._energy.edges,
                                                       sim.size[0]), **stats)


def validate_step(sim, events, start_loss, sizes):
    """Verify conserved counts and ordered strict gains before publishing a frame."""
    if (len(sim.faces), len(sim.points), len(sim._edges)) != sizes:
        raise ValueError('网格的面、顶点或边数发生变化')
    if not np.isfinite(sim.loss) or sim._violations(sim.points).any():
        raise ValueError('网格未通过合法性检查')
    last = start_loss
    for event in events:
        if event['step'] != sim.iteration or event['before']['loss'] != last:
            raise ValueError('事件次序与全局优化轨迹不一致')
        last = event['newTrace'][event['best']]['loss']
        if last >= min(s['loss'] for s in event['oldTrace']) - 1e-12:
            raise ValueError('事件未通过严格改善检查')
    if last != sim.loss:
        raise ValueError('事件末态和本步末态不一致')


class Experiment:
    """Run the two original controls and two allocation policies from identical inputs."""

    def __init__(self, image, count, seed, steps):
        self.image = image
        self.seed = seed
        self.steps = steps
        self.iteration = 0
        rgb = image/255.
        self.sims = []
        for method in METHODS:
            solver = TopologySimulation if method in 'AD' else AllocationSimulation
            sim = solver(rgb, count, seed, 'adam', .65)
            if self.sims:
                check_start(self.sims[0], sim)
                if not np.array_equal(self.sims[0]._energy.prefix, sim._energy.prefix):
                    raise ValueError('初始 RGB 样本不一致')
            self.sims.append(sim)
        first = self.sims[0]
        self.initial_faces = [ring.copy() for ring in first.faces]
        self.sizes = (len(first.faces), len(first.points), len(first._edges))
        stats = dict.fromkeys(TIMES, 0.) | dict.fromkeys(COUNTERS, 0)
        self.states = [snapshot(sim, stats, []) for sim in self.sims]

    def advance(self):
        """Apply continuous optimization, then T1, then at most one reallocation."""
        if self.iteration >= self.steps:
            raise ValueError('已达到设置的总步数')
        states = []
        for method, sim, previous in zip(METHODS, self.sims, self.states):
            stats = {k: previous[k] for k in TIMES + COUNTERS}
            events = []
            start = perf_counter()
            sim.step()
            loss = sim.loss
            if method != 'A' and sim.iteration % INTERVAL == 0:
                search_start = perf_counter()
                stats['scans'] += 1
                if method in 'DF':
                    tried, events = search(sim, 'D', self.seed)
                    stats['attempts'] += tried
                    stats['t1_count'] += len(events)
                if method in 'EF':
                    move_start = perf_counter()
                    change = sim.relocate(self.seed)
                    stats['move_seconds'] += perf_counter() - move_start
                    stats['move_attempts'] += sim.last_attempts
                    stats['attempts'] += sim.last_attempts
                    if change is not None:
                        events.append(change)
                        stats['move_count'] += 1
                stats['exchange_seconds'] += perf_counter() - search_start
                stats['accepted'] += len(events)
            stats['seconds'] += perf_counter() - start
            validate_step(sim, events, loss, self.sizes)
            states.append(snapshot(sim, stats, events))
        self.states = states
        self.iteration += 1
        return states


def make_case(kind, count, seed, steps, image=None):
    """Build a live or offline experiment from a shared uint8 source."""
    if kind == 'bands':
        image = bands()
    elif kind not in ('portrait', 'custom'):
        raise ValueError('未知实验图像')
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != 3 or min(image.shape[:2]) < 2):
        raise ValueError('需提供 H×W×3 uint8 工作图')
    if type(steps) is not int or steps < 1:
        raise ValueError('步数需为正整数')
    return Experiment(image, count, seed, steps)


def run_case(job):
    """Write both display and full-precision archives, plus comparable endpoints."""
    path, out, kind, count, seed, steps = job
    image = portrait(path) if kind == 'portrait' else None
    case = make_case(kind, count, seed, steps, image=image)
    shape = (4, steps+1)
    points = np.empty((*shape, case.sizes[1], 2))
    colors = np.empty((*shape, count, 3))
    traces = {k: np.empty(shape) for k in TIMES + ('loss', 'right_count')}
    traces.update({k: np.empty(shape, np.int32) for k in COUNTERS})
    events = [[] for _ in METHODS]
    for k in range(steps+1):
        states = case.advance() if k else case.states
        for side, state in enumerate(states):
            points[side, k] = state['points']
            colors[side, k] = state['colors']
            events[side].extend(state['events'])
            for key, data in traces.items():
                data[side, k] = state[key]
    np.savez(out / f'{kind}_{seed}_{count}.npz', image=case.image,
             faces=json.dumps(case.initial_faces), events=json.dumps(events, allow_nan=False),
             points=points.astype(np.float32), colors=colors.astype(np.float32),
             points64=points, colors64=colors, **traces)

    reference = portrait_reference(case.image/255.) if kind == 'portrait' else None
    budget, indices = time_budget(traces['seconds'])
    rows = []
    for side, (method, sim) in enumerate(zip(METHODS, case.sims)):
        index = indices[side]
        score = '' if reference is None else coverage(reference, sim.points, sim.colors,
                                                       sim._energy.edges)
        row = dict(kind=kind, seed=seed, count=count, method=method, steps=steps,
                   faces0=count, faces=len(sim.faces), vertices0=case.sizes[1],
                   vertices=len(sim.points), loss0=traces['loss'][side, 0],
                   right_count0=traces['right_count'][side, 0])
        row.update({key: val[side, -1] for key, val in traces.items()})
        row.update(budget=budget, budget_step=index, budget_loss=traces['loss'][side, index],
                   coverage=score)
        rows.append(row)
    return rows


def main():
    """Parallelize independent conditions, keeping each quartet sequential."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, nargs='?', help='384×512 portrait PLAB')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--steps', type=int, default=200)
    parser.add_argument('--seeds', type=int, nargs='+', default=[42, 0, 1, 2, 3])
    parser.add_argument('--kind', choices=COUNTS)
    args = parser.parse_args()
    if args.kind != 'bands' and not args.record:
        parser.error('人像实验需提供 PLAB 路径')
    if (args.jobs < 1 or args.steps < 1 or min(args.seeds) < 0
            or len(set(args.seeds)) != len(args.seeds)):
        parser.error('请输入正进程数、正步数和互不重复的非负种子')
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [(args.record, args.out, kind, count, seed, args.steps)
            for kind in ([args.kind] if args.kind else COUNTS)
            for count in COUNTS[kind] for seed in args.seeds]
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
