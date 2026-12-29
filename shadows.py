"""Evaluate premarked shadow curves on finished meshes only."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from energy import _edges
from trials import LUMA, coverage, portrait_reference


def references(image):
    """Never apply the coordinates to a different working raster."""
    doc = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
    if (image.shape == (512, 384, 3) and image.dtype == np.uint8
            and sha256(image.tobytes()).hexdigest() == doc['sha256']):
        return doc['regions']


def samples(regions):
    """Use the midpoints of roughly one-pixel intervals, excluding polyline corners."""
    rows = []
    for k, region in enumerate(regions):
        for line in region['lines']:
            for a, b in zip(line, line[1:]):
                d = np.subtract(b, a)
                size = np.linalg.norm(d)
                n = int(np.ceil(size))
                rows.extend([*(a+d*((i+.5)/n)), *(d/size), k] for i in range(n))
    return np.asarray(rows)


def measure(ref, points, colors, edges, diagonal=640.):
    """Return hit, wide hit and nearest visible-segment distance for every sample."""
    q, tangents = ref[:, :2], ref[:, 2:4]
    luma = colors @ LUMA
    a, b, i, j = edges.T
    visible = (j >= 0) & (np.abs(luma[i]-luma[j]) >= .08)
    nearest = np.full(len(ref), float(diagonal)**2)
    aligned = np.full(len(ref), np.inf)
    for start, end in zip(points[a[visible]], points[b[visible]]):
        direction = end-start
        length = np.linalg.norm(direction)
        u = direction/length
        delta = q-start
        offset = delta-np.clip(delta @ u, 0, length)[:, None]*u
        sq = (offset*offset).sum(axis=1)
        nearest = np.minimum(nearest, sq)
        close = np.abs(tangents @ u) >= np.cos(np.deg2rad(20))-1e-12
        aligned[close] = np.minimum(aligned[close], sq[close])
    return np.column_stack([aligned <= 4+1e-12, aligned <= 16+1e-12, np.sqrt(nearest)])


def rings_at(faces, events, step):
    """Apply ordered topology changes through the end of a complete global step."""
    rings = faces.copy()
    for event in events:
        if event['step'] > step:
            break
        if event.get('kind') == 'repair':
            if event['winner'] < 0:
                continue
            event = event['attempts'][event['winner']]
        for i, face in zip(event['ids'], event['newFaces']):
            if i == len(rings):
                rings.append(face)
            else:
                rings[i] = face
    return rings


def report(path, methods=('R1','G1','R2','G2')):
    """Evaluate the common deadline and two fixed-step snapshots without frame selection."""
    _, seed, target, start = path.stem.split('_')
    with np.load(path) as data:
        image = data['image']
        regions = references(image)
        if regions is None:
            raise ValueError(f'工作图不匹配 {path}')
        ref = samples(regions)
        strong = portrait_reference(image/255.)
        rings, events = [json.loads(data[key].item()) for key in ('faces', 'events')]
        counts, times, loss, points, colors = (data[k] for k in
                                               ('counts', 'seconds', 'loss', 'points', 'colors'))
    budget = times[:, -1].min()
    for lane, name in enumerate(methods):
        k = int(np.searchsorted(times[lane], budget, side='right'))-1
        for phase, t in (('target', 120), ('final', 200), ('budget', k)):
            if t < 0:
                continue
            faces = rings_at(rings[lane], events[lane], t)
            n = len(faces)
            assert n == counts[lane, t]
            p, c = points[lane, t, :2*n+2], colors[lane, t, :n]
            edges = _edges(faces)
            scores = measure(ref, p, c, edges)
            row = dict(seed=seed, count=target, start=start, method=name, phase=phase,
                       step=t, actual=n, reached=int(n==int(target)), seconds=times[lane,t],
                       budget=budget, mse=loss[lane,t], strong=coverage(strong, p, c, edges))
            for name2, value in zip(('hit2','hit4','distance'), scores.mean(axis=0)):
                row[name2] = value
            for idx, key in enumerate(('eye','nose','cheek','jaw')):
                group = scores[ref[:,4]==idx]
                for name2, value in zip(('hit2','hit4','distance'), group.mean(axis=0)):
                    row[key+'_'+name2] = value
            yield row


def write_report(directory, target):
    """Write a flat table, with the repeated paired controls explicitly identified."""
    rows = [row for path in sorted(directory.glob('portrait_*.npz')) for row in report(path)]
    with target.open('w', newline='', encoding='utf-8-sig') as out:
        table = csv.DictWriter(out, list(rows[0]))
        table.writeheader()
        table.writerows(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('csv', type=Path)
    args = parser.parse_args()
    write_report(args.directory, args.csv)
