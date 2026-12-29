"""Exact piecewise-constant RGB reconstruction on a fixed polygon mesh."""
import ctypes as ct
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Lock

import numpy as np


_ROOT = Path(__file__).resolve().parent
_BUILD_LOCK = Lock()


@lru_cache(maxsize=None)
def load_library(stem="energy"):
    """Compile a local translation unit once per source version."""
    source = _ROOT / f"{stem}.cpp"
    version = sha256(source.read_bytes()).hexdigest()[:16]
    suffix = ".dll" if sys.platform == "win32" else ".so"
    build = _ROOT / ".build"
    lib = build / f"{stem}-{version}{suffix}"
    with _BUILD_LOCK:
        if not lib.is_file():
            build.mkdir(exist_ok=True)
            flags = ["-std=c++17", "-O3", "-shared", "-static-libgcc", "-static-libstdc++"]
            if sys.platform != "win32":
                flags.append("-fPIC")
            with tempfile.TemporaryDirectory(dir=build) as scratch:
                output = Path(scratch) / lib.name
                try:
                    subprocess.run(
                        ["g++", *flags, source.name, "-o", str(output.relative_to(_ROOT))],
                        cwd=_ROOT, capture_output=True, check=True,
                    )
                except FileNotFoundError as exc:
                    raise RuntimeError("找不到 g++，请安装支持 C++17 的编译器并加入 PATH。") from exc
                except subprocess.CalledProcessError as exc:
                    detail = exc.stderr.decode(errors="replace")
                    raise RuntimeError(f"{source.name} 编译失败，请检查 g++。\n{detail}") from exc
                if not lib.exists():
                    output.replace(lib)
    return ct.CDLL(str(lib))


@lru_cache(maxsize=1)
def load():
    """Bind the native evaluator with typed contiguous array arguments."""
    fn = load_library().evaluate
    doubles = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS,ALIGNED")
    indices = np.ctypeslib.ndpointer(dtype=np.int32, flags="C_CONTIGUOUS,ALIGNED")
    fn.argtypes = [ct.c_int] * 4 + [
        doubles, ct.c_double, indices, doubles, doubles, doubles, doubles,
    ]
    fn.restype = ct.c_int
    return fn


def _edges(faces):
    """Store each oriented edge with its incident face and optional neighbor."""
    edges = {}
    for face_id, face in enumerate(faces):
        if len(face) < 3 or len(set(face)) != len(face):
            raise ValueError("面环需包含至少三个不同顶点，且不重复首点。")
        for i, b in enumerate(face):
            if not isinstance(b, (int, np.integer)) or not 0 <= b < 2**30:
                raise ValueError("顶点索引无效。")
            a = face[i - 1]
            key = min(a, b), max(a, b)
            prev = edges.get(key)
            if prev is None:
                edges[key] = [a, b, face_id, -1]
            elif prev[0] == b and prev[3] == -1:
                prev[3] = face_id
            else:
                raise ValueError("公共边必须由两个面沿相反方向共享。")
    if not edges:
        raise ValueError("缺少多边形。")
    return np.array(list(edges.values()), dtype=np.int32)


class Energy:
    """Cache RGB row primitives and fixed adjacency for repeated evaluations."""

    def __init__(self, image, faces):
        image = np.asarray(image, dtype=np.float64)
        if (image.ndim != 3 or image.shape[2] != 3 or not image.size
                or not np.isfinite(image).all() or image.min() < 0 or image.max() > 1):
            raise ValueError("需要非空且数值在 [0,1] 内的 H×W×3 RGB 图片。")
        self.h, self.w = image.shape[:2]
        self.edges = _edges(faces)
        self.nf = len(faces)
        self.nv = int(self.edges[:, :2].max()) + 1
        self.squares = np.sum(image * image)
        self.prefix = np.zeros((self.h, self.w + 1, 3))
        np.cumsum(image, axis=1, out=self.prefix[:, 1:])
        self._fn = load()

    def evaluate(self, points):
        """Return MSE, optimal face colors and unconstrained shared-edge gradient."""
        points = np.ascontiguousarray(points, dtype=np.float64)
        if (points.shape != (self.nv, 2) or not np.isfinite(points).all()
                or points.min() < 0 or points[:, 0].max() > self.w
                or points[:, 1].max() > self.h):
            raise ValueError("顶点位置无效或超出画布。")
        colors = np.empty((self.nf, 3))
        gradient = np.zeros_like(points)
        loss = np.empty(1)
        status = self._fn(self.w, self.h, self.nf, len(self.edges), self.prefix,
                          self.squares, self.edges, points, colors, gradient, loss)
        if status == 1:
            raise ValueError("存在退化边、退化面或面环方向不正确。")
        if status:
            raise ValueError("网格积分失败，请检查多边形是否完整覆盖画布。")
        return float(loss[0]), colors, gradient
