"""Permanently remove one seam, with optional six-step local refinement."""
from copy import copy
from itertools import chain

import numpy as np

from growth import GrowthSimulation
from relocate import _outer
from repair import _mesh


def _scores(energy, points, options):
    """Integrate all replacement rings in one batch and reuse untouched contributions."""
    u, v, a, b = energy.edges.T
    x, y = points.T
    flux = .5*(x[u]*y[v] - x[v]*y[u])
    inner = b >= 0
    areas = np.bincount(a, flux, minlength=energy.nf)
    areas -= np.bincount(b[inner], flux[inner], minlength=energy.nf)
    rings = [ring for _, _, faces in options for ring in faces if ring]
    lengths = np.fromiter(map(len, rings), np.int32)
    last = lengths.cumsum() - 1
    first = last + 1 - lengths
    ends = np.fromiter(chain.from_iterable(rings), np.int32, int(last[-1])+1)
    starts = np.roll(ends, 1)
    starts[first] = ends[last]
    flux = .5*(x[starts]*y[ends] - x[ends]*y[starts])
    replacement = np.add.reduceat(flux, first)
    keep = replacement > 1e-8
    values = np.full(len(rings), -np.inf)
    if keep.any():
        # Alternatives overlap. Each oriented edge belongs to just its own ring.
        model = copy(energy)
        model.nf = int(keep.sum())
        edges = np.empty((len(ends), 4), dtype=np.int32)
        edges[:, 0], edges[:, 1] = starts, ends
        edges[:, 2] = np.repeat(keep.cumsum()-1, lengths)
        edges[:, 3] = -1
        model.edges = edges if keep.all() else edges[np.repeat(keep, lengths)]
        # Only the means are needed. Bound the constant above every overlapping sum.
        model.squares = float(3*model.w*model.h*model.nf)
        _, means, _ = model.evaluate(points)
        values[keep] = replacement[keep] * np.einsum('ij,ij->i', means, means)
    counts = np.fromiter((len(ids) for _, ids, _ in options), np.int32)
    offsets = np.cumsum(counts) - counts
    after = np.add.reduceat(values, offsets - np.arange(len(options)))
    ids = np.fromiter(chain.from_iterable(ids for _, ids, _ in options), np.int32)
    return areas, ids, offsets, after


class ReduceSimulation(GrowthSimulation):
    """Order the entire legal merge frontier by exact area-integrated RGB loss."""

    def _options(self):
        """Remove the shared seam and straighten both third-face corners if present."""
        neighbors = [set() for _ in self.faces]
        for a, b in self._neighbors:
            neighbors[a].add(b)
        locked = self.fixed.all(axis=1) | self.pinned
        for (u, v), (a, b) in self._seams.items():
            if u >= v or locked[u] or locked[v]:
                continue
            extra = [i for p in (u, v) for i in self._incident[p] - {a, b}]
            if len(set(extra)) != len(extra) or any(len(self.faces[i]) < 4 for i in extra):
                continue
            if neighbors[a] & neighbors[b] != set(extra):
                continue
            joined = _outer(self.faces[a], u) + _outer(self.faces[b], v)
            if len(joined) < 3 or len(set(joined)) != len(joined):
                continue
            straight = [[p for p in self.faces[i] if p != u and p != v] for i in extra]
            yield [u, v], [a, b, *extra], [joined, [], *straight]

    def _ranked(self):
        """Delay whole-mesh checks until a proposal is competitive."""
        choices = list(self._options())
        if not choices:
            return
        areas, ids, offsets, after = _scores(self._energy, self.points, choices)
        explained = areas * np.einsum('ij,ij->i', self.colors, self.colors)
        before = np.add.reduceat(explained[ids], offsets)
        costs = before - after
        for k in np.argsort(costs, kind='stable'):
            if not np.isfinite(costs[k]):
                break
            uv, ids, new = choices[k]
            rings = self.faces.copy()
            for i, ring in zip(ids, new):
                rings[i] = ring
            fids = [i for i in range(len(rings)) if i != ids[1]]
            pids = [i for i in range(len(self.points)) if i not in uv]
            lookup = {p: j for j, p in enumerate(pids)}
            faces = [[lookup[p] for p in rings[i]] for i in fids]
            candidate = _mesh(self, faces, self.points[pids])
            if candidate is None:
                continue
            candidate.pinned = self.pinned[pids]
            candidate.loss, candidate.colors, candidate.gradient = candidate._energy.evaluate(candidate.points)
            yield candidate, pids, fids, uv, ids, new

    def _refine(self, option, mode, seed):
        """Restrict a private Adam run to the vertices of the replacement patch."""
        candidate, pids, fids, uv, ids, new = option
        allowed = set(chain.from_iterable(new)) if mode == 'M2' else set()
        locked = candidate.fixed.all(axis=1) | candidate.pinned
        free = [j for j, p in enumerate(pids) if p in allowed and not locked[j]]
        affected = set(ids) - {ids[1]}
        affected.update(fids[i] for p in free for i in candidate._incident[p])
        selected = [j for j, i in enumerate(fids) if i in affected]
        trial = copy(candidate)
        trial.optimizer, trial.lr = 'adam', .65
        trial._reset_momentum()
        trial.pinned = np.ones(len(pids), dtype=bool)
        trial.pinned[free] = False
        stream = np.random.SeedSequence(seed, spawn_key=(6, self.iteration, len(self.faces), *uv))
        trial._order_rng = np.random.default_rng(stream)
        trace = []
        for t in range(7 if mode == 'M2' else 1):
            if t:
                trial.step()
            trace.append(dict(xy=trial.points[free].tolist(), colors=trial.colors[selected].tolist(),
                              loss=trial.loss))
        best = min(range(len(trace)), key=lambda i: trace[i]['loss'])
        return dict(uv=uv, src=ids[:2], ids=ids, newFaces=new, moved=[pids[j] for j in free],
                    painted=[fids[j] for j in selected], trace=trace, best=best)

    def _apply_merge(self, option, attempt):
        """Carry histories through compaction and reset only the displaced survivors."""
        candidate, pids = option[:2]
        points = candidate.points.copy()
        if attempt['moved']:
            free = [pids.index(p) for p in attempt['moved']]
            points[free] = attempt['trace'][attempt['best']]['xy']
        candidate.delta = points - candidate.points
        moved = candidate.delta.any(axis=1)
        candidate.points = points
        candidate.loss, candidate.colors, candidate.gradient = candidate._energy.evaluate(points)
        candidate._m, candidate._v = self._m[pids], self._v[pids]
        candidate._t = np.broadcast_to(self._t, (len(self.points), 1))[pids]
        candidate._m[moved] = candidate._v[moved] = candidate._t[moved] = 0
        candidate.event = 'merge'
        self.__dict__.update(vars(candidate))

    def reduce_one(self, mode, seed):
        """Commit the best of one immediate or three independently refined merges."""
        if mode not in ('M1', 'M2'):
            raise ValueError('减面方式须为 M1 或 M2')
        before = dict(points=self.points.tolist(), colors=self.colors.tolist(), loss=self.loss)
        event = dict(kind='merge', step=self.iteration, mode=mode, before=before,
                     attempts=[], winner=-1, reason='没有可合法合并的公共边')
        best, winner = np.inf, None
        for candidate in self._ranked():
            attempt = self._refine(candidate, mode, seed)
            event['attempts'].append(attempt)
            loss = attempt['trace'][attempt['best']]['loss']
            if loss < best:
                best, winner = loss, candidate
                event['winner'] = len(event['attempts']) - 1
            if len(event['attempts']) == (1 if mode == 'M1' else 3):
                break
        if winner is not None:
            self._apply_merge(winner, event['attempts'][event['winner']])
            event['reason'] = '采纳即时损失最低的合并' if mode == 'M1' else '采纳试探后损失最低的合并'
        return event
