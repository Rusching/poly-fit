"""Fit images locally with flat-colored polygons and a shared planar mesh."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from growth import GrowthSimulation
from reduce import ReduceSimulation
from topology_trials import search


def load_image(source):
    """Normalize photos and uint8 arrays to opaque RGB, up to 512 px."""
    if isinstance(source, np.ndarray):
        if source.dtype != np.uint8 or source.ndim != 3 or source.shape[-1] != 3:
            raise ValueError("Expected an H×W×3 uint8 array.")
        photo = Image.fromarray(source)
    else:
        with Image.open(source) as original:
            photo = ImageOps.exif_transpose(original).convert('RGBA')
        photo = Image.alpha_composite(Image.new("RGBA", photo.size, "white"), photo).convert("RGB")
    photo.thumbnail((512, 512), Image.Resampling.LANCZOS)
    if min(photo.size) < 2:
        raise ValueError("Both dimensions must be at least two pixels.")
    return np.asarray(photo)


class Session:
    """Advance one mesh on demand, sharing the experiment schedule at 200 steps."""

    def __init__(self, image, polygons=30, method='growth', initial_polygons=None,
                 steps=200, seed=42, lr=.65, t1=True, merge='M2'):
        if method not in ('random', 'growth', 'reduction') or merge not in ('M1', 'M2'):
            raise ValueError("Unknown method or merge rule.")
        if type(polygons) != int or not 2 <= polygons <= 500:
            raise ValueError("Choose 2–500 target polygons.")
        if type(steps) != int or not 2 <= steps <= 1000:
            raise ValueError("Choose 2–1000 steps.")
        if type(seed) != int or not 0 <= seed < 2**32 or type(t1) != bool:
            raise ValueError("Choose a 32-bit unsigned seed and a boolean T1 setting.")
        if type(lr) not in (int, float) or not 0 < lr <= 100:
            raise ValueError("Learning rate must be in (0,100].")
        default = dict(random=polygons, growth=1, reduction=max(240, 2*polygons))
        start = default[method] if initial_polygons is None else initial_polygons
        if type(start) != int or not 1 <= start <= 1000:
            raise ValueError("Initial polygon count out of range.")
        if not dict(random=start == polygons, growth=start < polygons,
                    reduction=start > polygons)[method]:
            raise ValueError("Initial and target counts do not match the method.")
        self.seed, self.target, self.start, self.steps = seed, polygons, start, steps
        self.t1, self.merge = t1, merge
        self.warmup, self.deadline = steps // 10, steps * 3 // 5
        self.shape = image.shape[:2]
        cls = ReduceSimulation if method == 'reduction' else GrowthSimulation
        begin = perf_counter()
        self.sim = cls(image/255., start, seed, 'adam', lr)
        self.seconds = perf_counter() - begin

    def frame(self):
        """Copy a frame before another step changes the topology."""
        sim = self.sim
        return dict(p=sim.points.tolist(), f=[list(map(int, r)) for r in sim.faces],
                    c=np.clip(np.rint(255*sim.colors), 0, 255).astype('uint8').tolist(),
                    loss=float(sim.loss), seconds=self.seconds)

    def advance(self):
        """Apply Adam, optional T1 and scheduled edits, preserving all old momenta."""
        sim = self.sim
        if sim.iteration >= self.steps:
            raise ValueError("Run already complete.")
        begin = perf_counter()
        sim.step()
        step = sim.iteration
        if self.t1 and step % 10 == 0:
            search(sim, 'D', self.seed)
        if self.warmup < step <= self.deadline:
            amount = abs(self.target-self.start)*(step-self.warmup)//(self.deadline-self.warmup)
            count = self.start + (amount if self.target > self.start else -amount)
            while len(sim.faces) < count:
                if sim.grow(self.seed) is None:
                    break
            while len(sim.faces) > count:
                if sim.reduce_one(self.merge, self.seed)['winner'] < 0:
                    break
            if step == self.deadline and len(sim.faces) != self.target:
                raise ValueError(f"Only reached {len(sim.faces)} faces. Try a different seed or more steps.")
        self.seconds += perf_counter() - begin
        return self.frame()


class Result:
    """Keep fitted geometry and replay states, without the original image."""

    def __init__(self, shape, frames):
        self.height, self.width = shape
        self.frames = frames
        end = frames[-1]
        self.points, self.faces, self.colors = end['p'], end['f'], end['c']
        self.loss = end['loss']

    def save(self, path):
        """Render a supersampled bitmap or resolution-independent vector drawing."""
        path = Path(path)
        rings = [[self.points[i] for i in ring] for ring in self.faces]
        w, h = self.width, self.height
        if path.suffix.lower() == '.svg':
            lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">']
            for ring, rgb in zip(rings, self.colors):
                coords = ' '.join(f'{x:.8f},{y:.8f}' for x, y in ring)
                color = '#%02x%02x%02x' % tuple(rgb)
                lines.append(f'<polygon fill="{color}" points="{coords}"/>')
            path.write_text('\n'.join(lines+['</svg>']), encoding='utf-8')
        elif path.suffix.lower() == '.png':
            canvas = Image.new('RGB', (4*w, 4*h))
            draw = ImageDraw.Draw(canvas)
            for ring, rgb in zip(rings, self.colors):
                draw.polygon([(round(4*x), round(4*y)) for x, y in ring], tuple(rgb))
            canvas.resize((w,h), Image.Resampling.LANCZOS).save(path)
        else:
            raise ValueError("Use a .png or .svg extension.")

    def export_replay(self, path):
        """Package a standalone viewer with geometry, colors, losses and times."""
        template = Path(__file__).with_name('web') / 'standalone.html'
        payload = dict(width=self.width, height=self.height, frames=self.frames)
        data = json.dumps(payload, allow_nan=False, separators=(',', ':'))
        Path(path).write_text(template.read_text(encoding='utf-8').replace('/*DATA*/', data), encoding='utf-8')


def fit(image, polygons=30, method='growth', initial_polygons=None, steps=200,
        seed=42, lr=.65, t1=True, merge='M2'):
    """Optimize an image file or H×W×3 uint8 array and retain each completed step."""
    session = Session(load_image(image), polygons, method, initial_polygons, steps, seed, lr, t1, merge)
    frames = [session.frame()]
    frames.extend(session.advance() for _ in range(steps))
    return Result(session.shape, frames)


def main():
    """Write a PNG, SVG or HTML using the same interface as the Python entry point."""
    parser = argparse.ArgumentParser(prog="poly-fit", description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('-o', '--output', type=Path)
    parser.add_argument('--polygons', type=int, default=30)
    parser.add_argument('--method', choices=['random','growth','reduction'], default='growth')
    parser.add_argument('--initial-polygons', type=int)
    parser.add_argument('--steps', type=int, default=200)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--lr', type=float, default=.65)
    parser.add_argument('--no-t1', dest='t1', action='store_false')
    parser.add_argument('--merge', choices=['M1','M2'], default='M2')
    args = vars(parser.parse_args())
    path = args.pop('output') or args['image'].with_suffix('.fit.svg')
    if path.resolve() == args['image'].resolve():
        parser.error("Choose an output other than the input image.")
    try:
        result = fit(**args)
        if path.suffix.lower() == '.html':
            result.export_replay(path)
        else:
            result.save(path)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(f"{path}  ·  {len(result.faces)} faces  ·  RGB MSE {result.loss:.7f}")


if __name__ == '__main__':
    main()
