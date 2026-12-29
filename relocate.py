"""Move a shared edge between disjoint regions while keeping the mesh budget fixed."""
from copy import copy
from itertools import combinations
from typing import NamedTuple

import numpy as np

from mesh import _validator
from t1 import TopologySimulation, _Patch, _connect


class _Merge(NamedTuple):
    uv: tuple
    ids: tuple
    rings: list
    colors: list
    cost: float


class _Cut(NamedTuple):
    ids: tuple
    edges: tuple
    fractions: np.ndarray
    gain: float


def _outer(ring, u):
    """Keep the chain that starts after a shared edge and ends before it."""
    i = ring.index(u)
    return (ring[i:] + ring[:i])[2:]


def _split(ring, i, j, u, v):
    """Close the two directed chains on opposite sides of a chord."""
    return [u] + ring[i+1:j+1] + [v], [v] + ring[j+1:] + ring[:i+1] + [u]


def _insert(ring, first, vertex):
    """Insert in the neighbor's reverse traversal of the same host edge."""
    pos = ring.index(first)
    return ring[:pos] + [vertex] + ring[pos:]


def _valid(model, p):
    """Test the whole local patch including the fixed perimeter."""
    energy, rings, edges = model
    bad = np.zeros(len(p), dtype=bool)
    _validator()(p, rings, energy.nf, edges, len(edges), bad)
    return not bad.any()


def _patch(sim, uv, faces):
    """Number the two free vertices first, shared with the T1 patch solver."""
    keys = list(dict.fromkeys([*uv, *(i for ring in faces for i in ring)]))
    return _Patch(sim._energy, faces, {k: i for i, k in enumerate(keys)}), sim.points[keys]


def _slide(patch, points, origins, vectors, fractions, offset, fixed, lr):
    """Optimize signed distances in pixels along two fixed host segments."""
    lengths = np.linalg.norm(vectors, axis=1)
    tangents = vectors / lengths[:, None]
    distances = fractions * lengths
    points[:2] = origins + fractions[:, None]*vectors
    if not patch.valid(points):
        return []
    m = var = 0.
    trace = []
    for t in range(7):
        loss, colors, gradient = patch.energy.evaluate(points)
        target, second, x, y = colors.tolist()
        a, c, d = fixed
        trace.append(dict(xy=points[:2].tolist(), colors=[a, second, c, d, target, x, y],
                          loss=offset+loss))
        if t == 6:
            break
        grad = (gradient[:2]*tangents).sum(axis=1)
        m = .9*m + .1*grad
        var = .999*var + .001*grad*grad
        update = -lr * (m/(1-.9**(t+1))) / (np.sqrt(var/(1-.999**(t+1))) + 1e-8)
        for k in range(2):
            old = points[k].copy()
            for depth in range(9):
                distance = distances[k] + update[k] / (2**depth)
                if not 0 < distance < lengths[k]:
                    continue
                points[k] = origins[k] + distance*tangents[k]
                if patch.valid(points):
                    distances[k] = distance
                    break
                points[k] = old
    return trace


class AllocationSimulation(TopologySimulation):
    """Keep the global optimizer and T1 streams independent of relocation searches."""

    def __init__(self, image, count, seed, optimizer, lr, *, initial=None):
        super().__init__(image, count, seed, optimizer, lr, initial=initial)
        squared = np.square(image, dtype=np.float64)
        self._square_prefix = np.zeros_like(self._energy.prefix)
        np.cumsum(squared, axis=1, out=self._square_prefix[:, 1:])
        self._fourth = np.sum(squared*squared)
        self.last_attempts = 0

    def _statistics(self):
        """Integrate per-face RGB residual sums by reusing the squared image prefix."""
        model = copy(self._energy)
        model.prefix, model.squares = self._square_prefix, self._fourth
        _, second, _ = model.evaluate(self.points)
        u, v, a, b = model.edges.T
        p, q = self.points[u], self.points[v]
        area = .5 * (p[:, 0]*q[:, 1] - p[:, 1]*q[:, 0])
        inside = b >= 0
        areas = np.bincount(a, area, minlength=model.nf)
        areas -= np.bincount(b[inside], area[inside], minlength=model.nf)
        return areas, areas * (second-self.colors**2).sum(axis=1)

    def _sources(self, areas, rng):
        """Prefilter by fixed-outline cost, then integrate the actual three new faces."""
        neighbors = [set() for _ in self.faces]
        for a, b in self._neighbors:
            neighbors[a].add(b)
        candidates = []
        movable = ~self.fixed.any(axis=1) & ~self.pinned
        for (u, v), (a, b) in self._seams.items():
            if u >= v or not (movable[u] and movable[v]):
                continue
            if len(self._incident[u]) != 3 or len(self._incident[v]) != 3:
                continue
            c, = self._incident[u] - {a, b}
            d, = self._incident[v] - {a, b}
            if c == d or min(len(self.faces[c]), len(self.faces[d])) < 4:
                continue
            if neighbors[a] & neighbors[b] != {c, d}:
                continue
            diff = self.colors[a] - self.colors[b]
            estimate = (areas[a]*areas[b]/(areas[a]+areas[b])) * (diff @ diff)
            candidates.append((estimate, (u, v), (a, b, c, d)))
        candidates.sort()
        tail = candidates[12:]
        chosen = candidates[:12] + [tail[k] for k in rng.permutation(len(tail))[:4]]
        for _, (u, v), ids in chosen:
            old = [self.faces[i] for i in ids]
            a, b, c, d = old
            merged = _outer(a, u) + _outer(b, v)
            if len(merged) < 3 or len(set(merged)) != len(merged):
                continue
            new = [merged, [i for i in c if i != u], [i for i in d if i != v]]
            model = _connect(self._energy, new, len(self.points))
            if not _valid(model, self.points):
                continue
            after, colors, _ = model[0].evaluate(self.points)
            before = _connect(self._energy, old, len(self.points))[0].evaluate(self.points)[0]
            yield _Merge((u, v), ids, new, colors.tolist(), after-before)

    def _cuts(self, errors, rng):
        """Compare genuine area-weighted gains for up to sixteen chords per target."""
        for s in np.argsort(-errors, kind='stable')[:12].tolist():
            ring = self.faces[s]
            length = len(ring)
            hosts = {i: self._seams[a, b][1] for i, (a, b) in
                     enumerate(zip(ring, ring[1:]+ring[:1])) if (a, b) in self._seams}
            pairs = list(combinations(hosts, 2))
            if not pairs:
                continue
            points = np.empty((length+2, 2))
            points[2:] = self.points[ring]
            indices = list(range(2, length+2))
            base = _connect(self._energy, [indices], len(points))[0]
            points[:2] = 0
            initial = base.evaluate(points)[0]
            vectors = np.roll(points[2:], -1, axis=0) - points[2:]
            seen = {}
            order = rng.permutation(len(pairs))
            for k, frac in enumerate(rng.uniform(.06, .94, (16, 2))):
                i, j = pairs[order[k % len(order)]]
                if hosts[i] == hosts[j]:
                    continue
                if (i, j) not in seen:
                    rings = _split(indices, i, j, 0, 1)
                    seen[i, j] = _connect(self._energy, rings, len(points))
                model = seen[i, j]
                points[0] = points[i+2] + frac[0]*vectors[i]
                points[1] = points[j+2] + frac[1]*vectors[j]
                if not _valid(model, points):
                    continue
                gain = initial - model[0].evaluate(points)[0]
                yield _Cut((s, hosts[i], hosts[j]), (i, j), frac, gain)

    def _test(self, merge, cut):
        """Compare the incumbent and a sliding cut without changing any global state."""
        u, v = merge.uv
        s, x, y = cut.ids
        i, j = cut.edges
        ring = self.faces[s]
        target, second = _split(ring, i, j, u, v)
        new_x, new_y = _insert(self.faces[x], ring[i], u), _insert(self.faces[y], ring[j], v)
        new_patch, pts = _patch(self, merge.uv, [target, second, new_x, new_y])
        old_target = _connect(self._energy, [self.faces[k] for k in cut.ids], len(self.points))[0]
        offset = self.loss + merge.cost - old_target.evaluate(self.points)[0]
        origins = self.points[[ring[i], ring[j]]]
        ends = self.points[[ring[i+1], ring[(j+1) % len(ring)]]]
        trial = _slide(new_patch, pts, origins, ends-origins, cut.fractions, offset, merge.colors, self.lr)
        if not trial:
            return None
        self.last_attempts += 1
        ids = list(merge.ids + cut.ids)
        old = [self.faces[k] for k in ids]
        original, pts = _patch(self, merge.uv, old[:4])
        result = original.energy.evaluate(pts)
        baseline = original.trial(pts, result, self.loss-result[0], self.lr, 6)
        for state in baseline:
            state['colors'].extend(self.colors[list(cut.ids)].tolist())
        baseline[0].update(colors=self.colors[ids].tolist(), loss=self.loss)
        best = min(range(7), key=lambda k: trial[k]['loss'])
        if trial[best]['loss'] >= min(s['loss'] for s in baseline) - 1e-12:
            return None
        a, c, d = merge.rings
        return dict(kind='move', step=self.iteration, uv=[u, v], ids=ids, oldFaces=old,
                    newFaces=[a, second, c, d, target, new_x, new_y], before=baseline[0],
                    oldTrace=baseline, newTrace=trial, best=best, mergeCost=merge.cost)

    def _commit(self, event):
        """Rebuild and check the entire mesh before accepting a transaction."""
        checked = copy(self)
        checked.faces = self.faces.copy()
        for i, ring in zip(event['ids'], event['newFaces']):
            checked.faces[i] = ring
        chosen = event['newTrace'][event['best']]
        uv = event['uv']
        checked.points = self.points.copy()
        checked.points[uv] = chosen['xy']
        checked._energy, checked._rings, checked._edges = _connect(
            self._energy, checked.faces, len(self.points))
        if len(checked._edges) != len(self._edges) or checked._violations(checked.points).any():
            return False
        checked._index()
        loss, colors, gradient = checked._energy.evaluate(checked.points)
        if loss >= min(s['loss'] for s in event['oldTrace']) - 1e-12:
            return False
        chosen.update(loss=loss, colors=colors[event['ids']].tolist())
        event['splitGain'] = self.loss - loss + event['mergeCost']
        self.faces, self._energy = checked.faces, checked._energy
        self._edges, self._rings = checked._edges, checked._rings
        self._incident, self._seams = checked._incident, checked._seams
        self._neighbors = checked._neighbors
        self.loss, self.colors, self.gradient = loss, colors, gradient
        self.delta, self.points = checked.points-self.points, checked.points
        self._m[uv] = self._v[uv] = 0
        if np.isscalar(self._t):
            self._t = np.full((len(self.points), 1), self._t, dtype=np.int64)
        self._t[uv] = 0
        self.event = 'move'
        return True

    def relocate(self, seed):
        """Explore disjoint source and target neighborhoods and accept at most one."""
        self.last_attempts = 0
        if len(self.faces) < 7:
            return None
        rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(2, self.iteration)))
        areas, errors = self._statistics()
        sources = list(self._sources(areas, rng))
        if not sources:
            return None
        pairs = [(m, c) for c in self._cuts(errors, rng) for m in sources
                 if set(m.ids).isdisjoint(c.ids)]
        pairs.sort(key=lambda pair: pair[0].cost - pair[1].gain)
        accepted = []
        for m, c in pairs:
            result = self._test(m, c)
            if result is not None:
                accepted.append(result)
            if self.last_attempts >= 3:
                break
        accepted.sort(key=lambda e: e['newTrace'][e['best']]['loss'])
        return next((e for e in accepted if self._commit(e)), None)
