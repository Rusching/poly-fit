"""Fixed-connectivity polygon optimization on a rectangular image."""
import ctypes as ct
from functools import lru_cache

import numpy as np
from scipy.spatial import QhullError, Voronoi

from energy import Energy, load_library


def _voronoi(size, count, seed):
    """Reflection makes each side of the image an exact Voronoi bisector."""
    sites = np.random.default_rng(seed).random((count, 2)) * size
    images = [sites]
    for axis in (0, 1):
        for side in (0, size[axis]):
            reflected = sites.copy()
            reflected[:, axis] = 2 * side - sites[:, axis]
            images.append(reflected)
    try:
        diagram = Voronoi(np.concatenate(images))
    except QhullError as exc:
        raise ValueError("随机站点退化，请更换种子。") from exc
    regions = [diagram.regions[r] for r in diagram.point_region[:count]]
    indices = sorted({i for region in regions for i in region})
    if not indices or indices[0] < 0:
        raise ValueError("初始剖分未封闭，请更换种子。")
    points = diagram.vertices[indices]
    points[np.abs(points) < 1e-9] = 0
    points = np.where(np.abs(points - size) < 1e-9, size, points)
    lookup = dict(zip(indices, range(len(indices))))
    faces = []
    for region in regions:
        ring = [lookup[i] for i in region]
        a, b, c = points[ring[:3]]
        if (b[0]-a[0]) * (c[1]-a[1]) < (b[1]-a[1]) * (c[0]-a[0]):
            ring.reverse()
        faces.append(ring)
    return points, faces


@lru_cache(maxsize=1)
def _validator():
    """Bind the sweep-line collision checker."""
    fn = load_library("mesh_native").violations
    array = np.ctypeslib.ndpointer
    ints = array(dtype=np.int32, flags="C_CONTIGUOUS")
    fn.argtypes = [array(dtype=np.float64, flags="C_CONTIGUOUS"), ints, ct.c_int,
                   ints, ct.c_int, array(dtype=np.bool_, flags="C_CONTIGUOUS")]
    fn.restype = None
    return fn


@lru_cache(maxsize=1)
def _local_solver():
    """Bind the native one-vertex-at-a-time geometry update."""
    fn = load_library("mesh_native").local_step
    array = np.ctypeslib.ndpointer
    ints = array(dtype=np.int32, flags="C_CONTIGUOUS")
    doubles = array(dtype=np.float64, flags="C_CONTIGUOUS")
    fn.argtypes = [doubles, doubles, ints, ct.c_int, ints, ct.c_int, ints,
                   ct.c_int, ct.c_int, ct.c_int]
    fn.restype = None
    return fn


class Simulation:
    """Track constrained Adam or SGD steps, manual edits and reproducible snapshots."""

    def __init__(self, image, count, seed, optimizer, lr, strategy="group"):
        image = np.asarray(image)
        if image.ndim != 3 or not image.size:
            raise ValueError("需要非空 RGB 图片。")
        if type(count) is not int or not 2 <= count <= 1000:
            raise ValueError("面数应为 2 到 1000 的整数。")
        if type(seed) is not int or seed < 0:
            raise ValueError("种子应为非负整数。")
        if optimizer not in ("adam", "sgd") or not np.isfinite(lr) or lr <= 0:
            raise ValueError("请选择 Adam 或 SGD，并设置正学习率。")
        if strategy not in ("group", "local"):
            raise ValueError("回退方式仅支持 group 或 local。")
        self.optimizer, self.lr, self.strategy = optimizer, float(lr), strategy
        if strategy == "local":
            stream = np.random.SeedSequence(seed, spawn_key=(0,))
            self._order_rng = np.random.default_rng(stream)
        self.size = np.array(image.shape[1::-1])
        self.points, self.faces = _voronoi(self.size, count, seed)
        self.fixed = (self.points == 0) | (self.points == self.size)
        self.pinned = np.zeros(len(self.points), dtype=bool)
        self._rings = np.array([k for f in self.faces for k in [len(f), *f]], np.int32)
        self._energy = Energy(image, self.faces)
        self._edges = np.ascontiguousarray(self._energy.edges[:, :2])
        if self._violations(self.points).any():
            raise ValueError("初始网格存在几何退化，请更换种子。")
        self.loss, self.colors, self.gradient = self._energy.evaluate(self.points)
        self.iteration = 0
        self.event = "init"
        self.delta = np.zeros_like(self.points)
        self._reset_momentum()

    def _reset_momentum(self):
        """Discard the previous optimizer trajectory after intervention."""
        self._m = np.zeros_like(self.points)
        self._v = np.zeros_like(self.points)
        self._t = 0

    def _violations(self, points):
        """Detect boundary changes, degenerate faces and edge collisions."""
        outside = (points <= 0) | (points >= self.size)
        bad = np.any(np.where(self.fixed, points != self.points, outside), axis=1)
        _validator()(points, self._rings, len(self.faces), self._edges, len(self._edges), bad)
        return bad

    def frame(self):
        """Return a snapshot independent of later changes."""
        return dict(points=self.points.copy(), colors=self.colors.copy(),
                    gradient=self.gradient.copy(), delta=self.delta.copy(),
                    pins=np.flatnonzero(self.pinned).tolist(), loss=self.loss,
                    iteration=self.iteration, event=self.event)

    def _accept(self, candidate, event):
        """Evaluate before committing to keep failed edits atomic."""
        result = self._energy.evaluate(candidate)
        self.loss, self.colors, self.gradient = result
        self.delta = candidate - self.points
        self.points = candidate
        self.event = event

    def _editable(self, index):
        """Corners are permanently anchored, independent of user pins."""
        if type(index) is not int or not 0 <= index < len(self.points):
            raise ValueError("顶点编号无效。")
        if self.fixed[index].all():
            raise ValueError("画布四角不可编辑。")

    def move(self, index, x, y):
        """Project edge handles onto their side and reject illegal placements."""
        self._editable(index)
        if self.pinned[index]:
            raise ValueError("请先解锁此顶点。")
        if not np.isfinite([x, y]).all():
            raise ValueError("坐标必须为有限数值。")
        candidate = self.points.copy()
        candidate[index] = np.where(self.fixed[index], self.points[index], [x, y])
        if self._violations(candidate).any():
            raise ValueError("此次拖动会导致越界、相交或退化，已保留原位置。")
        self._accept(candidate, "move")
        self._reset_momentum()
        return self.frame()

    def pin(self, index):
        """Toggle a user constraint without changing geometry or iteration count."""
        self._editable(index)
        self.pinned[index] = not self.pinned[index]
        self.event = "pin" if self.pinned[index] else "unpin"
        self.delta = np.zeros_like(self.points)
        self._reset_momentum()
        return self.frame()

    def _backtrack(self, displacement):
        """Apply the same proposals with sequential or grouped collision recovery."""
        if self.strategy == "local":
            candidate = self.points.copy()
            order = self._order_rng.permutation(len(candidate)).astype(np.int32)
            _local_solver()(candidate, displacement, order, len(order), self._rings,
                            len(self.faces), self._edges, len(self._edges), *self.size)
            return self.points if self._violations(candidate).any() else candidate
        candidate = self.points + displacement
        for retry in range(14):
            bad = self._violations(candidate)
            if not bad.any():
                return candidate
            if retry < 8:
                candidate[bad] = (candidate[bad] + self.points[bad]) * 0.5
            else:
                candidate[bad] = self.points[bad]
        return self.points

    def step(self):
        """Apply one constrained update using the true MSE gradient."""
        g = self.gradient.copy()
        g[self.fixed] = 0
        g[self.pinned] = 0
        if self.optimizer == "adam":
            t = self._t + 1
            m = 0.9 * self._m + 0.1 * g
            v = 0.999 * self._v + 0.001 * g * g
            d = -self.lr * (m / (1 - 0.9**t)) / (np.sqrt(v / (1 - 0.999**t)) + 1e-8)
        else:
            d = -self.lr * g
        candidate = self._backtrack(d)
        rejected = np.any(d) and np.array_equal(candidate, self.points)
        self._accept(candidate, "rejected" if rejected else "step")
        if self.optimizer == "adam":
            self._t, self._m, self._v = t, m, v
        self.iteration += 1
        return self.frame()
