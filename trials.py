"""Paired, fixed-budget comparisons of the two geometry strategies."""
import argparse
import base64
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
import struct
from time import perf_counter

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates

from energy import load_library
from mesh import Simulation


SIZES = {'A': (512, 384), 'B': (256, 256)}
COUNTS = {'A': (30, 80, 240, 1000), 'B': (2, 5, 10, 20)}
STRATEGIES = ('group', 'local')
LUMA = np.array([.299, .587, .114])
FRAMES = 501


def portrait(path):
    """Read the original working RGB samples without resizing or rendering."""
    with path.open('rb') as stream:
        magic, size = struct.unpack('<4sI', stream.read(8))
        if magic != b'PLB1' or size > 6_000_000:
            raise ValueError('需要 PLB1 记录')
        config = json.loads(stream.read(size))['config']
    if (config['height'], config['width']) != SIZES['A']:
        raise ValueError('人像实验需要原始 384×512 工作图记录')
    rgb = base64.b64decode(config['rgb'], validate=True)
    return np.frombuffer(rgb, np.uint8).reshape(*SIZES['A'], 3)


def line_reference():
    """Sample the ideal diagonal at each row center, in working pixels."""
    h, w = SIZES['B']
    y = np.arange(h) + .5
    slope = .63 * w / h
    points = np.column_stack([.85 * w - slope * y, y])
    normal = np.array([1., slope]) / np.hypot(1., slope)
    return points, np.broadcast_to(normal, points.shape)


def diagonal():
    """Build the two-tone target with a pixel-center sampling rule."""
    points, _ = line_reference()
    white = np.arange(SIZES['B'][1]) + .5 >= points[:, :1]
    return np.repeat(white[..., None], 3, axis=2).astype(np.uint8) * 255


def portrait_reference(image):
    """Reuse the baseline's face-region gradient maxima only for evaluation."""
    dy, dx = np.gradient(gaussian_filter(image @ LUMA, 2.))
    mag = np.hypot(dx, dy)
    ny, nx = dy/(mag+1e-12), dx/(mag+1e-12)
    y, x = np.indices(mag.shape)
    box = (x >= 85) & (x < 300) & (y >= 115) & (y < 308)
    peaks = box & (mag >= np.percentile(mag[box], 90))
    for sign in (1, -1):
        peaks &= mag >= map_coordinates(mag, [y+sign*ny, x+sign*nx], order=1)
    return (np.column_stack([x[peaks]+.5, y[peaks]+.5]),
            np.column_stack([nx[peaks], ny[peaks]]))


def coverage(reference, points, colors, edges):
    """Count each target point once, even if several visible segments match."""
    q, normals = reference
    visible = np.zeros(len(q), dtype=bool)
    luma = colors @ LUMA
    a, b, i, j = edges.T
    keep = (j >= 0) & (np.abs(luma[i]-luma[j]) >= .08)
    angle = np.sin(np.deg2rad(20))
    lo, hi = q.min(axis=0)-2., q.max(axis=0)+2.
    keep &= ((np.minimum(points[a], points[b]) <= hi).all(axis=1)
             & (np.maximum(points[a], points[b]) >= lo).all(axis=1))
    for start, end in zip(points[a[keep]], points[b[keep]]):
        u = end-start
        length = np.linalg.norm(u)
        u /= length
        d = q-start
        offset = d-np.clip(d @ u, 0, length)[:, None]*u
        visible |= (np.abs(normals @ u) <= angle) & ((offset*offset).sum(axis=1) <= 4)
    return float(visible.mean())


def check_start(group, local):
    """Fail a pair immediately if any part of its initial state differs."""
    if group.faces != local.faces or group.loss != local.loss:
        raise ValueError('初始拓扑或 MSE 不一致')
    for attr in ('points', 'colors', 'gradient'):
        if not np.array_equal(getattr(group, attr), getattr(local, attr)):
            raise ValueError(f'初始 {attr} 不一致')


def spans_height(sim):
    """For a two-cell mesh, can the divider reach both ends of the target?"""
    edges = sim._energy.edges
    a, b = edges[edges[:, 3] >= 0, :2][0]
    return int(set(sim.points[[a, b], 1]) == {0, sim.size[1]})


def run_pair(job):
    """Run both trajectories and save synchronized frames for a single seed."""
    out, case, seed, count = job
    image = np.fromfile(out / f'{case}.rgb', np.uint8).reshape(*SIZES[case], 3)/255.
    reference = portrait_reference(image) if case == 'A' else line_reference()
    sims = [Simulation(image, count, seed, 'adam', .65, strategy=s) for s in STRATEGIES]
    check_start(*sims)
    top_bottom = spans_height(sims[0]) if count == 2 else ''
    points = np.empty((2, FRAMES, *sims[0].points.shape), np.float32)
    colors = np.empty((2, FRAMES, count, 3), np.float32)
    loss = np.empty((2, FRAMES))
    rows = []
    for side, sim in enumerate(sims):
        row = dict(case=case, seed=seed, count=count, strategy=STRATEGIES[side],
                   top_bottom=top_bottom)
        frozen = ~sim.fixed.all(axis=1)
        movable = frozen.sum()
        seconds = 0.
        for k in range(FRAMES):
            if k:
                start = perf_counter()
                sim.step()
                seconds += perf_counter()-start
            if sim._violations(sim.points).any() or not np.isfinite(sim.loss):
                raise ValueError(f'{case} {seed} {count} {STRATEGIES[side]} 第 {k} 步非法')
            if 151 <= k <= 200:
                frozen &= (sim.delta == 0).all(axis=1)
            if k in (0, 200, 500):
                row[f'loss{k}'] = sim.loss
                row[f'cover{k}'] = coverage(reference, sim.points, sim.colors, sim._energy.edges)
            points[side, k] = sim.points
            colors[side, k] = sim.colors
            loss[side, k] = sim.loss
        row.update(frozen=int(frozen.sum()), fraction=float(frozen.sum()/movable), seconds=seconds)
        rows.append(row)
    np.savez(out / f'{case}_{seed}_{count}.npz', points=points, colors=colors, loss=loss,
             faces=json.dumps(sims[0].faces, separators=(',', ':')))
    return rows


def main():
    """Evaluate independent pairs in parallel and write a row per strategy."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, nargs='?', help='384×512 portrait PLAB')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--seeds', type=int, nargs='+', default=[42, 0, 1, 2, 3])
    parser.add_argument('--case', choices=COUNTS)
    args = parser.parse_args()
    if args.case != 'B' and not args.record:
        parser.error('实验 A 需要指定人像 PLAB 路径')
    if args.jobs < 1 or min(args.seeds) < 0 or len(set(args.seeds)) < len(args.seeds):
        parser.error('进程数须为正整数，随机种子须为互不重复的非负整数')
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for case in ([args.case] if args.case else COUNTS):
        rgb = portrait(args.record) if case == 'A' else diagonal()
        rgb.tofile(args.out / f'{case}.rgb')
        for count in reversed(COUNTS[case]):
            jobs.extend((args.out, case, seed, count) for seed in args.seeds)
    # Compile once before spawning workers on Windows.
    for lib in ('energy', 'mesh_native'):
        load_library(lib)
    fields = ['case', 'seed', 'count', 'strategy', 'top_bottom', 'loss0', 'loss200',
              'loss500', 'cover0', 'cover200', 'cover500', 'frozen', 'fraction', 'seconds']
    with ProcessPoolExecutor(args.jobs) as pool, (args.out / 'summary.csv').open(
            'w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for job, rows in zip(jobs, pool.map(run_pair, jobs)):
            writer.writerows(rows)
            stream.flush()
            print(*job[1:], *(f"{row['loss500']:.8f}" for row in rows), flush=True)


if __name__ == '__main__':
    main()
