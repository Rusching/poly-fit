"""Compare early and late repair rounds on identical progressive growth trajectories."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
from pathlib import Path
from time import perf_counter

import numpy as np

from allocation_trials import bands
from energy import load_library
from growth_trials import (COUNTERS, FORK, GEOMETRY, STEPS, TIMES, Experiment as GrowthTrial,
                           _json_bytes, fork, snapshot)
from repair import RepairSimulation
from topology_trials import time_budget
from trials import portrait


METHODS = 'ABCD'
COUNTS = (30, 80)
STARTS = (1, 8)
EARLY = range(26, 118, 13)
LATE = range(130, 201, 10)
REPAIRS = ('repair_rounds', 'repair_attempts', 'local_count', 'remote_count')


def corrected(sim, state, seed):
    """Retain every attempted repair, including rounds without a winning branch."""
    tick = perf_counter()
    event = sim.repair(seed)
    elapsed = perf_counter() - tick
    stats = {key: state[key] for key in TIMES + COUNTERS + REPAIRS}
    stats['repair_rounds'] += 1
    stats['repair_attempts'] += len(event['attempts'])
    if event['winner'] >= 0:
        chosen = event['attempts'][event['winner']]
        stats[chosen['mode'] + '_count'] += 1
    result = snapshot(sim, [*state['events'], event], stats)
    if result['dof'] != state['dof'] or result['count'] != state['count']:
        raise ValueError('纠错改变了面数或可动自由度')
    result['repair_seconds'] = state['repair_seconds'] + elapsed
    result['seconds'] += result['repair_seconds']
    return result


class Experiment(GrowthTrial):
    """Share the prefix through the first repair opportunity and fork again after growth."""

    def __init__(self, kind, image, count, seed, start):
        self.kind, self.image, self.count = kind, image, count
        self.seed, self.start = seed, start
        self.iteration, self.steps = 0, STEPS
        rgb = image / 255.
        tick = perf_counter()
        sim = RepairSimulation(rgb, start, seed, 'adam', .65)
        elapsed = perf_counter() - tick
        stats = dict.fromkeys(TIMES, 0.) | dict.fromkeys(COUNTERS + REPAIRS, 0)
        stats.update(init_seconds=elapsed, repair_seconds=0.)
        self.sims = [sim]
        self.initial_faces = [deepcopy(sim.faces) for _ in METHODS]
        self.states = [snapshot(sim, [], stats)] * 4

    def advance(self):
        """Use the original G1 update, then the scheduled correction on each active path."""
        if self.iteration >= self.steps:
            raise ValueError('已达到设置的总步数')
        step = self.iteration + 1
        if step == FORK+1:
            self.sims = [branch for sim in self.sims for branch in (sim, fork(sim))]
        stride = len(METHODS) // len(self.sims)
        states = []
        for sim, previous in zip(self.sims, self.states[::stride]):
            state = super()._advance('G1', sim, previous)
            state.update({k: previous[k] for k in REPAIRS + ('repair_seconds',)})
            state['seconds'] += state['repair_seconds']
            states.append(state)
        if step == EARLY.start:
            self.sims.append(fork(self.sims[0]))
            states.append(states[0])
        if step in EARLY:
            states[1] = corrected(self.sims[1], states[1], self.seed)
        if step in LATE:
            for i in (1, 3):
                states[i] = corrected(self.sims[i], states[i], self.seed)
        self.iteration = step
        self.states = [state for state in states for _ in range(len(METHODS)//len(states))]
        return self.states


def make_case(kind, count, seed, start, image=None):
    """Build the four paths using only the working RGB samples."""
    if kind == 'bands':
        image = bands()
    elif kind not in ('portrait', 'custom'):
        raise ValueError('未知实验图像')
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != 3 or min(image.shape[:2]) < 2):
        raise ValueError('需提供 H×W×3 uint8 工作图')
    if type(count) is not int or count not in COUNTS:
        raise ValueError('目标面数应为 30 或 80')
    if type(start) is not int or start not in STARTS:
        raise ValueError('起始面数应为 1 或 8')
    return Experiment(kind, image, count, seed, start)


def run_case(job):
    """Store full precision states and the ordered topology and repair records."""
    path, out, kind, count, seed, start = job
    image = portrait(path) if kind == 'portrait' else None
    case = make_case(kind, count, seed, start, image)
    shape = (len(METHODS), STEPS+1)
    points = np.zeros((*shape, 2*count+2, 2))
    colors = np.zeros((*shape, count, 3))
    traces = {k: np.empty(shape) for k in ('loss', 'seconds', 'repair_seconds') + TIMES}
    traces.update({k: np.empty(shape, np.int32)
                   for k in ('count',) + GEOMETRY + COUNTERS + REPAIRS})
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
        row.update({key+'120': traces[key][i, FORK] for key in GEOMETRY + REPAIRS})
        row.update({key: value[i, -1] for key, value in traces.items()})
        row.update(budget=budget, budget_step=t, budget_count=counts[i, t] if t >= 0 else '',
                   budget_loss=traces['loss'][i, t] if t >= 0 else '')
        rows.append(row)
    return rows


def main():
    """Batch the 30-face cases first, keeping all branches of a case in one process."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, help='384×512 portrait PLAB')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--starts', type=int, nargs='+', choices=STARTS, default=STARTS)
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
