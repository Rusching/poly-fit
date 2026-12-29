"""Matched random and growing partitions with a common refinement fork."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from allocation_trials import bands
from energy import load_library
from growth import GrowthSimulation
from topology_trials import INTERVAL, search, time_budget
from trials import portrait


METHODS = ('R1', 'G1', 'R2', 'G2')
COUNTS = (240, 80, 30)
STARTS = (1, 2, 4, 8)
WARMUP, FORK, STEPS = 20, 120, 200
TIMES = ('init_seconds', 'step_seconds', 't1_seconds', 'grow_seconds', 'move_seconds')
COUNTERS = ('t1_count', 'split_count', 'neutral_count', 'move_count', 'failed_rounds')
GEOMETRY = ('vertices', 'left', 'right', 'top', 'bottom', 'dof')


def snapshot(sim, events, stats):
    """Measure boundary occupancy and unconstrained scalar coordinates after each step."""
    count = len(sim.faces)
    points = sim.points
    corners = sim.fixed.all(axis=1)
    if (len(points) != 2*count+2 or len(sim._edges) != 3*count+1
            or corners.sum() != 4 or not np.isfinite(sim.loss)
            or sim._violations(points).any()):
        raise ValueError(f'第 {sim.iteration} 步未通过网格检查')
    free = points[~corners]
    left, top = (free == 0).sum(axis=0)
    right, bottom = (free == sim.size).sum(axis=0)
    return dict(points=points.copy(), colors=sim.colors.copy(), loss=sim.loss, events=events,
                count=count, vertices=len(points), left=int(left), right=int(right),
                top=int(top), bottom=int(bottom), dof=int((~sim.fixed[~sim.pinned]).sum()),
                seconds=sum(stats[k] for k in TIMES), **stats)


def fork(sim):
    """Copy Adam, the RNG and mutable mesh data, sharing read-only image integrals."""
    shared = (sim._energy, sim._square_prefix)
    return deepcopy(sim, {id(x): x for x in shared})


class Experiment:
    """Share each origin's trajectory up to step 120, then refine independently."""

    def __init__(self, image, count, seed, start):
        self.image, self.count, self.seed, self.start = image, count, seed, start
        self.steps, self.iteration = STEPS, 0
        self.sims, self.states = [], []
        rgb = image / 255.
        for n in (count, start):
            tick = perf_counter()
            sim = GrowthSimulation(rgb, n, seed, 'adam', .65)
            elapsed = perf_counter() - tick
            stats = dict.fromkeys(TIMES, 0.) | dict.fromkeys(COUNTERS, 0)
            stats['init_seconds'] = elapsed
            self.sims.append(sim)
            self.states.append(snapshot(sim, [], stats))
        self.initial_faces = [deepcopy(sim.faces) for sim in self.sims * 2]
        self.states *= 2

    def _advance(self, method, sim, previous):
        """Run one full step in the order Adam, T1, then splits or relocation."""
        stats = {k: previous[k] for k in TIMES + COUNTERS}
        tick = perf_counter()
        sim.step()
        stats['step_seconds'] += perf_counter() - tick
        step, events = sim.iteration, []
        if step % INTERVAL == 0:
            tick = perf_counter()
            _, events = search(sim, 'D', self.seed)
            stats['t1_seconds'] += perf_counter() - tick
            stats['t1_count'] += len(events)
            if step > FORK and method.endswith('2'):
                tick = perf_counter()
                move = sim.relocate(self.seed)
                stats['move_seconds'] += perf_counter() - tick
                if move is not None:
                    events.append(move)
                    stats['move_count'] += 1
        if method.startswith('G') and WARMUP < step <= FORK:
            target = self.start + (self.count-self.start)*(step-WARMUP)//(FORK-WARMUP)
            while len(sim.faces) < target:
                tick = perf_counter()
                split = sim.grow(self.seed)
                stats['grow_seconds'] += perf_counter() - tick
                if split is None:
                    stats['failed_rounds'] += 1
                    break
                events.append(split)
                stats['split_count'] += 1
                stats['neutral_count'] += int(split['neutral'])
        return snapshot(sim, events, stats)

    def advance(self):
        """Return four synchronized states, including the complete ordered event list."""
        if self.iteration >= self.steps:
            raise ValueError('已达到设置的总步数')
        if self.iteration == FORK:
            self.sims += [fork(sim) for sim in self.sims]
        states = [self._advance(method, sim, old)
                  for method, sim, old in zip(METHODS, self.sims, self.states)]
        self.iteration += 1
        self.states = states * 2 if self.iteration <= FORK else states
        return self.states


def make_case(kind, count, seed, start, image=None):
    """Construct a matched comparison from the working RGB image, without references."""
    if kind == 'bands':
        image = bands()
    elif kind not in ('portrait', 'custom'):
        raise ValueError('未知实验图像')
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != 3 or min(image.shape[:2]) < 2):
        raise ValueError('需提供 H×W×3 uint8 工作图')
    if type(count) is not int or count not in COUNTS:
        raise ValueError('目标面数应为 30、80 或 240')
    if type(start) is not int or start not in STARTS:
        raise ValueError('起始面数应为 1、2、4 或 8')
    return Experiment(image, count, seed, start)


def _json_bytes(value):
    """Store compact ASCII rather than a four-byte Unicode scalar in each archive."""
    return json.dumps(value, separators=(',', ':'), allow_nan=False).encode('ascii')


def run_case(job):
    """Archive all states without rounding coordinates or selected proposal traces."""
    path, out, kind, count, seed, start = job
    image = portrait(path) if kind == 'portrait' else None
    case = make_case(kind, count, seed, start, image)
    shape = (len(METHODS), STEPS+1)
    points = np.zeros((*shape, 2*count+2, 2))
    colors = np.zeros((*shape, count, 3))
    traces = {k: np.empty(shape) for k in ('loss', 'seconds') + TIMES}
    traces.update({k: np.empty(shape, np.int32) for k in ('count',) + GEOMETRY + COUNTERS})
    events = [[] for _ in METHODS]
    for k in range(STEPS+1):
        states = case.advance() if k else case.states
        for i, state in enumerate(states):
            points[i, k, :state['vertices']] = state['points']
            colors[i, k, :state['count']] = state['colors']
            events[i].extend(state['events'])
            for name, data in traces.items():
                data[i, k] = state[name]

    counts = traces.pop('count')
    np.savez_compressed(out / f'{kind}_{seed}_{count}_{start}.npz', image=case.image,
                        faces=_json_bytes(case.initial_faces), events=_json_bytes(events),
                        points=points, colors=colors, counts=counts, **traces)
    budget, indices = time_budget(traces['seconds'])
    rows = []
    for i, method in enumerate(METHODS):
        t = indices[i]
        row = dict(kind=kind, seed=seed, count=count, start=start, method=method,
                   faces0=counts[i, 0], faces120=counts[i, FORK], faces=counts[i, -1],
                   reached=int(counts[i, FORK] == count), loss0=traces['loss'][i, 0],
                   loss120=traces['loss'][i, FORK], seconds120=traces['seconds'][i, FORK])
        row.update({key+'120': traces[key][i, FORK] for key in GEOMETRY})
        row.update({key: value[i, -1] for key, value in traces.items()})
        row.update(budget=budget, budget_step=t, budget_count=counts[i, t] if t >= 0 else '',
                   budget_loss=traces['loss'][i, t] if t >= 0 else '')
        rows.append(row)
    return rows


def main():
    """Dispatch independent conditions while keeping each paired experiment serial."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, help='384×512 portrait PLAB')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--starts', type=int, nargs='+', choices=STARTS, default=(1, 8))
    parser.add_argument('--counts', type=int, nargs='+', choices=COUNTS, default=COUNTS)
    parser.add_argument('--seeds', type=int, nargs='+', default=(42, 0, 1, 2, 3))
    args = parser.parse_args()
    if args.jobs < 1 or min(args.seeds) < 0:
        parser.error('请输入正进程数和非负种子')
    if any(len(set(seq)) != len(seq) for seq in (args.seeds, args.starts, args.counts)):
        parser.error('起始面数、目标面数或种子不可重复')
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [(args.record, args.out, 'portrait', count, seed, start)
            for count in args.counts for seed in args.seeds for start in args.starts]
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
            print(*job[2:], *(f"{r['faces']}:{r['loss']:.7f}" for r in rows), flush=True)


if __name__ == '__main__':
    main()
