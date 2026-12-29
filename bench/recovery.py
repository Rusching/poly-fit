"""Experiment C. Rebuild the exact synthetic fixtures and both fitted paths."""
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import linear_sum_assignment

from energy import _edges
from growth_trials import Experiment, FORK, STEPS
from mesh import _voronoi
from t1 import TopologySimulation
from trials import LUMA, coverage

SIDE = 256
SEEDS = (42, 0, 1, 2, 3)
SITE = Path(__file__).resolve().parents[1] / "site"
PALETTE = np.array([[29, 50, 74], [244, 185, 95], [206, 66, 47],
                    [84, 186, 172], [250, 247, 229]], dtype=np.uint8)


def fixtures():
    """List simple partitions and deterministic, independent Voronoi targets."""
    corners = [(0, 0), (SIDE, 0), (SIDE, SIDE), (0, SIDE)]
    yield ("slant", "Slanted edge", np.array(corners + [(202, 0), (76, 256)], float),
           [[0, 4, 5, 3], [4, 1, 2, 5]])
    yield ("junction", "Y junction", np.array(corners + [
        (120, 0), (256, 151), (0, 188), (104, 102)], float),
        [[0, 4, 7, 6], [4, 1, 5, 7], [6, 7, 5, 2, 3]])
    yield ("offset", "Offset junctions", np.array(corners + [
        (97, 0), (256, 128), (156, 256), (0, 128), (97, 128), (156, 128)], float),
        [[0, 4, 8, 7], [4, 1, 5, 9, 8], [7, 8, 9, 6, 3], [9, 5, 2, 6]])
    yield ("island", "Enclosed region", np.array(corners + [
        (112, 0), (256, 101), (150, 256), (0, 170),
        (126, 50), (203, 132), (120, 202), (60, 124)], float),
        [[0, 4, 8, 11, 7], [4, 1, 5, 9, 8], [5, 2, 6, 10, 9],
         [6, 3, 7, 11, 10], [8, 9, 10, 11]])
    for count in (10, 30):
        points, faces = _voronoi(np.array([SIDE, SIDE]), count, seed=31415)
        yield f"cells-{count}", f"{count} Voronoi cells", points, faces


def neighbors(faces):
    """Return each unordered inner adjacency once."""
    return {(min(i, j), max(i, j)) for _, _, i, j in _edges(faces).tolist() if j >= 0}


def paint(faces):
    """Prefer different palette entries on every pair of adjacent regions."""
    adjacent = [set() for _ in faces]
    for i, j in neighbors(faces):
        adjacent[i].add(j)
        adjacent[j].add(i)
    picked = {}
    while len(picked) < len(faces):
        unused = [i for i in range(len(faces)) if i not in picked]
        used = {i: {picked[j] for j in adjacent[i] if j in picked} for i in unused}
        i = max(unused, key=lambda k: (len(used[k]), len(adjacent[k])))
        picked[i] = next(k % len(PALETTE) for k in range(i, i + len(PALETTE))
                         if k % len(PALETTE) not in used[i])
    return PALETTE[[picked[i] for i in range(len(faces))]]


def raster(points, faces):
    """Classify pixel centers by half-open ray crossings, including concave rings."""
    centers = np.arange(SIDE) + .5
    labels = np.full((SIDE, SIDE), -1, dtype=np.int32)
    for i, face in enumerate(faces):
        inside = np.zeros_like(labels, dtype=bool)
        for k, vertex in enumerate(face):
            # Always compute a shared crossing from the lower y endpoint.
            (x, y), (u, v) = sorted(points[[face[k - 1], vertex]], key=lambda p: p[1])
            if y < v:
                rows = (y <= centers) & (centers < v)
                intercept = x + (u - x) * (centers[rows] - y) / (v - y)
                inside[rows] ^= centers < intercept[:, None]
        if np.any(labels[inside] != -1):
            raise ValueError("Overlapping pixel labels")
        labels[inside] = i
    if np.any(labels == -1):
        raise ValueError("Incomplete partition")
    return labels


def reference(points, faces):
    """Sample internal segments uniformly at intervals up to one pixel."""
    samples, normals = [], []
    for a, b, _, j in _edges(faces):
        if j < 0:
            continue
        d = points[b] - points[a]
        length = np.linalg.norm(d)
        if not length:
            raise ValueError("Degenerate reference segment")
        n = int(np.ceil(length))
        samples.append(points[a] + d * ((np.arange(n) + .5) / n)[:, None])
        normals.append(np.tile([-d[1], d[0]], (n, 1)) / length)
    return np.vstack(samples), np.vstack(normals)


def adjacency_f1(target, faces, fitted, rings):
    """Maximize overlap first, then score the region-neighbor graphs."""
    counts = np.bincount((target * len(rings) + fitted).ravel(),
                         minlength=len(faces) * len(rings)).reshape(len(faces), len(rings))
    truth_ids, fit_ids = linear_sum_assignment(counts, maximize=True)
    mapping = {j: i for i, j in zip(truth_ids, fit_ids) if counts[i, j] > 0}
    expected, observed = neighbors(faces), neighbors(rings)
    correct = sum(tuple(sorted((mapping[i], mapping[j]))) in expected
                  for i, j in observed if i in mapping and j in mapping)
    total = len(expected) + len(observed)
    return 2 * correct / total if total else 1.


def geometry(points, faces, colors):
    """Keep all positions and quantize only display colors in the replay."""
    return dict(p=points.tolist(), f=faces, c=colors.tolist())


def fit_pair(image, count, seed):
    """Run the existing R1 and G1 schedules without the relocation branches."""
    case = Experiment(image, count, seed, start=1)
    for step in range(1, STEPS + 1):
        for i, (method, sim) in enumerate(zip(("R1", "G1"), case.sims)):
            case.states[i] = case._advance(method, sim, case.states[i])
        if step == FORK:
            counts = [len(sim.faces) for sim in case.sims]
    return zip(("R", "G"), case.sims, counts)


def evaluate(key, title, points, faces):
    """Validate a target, run ten fits and retain the first seed for display."""
    labels = raster(points, faces)
    colors = paint(faces)
    image = colors[labels]
    count = len(faces)
    baseline = TopologySimulation(image / 255., count, 0, "adam", .65,
                                  initial=(points, faces))
    if len(points) != 2 * count + 2 or len(baseline._edges) != 3 * count + 1:
        raise ValueError("Unexpected mesh size")
    samples = reference(points, faces)
    brightness = colors @ LUMA / 255.
    if min(abs(brightness[i] - brightness[j]) for i, j in neighbors(faces)) < .08:
        raise ValueError("A target boundary is below the visibility threshold")
    entry = dict(id=key, title=title, width=SIDE, height=SIDE, referenceLoss=baseline.loss,
                 truth=geometry(points, faces, colors), summary={})
    rows = []
    for seed in SEEDS:
        for path, sim, count120 in fit_pair(image, count, seed):
            result = dict(loss=sim.loss, count=len(sim.faces),
                          coverage=coverage(samples, sim.points, sim.colors, _edges(sim.faces)),
                          adjacency=adjacency_f1(labels, faces, raster(sim.points, sim.faces),
                                                 sim.faces))
            rows.append(dict(id=key, method=path, seed=seed, target=count, count120=count120,
                             reached=int(count == count120 == len(sim.faces)),
                             referenceLoss=baseline.loss, **result))
            if seed == SEEDS[0]:
                rgb = np.rint(np.clip(sim.colors, 0, 1) * 255).astype(np.uint8)
                entry[path] = dict(**geometry(sim.points, sim.faces, rgb), **result)
    for path in ("R", "G"):
        valid = [r for r in rows if r["method"] == path and r["reached"]]
        means = {k: float(np.mean([r[k] for r in valid])) if valid else None
                 for k in ("loss", "coverage", "adjacency")}
        entry["summary"][path] = dict(reached=len(valid), **means)
    return entry, rows, image


def main():
    """Write all geometry, input PNG files and unfiltered per-seed scores."""
    images = SITE / "gallery" / "synthetic"
    images.mkdir(parents=True, exist_ok=True)
    data = SITE / "data"
    data.mkdir(exist_ok=True)
    cases, rows = [], []
    for fixture in fixtures():
        case, scores, image = evaluate(*fixture)
        cases.append(case)
        rows.extend(scores)
        Image.fromarray(image).save(images / (case["id"] + ".png"))
        print(case["id"], case["referenceLoss"], case["summary"], flush=True)
    with (data / "recovery.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (data / "recovery.json").write_text(
        json.dumps(cases, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
