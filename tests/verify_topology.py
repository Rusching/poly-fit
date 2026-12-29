"""Audit full-precision topology archives without invoking the exchange solver."""
import argparse
from collections import Counter
from copy import copy
from itertools import groupby
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energy import Energy, _edges


def require(condition, message):
    """Fail even under python -O."""
    if not condition:
        raise ValueError(message)


def close(actual, expected, label, atol=1e-12):
    """Compare unrounded states with absolute numerical tolerances only."""
    a, b = np.asarray(actual), np.asarray(expected)
    require(a.shape == b.shape, f'{label}: shape {a.shape} != {b.shape}')
    error = np.max(np.abs(a - b))
    require(error <= atol, f'{label}: max error {error:.4g} > {atol:.4g}')


def adjacency(edges):
    """A simple dual graph excludes pairs of faces sharing multiple edges."""
    neighbors = [tuple(sorted((i, j))) for _, _, i, j in edges if j >= 0]
    require(len(set(neighbors)) == len(neighbors), 'duplicate adjacency')
    return set(neighbors)


def switched(faces, evaluator, event):
    """Check the recorded four-ring edit against the entire current partition."""
    ids, uv = event['ids'], event['uv']
    require(len(ids) == len(set(ids)) == 4 and min(ids) >= 0 and max(ids) < len(faces), 'bad face IDs')
    require(len(uv) == len(set(uv)) == 2 and min(uv) >= 0 and max(uv) < evaluator.nv, 'bad vertex IDs')
    require([faces[i] for i in ids] == event['oldFaces'], 'old rings disagree with event order')
    after = faces.copy()
    require(len(event['newFaces']) == 4, 'new rings missing')
    for i, ring, change in zip(ids, event['newFaces'], (-1, -1, 1, 1)):
        require(len(ring) == len(faces[i]) + change, 'invalid ring size change')
        outer = [k for k in faces[i] if k not in uv]
        new_outer = [k for k in ring if k not in uv]
        start = new_outer.index(outer[0])
        require(outer == new_outer[start:] + new_outer[:start], 'outer ring modified')
        after[i] = ring
    new = copy(evaluator)
    new.edges = _edges(after)
    require(new.edges[:, :2].max() < new.nv, 'vertex out of range')
    prior, target = tuple(sorted(ids[:2])), tuple(sorted(ids[2:]))
    for mesh, expected in ((evaluator, prior), (new, target)):
        edges = mesh.edges
        hits = (edges[:, 0] == uv[0]) | (edges[:, 1] == uv[0])
        hits2 = (edges[:, 0] == uv[1]) | (edges[:, 1] == uv[1])
        require(hits.sum() == hits2.sum() == 3 and (hits & hits2).sum() == 1, 'not trivalent')
        require((edges[hits | hits2, 3] >= 0).all(), 'exchange touched frame')
        require(tuple(sorted(edges[hits & hits2][0, 2:])) == expected, 'wrong incident faces')
    previous, following = adjacency(evaluator.edges), adjacency(new.edges)
    require(previous - following == {prior} and following - previous == {target}, 'wrong adjacency change')
    return after, new


def geometry(points, faces, image):
    """Independently verify polygon coverage and non-overlap on selected frames."""
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union
    polygons = [Polygon(points[ring]) for ring in faces]
    require(all(p.is_valid and p.exterior.is_ccw and p.area > 1e-8 for p in polygons), 'invalid polygon')
    union = unary_union(polygons)
    require(abs(sum(p.area for p in polygons) - union.area) < 1e-7, 'overlap')
    h, w = image.shape[:2]
    require(union.symmetric_difference(box(0, 0, w, h)).area < 1e-7, 'incomplete coverage')


def check_state(points, colors, loss, event, state):
    """Compare local event values to a global state."""
    close(points[event['uv']], state['xy'], 'endpoint coordinates')
    close(colors[event['ids']], state['colors'], 'four colors', 1e-8)
    close(loss, state['loss'], 'MSE')


def audit_step(group, sequence, frame, faces, evaluator, stats):
    """Undo same-step events, then replay both measured branches in forward order."""
    final_points, final_colors, final_loss = frame
    points, colors, loss = final_points.copy(), final_colors.copy(), final_loss
    for event in reversed(sequence):
        choice = event['best']
        require(0 <= choice < len(event['newTrace']), 'bad best index')
        check_state(points, colors, loss, event, event['newTrace'][choice])
        before = event['before']
        points[event['uv']] = before['xy']
        colors[event['ids']] = before['colors']
        loss = before['loss']
    first_loss, first_colors, _ = evaluator.evaluate(points)
    close(first_loss, loss, 'reconstructed pre-exchange MSE')
    close(first_colors, colors, 'reconstructed pre-exchange colors', 1e-8)
    for event in sequence:
        check_state(points, colors, loss, event, event['before'])
        check_state(points, colors, loss, event, event['oldTrace'][0])
        after, new = switched(faces, evaluator, event)
        uv = event['uv']
        if group == 'B':
            require(np.linalg.norm(points[uv[0]] - points[uv[1]]) < 1, 'B edge not short')
        old, trial = event['oldTrace'], event['newTrace']
        require(len(old) == len(trial) == (7 if group == 'D' else 1), 'trial budget mismatch')
        choice = event['best']
        best = trial[choice]['loss']
        # The winner alone is reevaluated globally, causing roundoff in tied states.
        close(best, min(x['loss'] for x in trial), 'best new state')
        require(min(loss, min(x['loss'] for x in old)) - best > 1e-12, 'acceptance threshold')
        for engine, branch in ((evaluator, old), (new, trial)):
            for state in branch:
                points[uv] = state['xy']
                mse, palette, _ = engine.evaluate(points)
                check_state(points, palette, mse, event, state)
                stats['trace states'] += 1
        points[uv] = trial[choice]['xy']
        colors[event['ids']] = trial[choice]['colors']
        loss = best
        faces, evaluator = after, new
        stats['events'] += 1
    close(points, final_points, 'step-end coordinates')
    close(colors, final_colors, 'step-end colors', 1e-8)
    close(loss, final_loss, 'step-end MSE')
    stats['multi-event steps'] += int(len(sequence) > 1)
    return faces, evaluator


def verify(path, shapely=True):
    """Verify one four-arm experiment directly from its stored image and trajectories."""
    stats = Counter(files=1)
    with np.load(path, allow_pickle=False) as data:
        image = data['image'] / 255.
        initial = json.loads(str(data['faces']))
        events = json.loads(str(data['events']))
        points, colors = data['points64'], data['colors64']
        losses, attempts = data['loss'], data['attempts']
        for field, source in (('points', points), ('colors', colors)):
            require(np.array_equal(data[field], source.astype(np.float32)), f'{field} rounded incorrectly')
        for values in (points, colors, losses):
            require(values.shape[:2] == losses.shape and np.isfinite(values).all(), 'invalid trajectory')
            require((values[:, 0] == values[0, 0]).all(), 'initial state differs')
        require(len(events) == len(points) == 4 and not events[0] and not attempts[0].any(), 'invalid arms')
        require((np.diff(attempts, axis=1) >= 0).all(), 'attempt totals decreased')
        for arm, history in enumerate(data['accepted']):
            counts = np.bincount([x['step'] for x in events[arm]], minlength=len(history))
            require(np.array_equal(counts.cumsum(), history), 'incorrect accepted-event counts')
    baseline = Energy(image, initial)
    for arm, (group, records) in enumerate(zip('ABCD', events)):
        faces, evaluator = initial, baseline
        last = 0
        for step, block in groupby(records, key=lambda e: e['step']):
            try:
                require(last < step < losses.shape[1] and step % 10 == 0, 'out-of-order step')
                sequence = list(block)
                require(len(sequence) <= attempts[arm, step] - attempts[arm, step-1] <= 12, 'attempt budget')
                frame = points[arm, step], colors[arm, step], losses[arm, step]
                faces, evaluator = audit_step(group, sequence, frame, faces, evaluator, stats)
                if shapely and not last:
                    geometry(frame[0], faces, image)
                    stats['Shapely checks'] += 1
                last = step
            except Exception as exc:
                raise ValueError(f'{group} step {step}: {exc}') from exc
        mse, palette, _ = evaluator.evaluate(points[arm, -1])
        close(mse, losses[arm, -1], f'{group} final MSE')
        close(palette, colors[arm, -1], f'{group} final palette', 1e-8)
        if shapely:
            geometry(points[arm, -1], faces, image)
            stats['Shapely checks'] += 1
    return stats


def main():
    """Audit a directory or a single file; stop at the first mismatch."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--no-shapely', action='store_true', help='Skip independent geometry samples')
    args = parser.parse_args()
    paths = sorted(args.path.glob('*.npz')) if args.path.is_dir() else [args.path]
    if not paths:
        parser.error('No NPZ archives found')
    total = Counter()
    for path in paths:
        try:
            stats = verify(path, not args.no_shapely)
        except Exception as exc:
            raise SystemExit(f'FAIL {path.name}: {exc}') from exc
        print(f'PASS {path.name}: {stats["events"]} events', flush=True)
        total.update(stats)
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
