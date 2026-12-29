"""Six matched routes to 30 faces, starting from 1, 30, 80 or 240 cells."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
from pathlib import Path
from time import perf_counter

import numpy as np

from allocation_trials import bands
from energy import load_library
from growth_trials import (COUNTERS, FORK, GEOMETRY, STEPS, TIMES, WARMUP,
                           Experiment as GrowthTrial, _json_bytes, fork, snapshot)
from reduce import ReduceSimulation
from topology_trials import time_budget
from trials import portrait


METHODS = ('R', 'G', 'M1-80', 'M1-240', 'M2-80', 'M2-240')
TARGET = 30
DENSE = (80, 240)
MERGES = ('merge_count', 'merge_attempts')


def scheduled(start, step):
    """Round the absolute progress down before applying its direction."""
    elapsed = min(FORK, max(WARMUP, step)) - WARMUP
    change = abs(start-TARGET)*elapsed // (FORK-WARMUP)
    return start + change if start < TARGET else start - change


class Experiment(GrowthTrial):
    """Reuse the original R1/G1 paths and share both dense meshes through step 20."""

    def __init__(self, kind, image, seed):
        super().__init__(image, TARGET, seed, 1)
        self.kind = kind
        self.states = self.states[:2]
        rgb = image / 255.
        for n in DENSE:
            tick = perf_counter()
            sim = ReduceSimulation(rgb, n, seed, 'adam', .65)
            elapsed = perf_counter() - tick
            stats = dict.fromkeys(TIMES, 0.) | dict.fromkeys(COUNTERS, 0)
            stats['init_seconds'] = elapsed
            self.sims.append(sim)
            self.states.append(snapshot(sim, [], stats))
        for state in self.states:
            state.update(merge_seconds=0., merge_count=0, merge_attempts=0)
        self.states += self.states[2:]
        self.initial_faces = [deepcopy(sim.faces) for sim in self.sims + self.sims[2:]]

    def _advance_path(self, index, sim):
        """Apply Adam, T1 and then as many sequential edits as this step needs."""
        old = self.states[index]
        state = super()._advance('G1' if index == 1 else 'R1', sim, old)
        seconds = old['merge_seconds']
        merges, attempts = old['merge_count'], old['merge_attempts']
        if index >= 2 and WARMUP < sim.iteration <= FORK:
            target = scheduled(len(self.initial_faces[index]), sim.iteration)
            events = state['events']
            while len(sim.faces) > target:
                before = len(sim.faces)
                tick = perf_counter()
                event = sim.reduce_one(METHODS[index][:2], self.seed)
                seconds += perf_counter() - tick
                events.append(event)
                attempts += len(event['attempts'])
                accepted = event['winner'] >= 0
                if len(sim.faces) != before - int(accepted):
                    raise ValueError('合并结果与实有面数不一致')
                if not accepted:
                    state['failed_rounds'] += 1
                    break
                merges += 1
            if state['count'] != len(sim.faces):
                state = snapshot(sim, events, {key: state[key] for key in TIMES + COUNTERS})
        state.update(merge_seconds=seconds, merge_count=merges, merge_attempts=attempts)
        state['seconds'] += seconds
        return state

    def advance(self):
        """Fork both dense optimizers before step 21, preserving moments and RNG states."""
        if self.iteration >= self.steps:
            raise ValueError('已达到设置的总步数')
        if self.iteration == WARMUP:
            self.sims += [fork(sim) for sim in self.sims[2:]]
        states = [self._advance_path(i, sim) for i, sim in enumerate(self.sims)]
        self.iteration += 1
        self.states = states + states[2:] if self.iteration <= WARMUP else states
        return self.states


def make_case(kind, seed, image=None):
    """Build live or archived paths without passing evaluation geometry to any solver."""
    if kind == 'bands':
        image = bands()
    elif kind not in ('portrait', 'custom'):
        raise ValueError('未知实验图像')
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != 3 or min(image.shape[:2]) < 2):
        raise ValueError('需提供 H×W×3 uint8 工作图')
    return Experiment(kind, image, seed)


def summarize(kind, seed, counts, traces):
    """Report actual mesh sizes at fixed steps and at the common wall-time deadline."""
    budget, indices = time_budget(traces['seconds'])
    rows = []
    for i, method in enumerate(METHODS):
        t = indices[i]
        row = dict(kind=kind, seed=seed, method=method, start=counts[i, 0], count=TARGET,
                   faces0=counts[i, 0], loss0=traces['loss'][i, 0],
                   faces=counts[i, -1], reached=int(counts[i, FORK] == TARGET))
        for step in (WARMUP, FORK):
            row[f'faces{step}'] = counts[i, step]
            for key in ('loss', 'seconds') + GEOMETRY:
                row[f'{key}{step}'] = traces[key][i, step]
        row.update({key: value[i, -1] for key, value in traces.items()})
        row.update(budget=budget, budget_step=t, budget_count=counts[i, t] if t >= 0 else '',
                   budget_loss=traces['loss'][i, t] if t >= 0 else '')
        rows.append(row)
    return rows


def run_case(job):
    """Save the unrounded snapshots and every within-step event for a single seed."""
    path, out, kind, seed = job
    image = portrait(path) if kind == 'portrait' else None
    case = make_case(kind, seed, image)
    shape = (len(METHODS), STEPS+1)
    points = np.zeros((*shape, 2*max(DENSE)+2, 2))
    colors = np.zeros((*shape, max(DENSE), 3))
    traces = {k: np.empty(shape) for k in ('loss', 'seconds', 'merge_seconds') + TIMES}
    traces.update({k: np.empty(shape, np.int32)
                   for k in ('count',) + GEOMETRY + COUNTERS + MERGES})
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
    np.savez_compressed(out / f'{kind}_{seed}.npz', image=case.image,
                        faces=_json_bytes(case.initial_faces), events=_json_bytes(events),
                        points=points, colors=colors, counts=counts, **traces)
    return summarize(kind, seed, counts, traces)


def main():
    """Run independent seeds in separate processes and preserve the requested order."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, help='384×512 portrait PLAB')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--seeds', type=int, nargs='+', default=(42, 0, 1, 2, 3))
    args = parser.parse_args()
    if args.jobs < 1 or min(args.seeds) < 0 or len(set(args.seeds)) != len(args.seeds):
        parser.error('请输入正进程数和互不重复的非负种子')
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [(args.record, args.out, 'portrait', seed) for seed in args.seeds]
    for lib in ('energy', 'mesh_native'):
        load_library(lib)
    with ProcessPoolExecutor(args.jobs) as pool, (args.out / 'summary.csv').open(
            'w', newline='', encoding='utf-8') as stream:
        writer = None
        for rows in pool.map(run_case, jobs):
            if writer is None:
                writer = csv.DictWriter(stream, list(rows[0]))
                writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            print(rows[0]['seed'], *(f"{r['faces']}:{r['loss']:.7f}" for r in rows), flush=True)


if __name__ == '__main__':
    main()
