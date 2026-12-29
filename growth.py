"""Add one shared chord at a time, scored by the exact RGB reconstruction loss."""
from copy import copy
from itertools import combinations

import numpy as np

from relocate import AllocationSimulation, _insert, _split, _valid
from t1 import _connect


class GrowthSimulation(AllocationSimulation):
    """Grow a rectangle or an existing Voronoi mesh without restarting Adam."""

    def __init__(self, image, count, seed, optimizer, lr):
        single = type(count) is int and count == 1
        super().__init__(image, 2 if single else count, seed, optimizer, lr)
        if single:
            w, h = self.size
            self.points = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=float)
            self.faces = [[0, 1, 2, 3]]
            self._energy, self._rings, self._edges = _connect(self._energy, self.faces, 4)
            self.fixed = np.ones_like(self.points, dtype=bool)
            self.pinned = np.zeros(4, dtype=bool)
            self.delta = np.zeros_like(self.points)
            self.loss, self.colors, self.gradient = self._energy.evaluate(self.points)
            self._reset_momentum()
            self._index()

    def _chords(self, parents, rng):
        """Cache local ring layouts across parents of equal size."""
        layouts = {}
        for parent in parents:
            ring = self.faces[parent]
            n = len(ring)
            points = np.zeros((n+2, 2))
            points[2:] = self.points[ring]
            indices = list(range(2, n+2))
            if n not in layouts:
                layouts[n] = _connect(self._energy, [indices], len(points))
            initial = layouts[n][0].evaluate(points)[0]
            vectors = np.roll(points[2:], -1, axis=0) - points[2:]
            pairs = list(combinations(range(n), 2))
            order = rng.permutation(len(pairs))
            for k, fractions in enumerate(rng.uniform(.06, .94, (16, 2))):
                i, j = pairs[order[k % len(order)]]
                key = n, i, j
                if key not in layouts:
                    children = _split(indices, i, j, 0, 1)
                    layouts[key] = _connect(self._energy, children, len(points))
                model = layouts[key]
                points[0] = points[2+i] + fractions[0]*vectors[i]
                points[1] = points[2+j] + fractions[1]*vectors[j]
                if _valid(model, points):
                    gain = initial - model[0].evaluate(points)[0]
                    yield [parent, *points[:2].ravel().tolist(), gain], (i, j), fractions

    def _trial(self, chord):
        """Slide both endpoints along their hosts with independent fresh moments."""
        candidate, (i, j), fractions = chord
        parent = candidate[0]
        ring = self.faces[parent]
        u, v = len(self.points), len(self.points)+1
        ids = [parent, len(self.faces)]
        old = [ring, []]
        new = list(_split(ring, i, j, u, v))
        starts = [ring[i], ring[j]]
        ends = [ring[i+1], ring[(j+1) % len(ring)]]
        for a, b, vertex in zip(starts, ends, (u, v)):
            if (a, b) in self._seams:
                neighbor = self._seams[a, b][1]
                ids.append(neighbor)
                old.append(self.faces[neighbor])
                new.append(_insert(self.faces[neighbor], a, vertex))

        previous = _connect(self._energy, [ring, *old[2:]], u)[0]
        offset = self.loss - previous.evaluate(self.points)[0]
        model = _connect(self._energy, new, u+2)
        origins = self.points[starts]
        vectors = self.points[ends] - origins
        lengths = np.linalg.norm(vectors, axis=1)
        tangents = vectors / lengths[:, None]
        distances = fractions * lengths
        points = np.vstack((self.points, origins + fractions[:, None]*vectors))
        if not _valid(model, points):
            return None

        trace = []
        m = var = 0.
        for t in range(7):
            loss, colors, gradient = model[0].evaluate(points)
            trace.append(dict(xy=points[u:].tolist(), colors=colors.tolist(), loss=loss+offset))
            if t == 6:
                break
            grad = (gradient[u:]*tangents).sum(axis=1)
            m = .9*m + .1*grad
            var = .999*var + .001*grad*grad
            update = -self.lr*(m/(1-.9**(t+1))) / (np.sqrt(var/(1-.999**(t+1))) + 1e-8)
            for k in range(2):
                saved = points[u+k].copy()
                for depth in range(9):
                    distance = distances[k] + update[k] / (2**depth)
                    if not 0 < distance < lengths[k]:
                        continue
                    points[u+k] = origins[k] + distance*tangents[k]
                    if _valid(model, points):
                        distances[k] = distance
                        break
                    points[u+k] = saved

        before_colors = [self.colors[parent].tolist(), [], *self.colors[ids[2:]].tolist()]
        before = dict(xy=[], colors=before_colors, loss=self.loss)
        return dict(kind='split', step=self.iteration, uv=[u, v], ids=ids,
                    oldFaces=old, newFaces=new, before=before, newTrace=trace,
                    best=min(range(7), key=lambda k: trace[k]['loss']))

    def _add_face(self, event):
        """Validate the complete expanded mesh before replacing the live state."""
        selected = event['newTrace'][event['best']]
        checked = copy(self)
        checked.faces = self.faces + [[]]
        for i, ring in zip(event['ids'], event['newFaces']):
            checked.faces[i] = ring
        xy = np.array(selected['xy'])
        checked.points = np.vstack((self.points, xy))
        checked.fixed = np.vstack((self.fixed, (xy == 0) | (xy == self.size)))
        checked._energy, checked._rings, checked._edges = _connect(
            self._energy, checked.faces, len(checked.points))
        corners = checked.fixed.all(axis=1)
        degrees = np.bincount(checked._edges.ravel(), minlength=len(checked.points))
        if (len(checked._edges) != len(self._edges)+3 or corners.sum() != 4
                or np.any(degrees != 3-corners) or checked._violations(checked.points).any()):
            return False
        checked._index()
        checked.loss, checked.colors, checked.gradient = checked._energy.evaluate(checked.points)
        if checked.loss > self.loss + 1e-12:
            return False
        event['neutral'] = self.loss - checked.loss <= 1e-12
        selected.update(loss=checked.loss, colors=checked.colors[event['ids']].tolist())
        checked.pinned = np.append(self.pinned, [False, False])
        checked.delta = np.zeros_like(checked.points)
        checked._m = np.vstack((self._m, np.zeros_like(xy)))
        checked._v = np.vstack((self._v, np.zeros_like(xy)))
        ages = np.broadcast_to(self._t, (len(self.points), 1))
        checked._t = np.vstack((ages, np.zeros((2, 1), dtype=np.int64)))
        checked.event = 'split'
        self.__dict__.update(vars(checked))
        return True

    def grow(self, seed):
        """Rank legal chords by initial gain and accept the best refined proposal."""
        stream = np.random.SeedSequence(seed, spawn_key=(3, self.iteration, len(self.faces)))
        rng = np.random.default_rng(stream)
        _, errors = self._statistics()
        order = np.argsort(-errors, kind='stable').tolist()
        chords = list(self._chords(order[:12], rng))
        if not chords:
            chords = list(self._chords(order[12:24] or order[:12], rng))
        candidates = [entry[0] for entry in chords]
        ranked = sorted(range(len(chords)), key=lambda i: -candidates[i][-1])
        trials = []
        for i in ranked[:3]:
            event = self._trial(chords[i])
            if event is not None:
                event['chosen'] = i
                trials.append(event)
        for event in sorted(trials, key=lambda e: e['newTrace'][e['best']]['loss']):
            if self._add_face(event):
                event['candidates'] = candidates
                event['finalists'] = [dict(index=e['chosen'], trace=[
                    [*s['xy'][0], *s['xy'][1], s['loss']] for s in e['newTrace']
                ]) for e in trials]
                return event
