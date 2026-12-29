# poly-fit

**How much can 30 polygons capture?**

[**Live demo ↗**](https://rusching.github.io/poly-fit/)  ·  [How it works](#how-it-works)  ·  [Run locally](#run-locally)  ·  [中文](README.zh-CN.md)

poly-fit approximates an image with a small set of flat-colored polygons. The solver moves shared vertices, swaps neighbors, splits faces and removes seams. A single RGB error guides those choices.

![The same red fox fitted by random initialization, growth and reduction](docs/fox.gif)

Each column starts from a different number of faces. Left to right, a random 30-face partition moves its vertices, a single rectangle grows to 30, and a dense mesh merges from 240 down to 30. The animation samples real solver states. All three paths use the same input and seed. Shared vertices can move, and local exchanges can change which faces touch.

## Explore the gallery

Open the [interactive gallery](https://rusching.github.io/poly-fit/#gallery) in a modern browser. Drag the divider across a portrait, switch between 30, 80 and 240 faces or replay a single merge to see the boundary it removes. All paths in the synchronized player use the same image and seed.

- **Featured** includes seven AI-generated images and five travel photographs by Rusching. Try the shadow across *Vermilion Profile* or the reflections in *Salt Lake at Dusk*.
- **Study images** contains the 12 examples used for the results below. Select **Overlay** and **Reference lines** to see which hand-traced boundaries survive. The six synthetic fixtures test recovery of known partitions.

[Download the offline demo](https://github.com/Rusching/poly-fit/releases/download/v0.1.0/poly-fit-v0.1.0.html) to replay the same examples without a server. The live solver and manual editor run locally.

## Run locally

Download the [source code](https://github.com/Rusching/poly-fit/releases/tag/v0.1.0) or clone this repository into a writable folder. A local installation of **Python 3.10+** and **g++ with C++17 support** is needed for fitting. Put the compiler on PATH. From the project folder run

```sh
python -m pip install -r requirements.txt
python server.py --preview
```

On Windows you can then double-click **preview.cmd**. The server listens on 127.0.0.1 and opens your browser. Stop it with Ctrl+C. Native libraries are built from the included source into `.build` on first use. The gallery is in English and the live research controls are in Chinese.

| Explore | What to try |
|---|---|
| **Gallery** | Select either collection and pick an image. Compare its original with 30, 80 and 240 faces. Switch between Growth and Random. |
| **Compare** | Scrub any of the 201 recorded frames. Overlay the edges or the hand-traced evaluation lines and click to zoom. |
| **Inspect each split and merge** | Pick a single edit. Look at the local meshes and the seven measured states for each finalist. Use the shortcut to find a case where local refinement changed the winner. |
| **Open lab → 自由实验** | Upload a picture, choose a path and start the solver. Pause, step, replay, and export PNG, SVG or a standalone HTML. The fixed-topology editor supports dragging and pinning. |
| **同步对照 / 事件检查** | Run three paths side by side, or open specialist workbenches for T1, reallocation, growth, correction, reduction and rollback. Each workbench has a study-image picker. |

## Fit a photo

Run from the repository root. Python loads the local `polyfit.py` module. The project does not require a package named polyfit from a registry.

```python
import polyfit

result = polyfit.fit(
    image="site/gallery/chelsea.png",
    polygons=30, method="reduction", initial_polygons=240,
    steps=200, seed=42,
)
result.save("chelsea.svg")
result.save("chelsea.png")
result.export_replay("chelsea.html")
print(len(result.faces), result.loss)
```

```sh
python polyfit.py site/gallery/fox.png --method growth --polygons 30 -o fox.svg
python polyfit.py site/gallery/fox.png --method random --seed 3 -o random.html
python polyfit.py site/gallery/fox.png --method reduction --initial-polygons 80 --merge M1 -o fox.png
```

From Windows PowerShell, `.\poly-fit.cmd` accepts the same arguments. Use `--help` for the full options. Inputs are local image paths or H×W×3 uint8 arrays. Photos are oriented, composited over white and scaled to fit a 512 px square without stretching. Each polygon uses an area-weighted RGB mean. Exports use 8-bit display colors. The solver retains double precision when scoring.

| Option | Behavior |
|---|---|
| `method` | `growth` starts at one face, `random` starts at the target, `reduction` starts from a denser random mesh |
| `polygons` | 2 to 500, default 30. Growth starts below the target. Reduction starts above it, up to 1000, default max(240, 2 × target) |
| `steps`, `lr`, `seed` | 2–1000 global steps, Adam rate 0.65, seed 42 by default. 10% warm-up, deadline at 60%, then refinement |
| `t1`, `merge` | Neighbor exchanges every ten steps unless disabled. M1 ranks direct merges. M2 compares local refinements for up to three finalists |

Large meshes and long runs require additional time and memory. A missed target raises an error. The local API keeps each completed step in memory. Live uploads go only to the loopback process. Treat exported meshes as images. Single-path HTML includes mesh geometry and colors, while the fixed editor's full PLAB record also embeds the source raster.

## Measured results

| 30-face path | RGB MSE ↓ | Traced boundary coverage ↑ | Mean seconds |
|---|---:|---:|---:|
| Random 30 | 0.012395 | 37.49% | 1.58 |
| Grow 1 → 30 | 0.010347 | 43.00% | 2.42 |
| Greedy 240 → 30 | 0.008738 | **49.70%** | 9.02 |
| Local trials 240 → 30 | **0.008697** | 49.56% | 23.08 |

These are averages over twelve curated images and five seeds. All paths have 200 outer steps. The comparison allows different amounts of computation. No M2 run from 240 had reached 30 by the shortest elapsed time in its group. Timing varied under parallel load. More compute can lower MSE without preserving more of a contour.

| Input | 30 | 80 | 240 |
|---|---|---|---|
| ![Original portrait, NASA](site/gallery/collins.png) | ![Growth at 30](site/assets/growth-G.png) | ![Growth at 80](site/assets/growth-G80.png) | ![Growth at 240](site/assets/growth-G240.png) |

[All measurements and replication steps](docs/06-experiments.md) · [Six synthetic recovery cases](docs/recovery.md) · [Cross-subject CSV](site/data/results.csv) · [Recovery CSV](site/data/recovery.csv)

## How it works

A Voronoi diagram supplies the initial mesh for a random start. We discard the generator sites and optimize shared vertices directly. A face can become concave. Every accepted configuration must remain a valid planar partition. The only fitted objective is the integrated squared color residual. No training set, edge mask, semantic labels or geometric penalty is needed. Reference curves enter only after a run.

1. [The continuous objective](docs/01-formulation.md)
2. [Gradients along a moving edge, checked with finite differences](docs/02-gradients.md)
3. [Changing neighbors with a T1 transition](docs/03-topology.md)
4. [Growing a partition](docs/04-growth.md)
5. [Removing seams and testing local edits](docs/05-reduction.md)
6. [Experiment protocol and results](docs/06-experiments.md)
7. [Limitations and open questions](docs/07-limitations.md)

### Where this came from

I wanted to make WPAP portraits as an undergraduate. I could draw a Voronoi diagram and compute each face's average color. I couldn't see how to tell Adam which way a shared vertex should move. Years later I came back to that question. Integrating the error difference along the moving edge made it possible to revisit the experiment with just color and geometry. That opened a bigger question about how to spend a small budget of polygons across an entire image.

This is an exploratory research implementation. Related work includes [approximation on Voronoi tessellations](https://yanyangxiao.github.io/publications/2014-VoroApprox.pdf), [Stylized Image Triangulation](https://cgl.ethz.ch/Downloads/Publications/Papers/2018/Law18a/Law18a.pdf), [curved polygonal meshes](https://www.jcad.cn/article/doi/10.3724/SP.J.1089.2025-00226) and [ALPS](https://igl.ethz.ch/projects/alps/). This repository is independent of the similarly named [clip-art vectorization](https://github.com/dedoardo/polyfit) and [point-cloud surface reconstruction](https://github.com/LiangliangNan/PolyFit) projects.

## Build the website

Use Python 3.10+ from the repository root. The site builder uses the standard library and precomputed records. It validates the input images, recorded paths and edits before writing to a new or empty directory.

```sh
python -m bench.pages .build/pages
python -m http.server 8000 --bind 127.0.0.1 --directory .build/pages
```

Visit [the local gallery](http://127.0.0.1:8000/). A push to `main` runs [the Pages workflow](.github/workflows/pages.yml) using only the reviewed inputs in `site/` and `examples/featured/`. The static viewer requires Canvas and gzip DecompressionStream support.

To build the single-file version run `python -m bench.portable --featured .build/poly-fit.html`. Omit `--featured` for the study alone. The optional [private collection](specs/10-featured.md) overrides the loopback preview when configured. It is excluded from Pages. A separate `--local` export can contain private images and should stay on your computer.

## Check a local build

```sh
python -m unittest discover -s tests
node tests/test_site.cjs .build/poly-fit.html .build/pages
node tests/test_studio.cjs
```

Run the two build commands above for the site and offline file before the optional browser tests. The tests use Node.js, Playwright and installed Chrome. The project does not use a browser automation library for normal operation. The tested environment was Windows, Python 3.10, NumPy 1.26, SciPy 1.12, Pillow 11.1, g++ 8.1 and Chrome. Other operating systems still need a full check. To regenerate the README animation from the stored seed-42 meshes, run `python -m bench.teaser`.

## License and credits

Copyright © 2026 Rusching. The software is available under the [MIT License](LICENSE). [Image sources and terms](corpus/SOURCES.md) apply separately to the inputs and visual material. The five travel photographs are © Rusching, all rights reserved. Only low-resolution working copies are included. The other seven featured inputs were generated with AI.

The study includes public-domain and CC0 images, two [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) photographs distributed with scikit-learn, and two original geometric illustrations. The credits document both references in the upstream flower record.
