"""T1 exchanges with matched two-endpoint counterfactuals."""
from copy import copy

import numpy as np

from energy import _edges
from mesh import Simulation, _local_solver, _validator


def _connect(energy, faces, nv):
    """Share immutable image integrals, rebuilding only mesh-dependent arrays."""
    model = copy(energy)
    model.edges = _edges(faces)
    model.nf, model.nv = len(faces), nv
    rings = np.array([k for f in faces for k in [len(f), *f]], np.int32)
    edges = np.ascontiguousarray(model.edges[:, :2])
    return model, rings, edges


def _rewire(old, u, v):
    """Keep u in the first old face and v in the second; reverse the new seam."""
    a, b, c, d = [ring.copy() for ring in old]
    a.remove(v)
    b.remove(u)
    c.insert(c.index(u), v)
    d.insert(d.index(v), u)
    return [a, b, c, d]


class _Patch:
    """Integrate only the four affected faces, with u and v at indices 0 and 1."""

    def __init__(self, energy, faces, index):
        rings = [[index[i] for i in ring] for ring in faces]
        self.energy, self.rings, self.edges = _connect(energy, rings, len(index))
        self.size = np.array([energy.w, energy.h])
        self.order = np.arange(len(index), dtype=np.int32)
        self.bad = np.zeros(len(index), dtype=bool)

    def valid(self, p):
        """Newly opened endpoints must remain strictly inside the frame."""
        if np.any(p[:2] <= 0) or np.any(p[:2] >= self.size):
            return False
        self.bad.fill(False)
        _validator()(p, self.rings, 4, self.edges, len(self.edges), self.bad)
        return not self.bad.any()

    def trial(self, p, result, offset, lr, steps):
        """Use independent fresh Adam moments and retain uphill intermediate states."""
        p = p.copy()
        delta = np.zeros_like(p)
        m = v = 0.
        trace = []
        for t in range(steps + 1):
            loss, colors, grad = result
            trace.append(dict(xy=p[:2].tolist(), colors=colors.tolist(), loss=loss + offset))
            if t == steps:
                break
            g = grad[:2]
            m = .9*m + .1*g
            v = .999*v + .001*g*g
            delta[:2] = -lr*(m/(1-.9**(t+1)))/(np.sqrt(v/(1-.999**(t+1))) + 1e-8)
            _local_solver()(p, delta, self.order, len(p), self.rings, 4,
                            self.edges, len(self.edges), *self.size)
            result = self.energy.evaluate(p)
        return trace

    def opening(self, p, old, index, uv):
        """Prefer the perpendicular opening, also trying a direction from outer arms."""
        u, v = p[:2]
        middle = (u + v) * .5
        a, b = old[:2]
        left, right = a.index(uv[0]), b.index(uv[1])
        arms = p[[index[a[left-1]], index[a[(left+2) % len(a)]],
                  index[b[right-1]], index[b[(right+2) % len(b)]]]]
        scale = np.median(np.linalg.norm(arms-middle, axis=1))
        x, y = v - u
        sides = arms[0] + arms[1] - arms[2] - arms[3]
        candidate, result = None, None
        test = p.copy()
        for direction in (np.array([-y, x]), sides):
            length = np.linalg.norm(direction)
            if length <= 1e-9:
                continue
            unit = direction / length
            for r in (.01, .1, .25, .5):
                vector = unit * (r*scale)
                test[0], test[1] = middle + vector, middle - vector
                if not self.valid(test):
                    continue
                current = self.energy.evaluate(test)
                if result is None or current[0] < result[0]:
                    candidate, result = test.copy(), current
        return candidate, result


class TopologySimulation(Simulation):
    """Allow explicit, strictly beneficial T1 exchanges between local Adam steps."""

    def __init__(self, image, count, seed, optimizer, lr, *, initial=None):
        super().__init__(image, count, seed, optimizer, lr, strategy="local")
        if initial is not None:
            points, rings = initial
            pts = np.array(points, dtype=np.float64, order="C", copy=True)
            self.faces = [list(map(int, ring)) for ring in rings]
            if (pts.ndim != 2 or pts.shape[1] != 2 or len(self.faces) != count
                    or {i for ring in self.faces for i in ring} != set(range(len(pts)))):
                raise ValueError("初始网格的点、面或索引无效。")
            self._energy, self._rings, self._edges = _connect(self._energy, self.faces, len(pts))
            self.points = pts
            self.fixed = (pts == 0) | (pts == self.size)
            self.pinned = np.zeros(len(pts), dtype=bool)
            if not np.isfinite(pts).all() or self._violations(pts).any():
                raise ValueError("初始网格非法。")
            self.loss, self.colors, self.gradient = self._energy.evaluate(pts)
            self.delta = np.zeros_like(pts)
            self._reset_momentum()
        self._index()

    def _index(self):
        """Cache incidence until an exchange changes the face rings."""
        self._incident = [set() for _ in self.points]
        self._seams = {}
        self._neighbors = set()
        for face, ring in enumerate(self.faces):
            for u in ring:
                self._incident[u].add(face)
        for u, v, a, b in self._energy.edges.tolist():
            if b < 0:
                if not np.any(self.fixed[u] & self.fixed[v] & (self.points[u] == self.points[v])):
                    raise ValueError("初始网格存在未封闭内边。")
                continue
            if (a, b) in self._neighbors:
                raise ValueError("不同区域不能有多条共同边。")
            self._neighbors.update(((a, b), (b, a)))
            self._seams[u, v] = (a, b)
            self._seams[v, u] = (b, a)

    def _ids(self, u, v):
        """Check local degree, available faces and uniqueness of the new adjacency."""
        pair = self._seams.get((u, v))
        if pair is None or self.pinned[u] or self.pinned[v]:
            return None
        if self.fixed[u].any() or self.fixed[v].any():
            return None
        a, b = pair
        if min(len(self.faces[a]), len(self.faces[b])) < 4:
            return None
        if len(self._incident[u]) != 3 or len(self._incident[v]) != 3:
            return None
        c, = self._incident[u].difference(pair)
        d, = self._incident[v].difference(pair)
        if c != d and (c, d) not in self._neighbors:
            return [a, b, c, d]

    def eligible(self):
        """Enumerate once per undirected edge; an intervening change may invalidate it."""
        return [(u, v) for u, v in self._seams if u < v and self._ids(u, v)]

    def exchange(self, u, v, trials=0):
        """Evaluate both branches in isolation and commit a full-mesh verified gain."""
        if not isinstance(trials, (int, np.integer)) or trials not in (0, 6):
            raise ValueError("局部试探步数仅支持 0 或 6。")
        if not all(isinstance(i, (int, np.integer)) for i in (u, v)):
            return None
        u, v = int(u), int(v)
        ids = self._ids(u, v)
        if ids is None:
            return None
        old = [self.faces[i] for i in ids]
        new = _rewire(old, u, v)
        keys = list(dict.fromkeys([u, v] + [i for ring in old for i in ring]))
        index = {i: k for k, i in enumerate(keys)}
        p = self.points[keys]
        proposed = _Patch(self._energy, new, index)
        start, trial = proposed.opening(p, old, index, (u, v))
        if start is None:
            return None
        baseline = _Patch(self._energy, old, index)
        initial = baseline.energy.evaluate(p)
        # The full image's squared norm appears in both patch evaluations.
        offset = self.loss - initial[0]
        if trials == 0 and trial[0] + offset >= self.loss - 1e-12:
            return None
        before = dict(xy=p[:2].tolist(), colors=self.colors[ids].tolist(), loss=self.loss)
        old_trace = baseline.trial(p, initial, offset, self.lr, trials)
        old_trace[0] = before
        new_trace = proposed.trial(start, trial, offset, self.lr, trials)
        best = min(range(trials + 1), key=lambda i: new_trace[i]["loss"])
        threshold = min(t["loss"] for t in old_trace) - 1e-12
        if new_trace[best]["loss"] >= threshold:
            return None
        checked = copy(self)
        checked.faces = self.faces.copy()
        for i, ring in zip(ids, new):
            checked.faces[i] = ring
        checked._energy, checked._rings, checked._edges = _connect(
            self._energy, checked.faces, len(self.points))
        candidate = self.points.copy()
        candidate[[u, v]] = new_trace[best]["xy"]
        if checked._violations(candidate).any():
            return None
        loss, colors, gradient = checked._energy.evaluate(candidate)
        if loss >= threshold:
            return None
        new_trace[best].update(loss=loss, colors=colors[ids].tolist())
        checked._index()
        self.faces, self._energy = checked.faces, checked._energy
        self._edges, self._rings = checked._edges, checked._rings
        self._incident, self._seams = checked._incident, checked._seams
        self._neighbors = checked._neighbors
        self.loss, self.colors, self.gradient = loss, colors, gradient
        self.delta = candidate - self.points
        self.points = candidate
        self._m[[u, v]] = self._v[[u, v]] = 0
        # A column broadcasts the independent bias-correction ages over x and y.
        if np.isscalar(self._t):
            self._t = np.full((len(candidate), 1), self._t, dtype=np.int64)
        self._t[[u, v]] = 0
        self.event = "exchange"
        return dict(step=self.iteration, uv=[u, v], ids=ids, oldFaces=old, newFaces=new,
                    before=before, oldTrace=old_trace, newTrace=new_trace, best=best)
