"""Reconsider an existing seam by merging first and cutting the resulting mesh."""
from copy import copy
from itertools import cycle, islice
from typing import NamedTuple

import numpy as np

from growth import GrowthSimulation
from relocate import _outer
from t1 import _connect


class _Merged(NamedTuple):
    """Keep the transient mesh dense while preserving the original public IDs."""
    mesh: GrowthSimulation
    uv: list
    ids: list
    rings: list
    face_ids: list
    point_ids: list


def _mesh(base, faces, points):
    """Rebuild connectivity and verify the entire rectangular partition."""
    result = copy(base)
    result.faces, result.points = faces, points
    result.fixed = (points == 0) | (points == base.size)
    result._energy, result._rings, result._edges = _connect(base._energy, faces, len(points))
    corners = result.fixed.all(axis=1)
    degrees = np.bincount(result._edges.ravel(), minlength=len(points))
    if (len(points) != 2*len(faces)+2 or len(result._edges) != 3*len(faces)+1
            or corners.sum() != 4 or np.any(degrees != 3-corners)
            or result._violations(points).any()):
        return None
    try:
        result._index()
    except ValueError:
        return None
    return result


class RepairSimulation(GrowthSimulation):
    """Try local recuts and remote transfers without changing the mesh budget."""

    def _merge_choices(self, rng):
        """Shortlist inexpensive pairs, then price the actual straightened faces."""
        areas, _ = self._statistics()
        options = []
        for (u, v), (a, b) in self._seams.items():
            if u >= v or self.pinned[u] or self.pinned[v]:
                continue
            if self.fixed[u].all() or self.fixed[v].all():
                continue
            extra = [i for p in (u, v) for i in self._incident[p] - {a, b}]
            if len(set(extra)) != len(extra) or any(len(self.faces[i]) < 4 for i in extra):
                continue
            diff = self.colors[a] - self.colors[b]
            estimate = areas[a]*areas[b]/(areas[a]+areas[b]) * (diff @ diff)
            options.append((estimate, [u, v], [a, b, *extra]))
        options.sort()
        tail = options[8:]
        for _, uv, ids in options[:8] + [tail[k] for k in rng.permutation(len(tail))[:4]]:
            u, v = uv
            a, b = ids[:2]
            rings = self.faces.copy()
            rings[a] = _outer(rings[a], u) + _outer(rings[b], v)
            rings[b] = []
            if len(rings[a]) < 3 or len(set(rings[a])) != len(rings[a]):
                continue
            for i in ids[2:]:
                rings[i] = [p for p in rings[i] if p not in uv]
            # Appending one face and two points on this mesh will reuse b, u and v.
            fids = [i for i in range(len(rings)) if i != b]
            pids = [i for i in range(len(self.points)) if i not in uv]
            index = {p: i for i, p in enumerate(pids)}
            faces = [[index[p] for p in rings[i]] for i in fids]
            merged = _mesh(self, faces, self.points[pids])
            if merged is None:
                continue
            merged.loss, merged.colors, merged.gradient = merged._energy.evaluate(merged.points)
            yield _Merged(merged, uv, ids, rings, fids+[b], pids+uv)

    def _proposals(self, rng):
        """Only compare chords that restore the original number of boundary points."""
        merges = sorted(self._merge_choices(rng), key=lambda m: m.mesh.loss)
        groups = {'local': [], 'remote': []}
        for merge in merges[:6]:
            mesh = merge.mesh
            boundary = int(self.fixed[merge.uv].sum())
            local = merge.face_ids.index(merge.ids[0])
            _, errors = mesh._statistics()
            parents = []
            for i in [local, *np.argsort(-errors, kind='stable').tolist()]:
                if i in parents:
                    continue
                ring = mesh.faces[i]
                outer = sum(e not in mesh._seams for e in zip(ring, ring[1:]+ring[:1]))
                if outer >= boundary and len(ring)-outer >= 2-boundary:
                    parents.append(i)
                if len(parents) == 5:
                    break
            for chord in mesh._chords(islice(cycle(parents), 5), rng):
                (parent, *_, gain), (i, j), _ = chord
                ring = mesh.faces[parent]
                hosts = [(ring[k], ring[(k+1) % len(ring)]) for k in (i, j)]
                if sum(edge not in mesh._seams for edge in hosts) != boundary:
                    continue
                mode = 'local' if parent == local else 'remote'
                groups[mode].append((mesh.loss-gain, merge, chord))
        for mode, proposals in groups.items():
            for _, merge, chord in sorted(proposals, key=lambda p: p[0])[:3]:
                yield mode, merge, chord

    def _incumbent(self, uv, seed):
        """Run six full-image Adam updates with only the old endpoints unlocked."""
        old = copy(self)
        old.pinned = np.ones(len(self.points), dtype=bool)
        old.pinned[uv] = False
        old.optimizer = 'adam'
        old._reset_momentum()
        stream = np.random.SeedSequence(seed, spawn_key=(5, self.iteration, *uv))
        old._order_rng = np.random.default_rng(stream)
        return [old.frame()] + [old.step() for _ in range(6)]

    def _attempt(self, mode, merge, chord, seed, baselines):
        """Restore public IDs and re-integrate every sliding-cut state globally."""
        edit = merge.mesh._trial(chord)
        if edit is None:
            return None
        uv = merge.uv
        changed = [merge.face_ids[i] for i in edit['ids']]
        ids = list(dict.fromkeys(merge.ids + changed))
        faces = merge.rings.copy()
        for i, ring in zip(changed, edit['newFaces']):
            faces[i] = [merge.point_ids[k] for k in ring]
        points = self.points.copy()
        points[uv] = edit['newTrace'][0]['xy']
        proposal = _mesh(self, faces, points)
        if proposal is None or proposal.fixed.sum() != self.fixed.sum():
            return None
        trace = []
        for state in edit['newTrace']:
            trial = self.points.copy()
            trial[uv] = state['xy']
            if proposal._violations(trial).any():
                return None
            loss, colors, _ = proposal._energy.evaluate(trial)
            trace.append(dict(xy=state['xy'], colors=colors[ids].tolist(), loss=loss))
        key = tuple(uv)
        if key not in baselines:
            baselines[key] = self._incumbent(uv, seed)
        old = [dict(xy=s['points'][uv].tolist(), colors=s['colors'][ids].tolist(),
                    loss=s['loss']) for s in baselines[key]]
        merged = [merge.mesh.colors[merge.face_ids.index(i)].tolist()
                  if i != merge.ids[1] else [] for i in ids]
        attempt = dict(mode=mode, src=merge.ids[:2], target=changed[0], uv=uv, ids=ids,
                       oldFaces=[self.faces[i] for i in ids],
                       mergedFaces=[merge.rings[i] for i in ids],
                       newFaces=[faces[i] for i in ids], before=old[0],
                       merged=dict(xy=[], colors=merged, loss=merge.mesh.loss),
                       oldTrace=old, newTrace=trace,
                       best=min(range(7), key=lambda i: trace[i]['loss']))
        return attempt, proposal

    def _apply_repair(self, attempt, proposal):
        """Accept a checked result atomically, preserving all other optimizer ages."""
        uv = attempt['uv']
        chosen = attempt['newTrace'][attempt['best']]
        proposal.points[uv] = chosen['xy']
        proposal.loss, proposal.colors, proposal.gradient = proposal._energy.evaluate(proposal.points)
        proposal.delta = proposal.points - self.points
        proposal._m, proposal._v = self._m.copy(), self._v.copy()
        proposal._t = np.broadcast_to(self._t, (len(self.points), 1)).copy()
        proposal._m[uv] = proposal._v[uv] = proposal._t[uv] = 0
        proposal.event = 'repair'
        self.__dict__.update(vars(proposal))

    def repair(self, seed):
        """Report every matched trial, accepting at most one strict improvement."""
        event = dict(kind='repair', step=self.iteration, attempts=[], winner=-1,
                     reason='没有满足边界与几何要求的合并重切候选')
        if len(self.faces) == 1:
            event['reason'] = '当前只有一个面，没有可移除的公共边'
            return event
        stream = np.random.SeedSequence(seed, spawn_key=(4, self.iteration, len(self.faces)))
        baselines = {}
        best, chosen = self.loss, None
        for mode, merge, chord in self._proposals(np.random.default_rng(stream)):
            result = self._attempt(mode, merge, chord, seed, baselines)
            if result is None:
                continue
            attempt, proposal = result
            event['attempts'].append(attempt)
            loss = attempt['newTrace'][attempt['best']]['loss']
            threshold = min(s['loss'] for s in attempt['oldTrace']) - 1e-12
            if loss < threshold and loss < best:
                best, chosen = loss, proposal
                event['winner'] = len(event['attempts'])-1
        if chosen is not None:
            winner = event['attempts'][event['winner']]
            self._apply_repair(winner, chosen)
            event['reason'] = '采纳原地重切' if winner['mode'] == 'local' else '采纳跨区再分配'
        elif event['attempts']:
            event['reason'] = '没有候选比当前及旧结构试探最优值均降低超过 1e-12'
        return event
