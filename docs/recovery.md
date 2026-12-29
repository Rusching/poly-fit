# C · Can a fit recover a known partition?

[Inputs and mesh data](../site/data/recovery.json) · [All 60 fits](../site/data/recovery.csv) · [Generator and scorer](../bench/recovery.py)

A two-color image with a single diagonal looks easy. On seed 42, the random start covers just 4.2% of that diagonal. Starting from one face covers 100%. Both end with two neighboring regions. The graph alone cannot tell these reconstructions apart.

## Inputs and fitting

All six 256 × 256 images come from explicit planar subdivisions. The slant, junction, offset and enclosed fixtures use hand-defined vertices. The enclosed fixture has four outer regions around a central diamond, so no face has a hole. The larger two fixtures use clipped Voronoi cells from seed 31415. Their cell count, corner constraints and trivalent vertices are valid for the solver.

Colors come from a fixed five-color palette. Each adjacent pair differs in normalized luminance by at least 0.08. Each pixel takes the color at its center. A horizontal ray to the right counts edge crossings strictly to its right, including the lower numerical y endpoint and excluding the upper one. Shared segments use the same endpoint order. This rule assigns one label to every center, even when a sample lies on an edge.

For each RGB input we ask for exactly the source face count. R starts from a fresh random Voronoi mesh. G grows from one rectangle. Both use Adam at 0.65 and attempt T1 every ten steps. G starts cutting after step 20, reaches its target by 120 and has 80 steps left to refine. Each path runs at seeds 42, 0, 1, 2 and 3. The optimizer sees RGB, a target count and solver settings. Source vertices, labels, palette and adjacency are withheld from the fit.

## Reading the scores

- **Reference MSE** holds the source geometry fixed and refits its mean colors to the raster. This measures one effect of sampling. A slightly shifted edge can fit the raster better, so the reference is no lower bound. At seed 3 the slant R fit gets 0.00035035 against a reference of 0.00035070.
- **MSE** measures continuous normalized RGB error with the model's unrounded mean colors.
- **Coverage** samples every internal reference edge at the midpoints of equally sized intervals up to one pixel long. A visible fitted edge must be within 2 px and 20° of the sample, with normalized luminance contrast of at least 0.08. Each sample contributes at most once. Extra fitted edges incur no direct penalty here.
- **Adjacency F1** first pairs regions by maximizing the total count of overlapping pixel centers with a one-to-one assignment. Matches with zero overlap are discarded. Let T and P count true and predicted undirected neighboring pairs and H count predicted pairs whose assigned labels are neighbors in the truth. The score is 2H/(T+P). Edges incident to unmatched regions stay in the denominator. Tiny regions without a pixel center can remain unmatched. Counting topology this way does not require that the corresponding boundary be in the right place.

## Results

Each pair shows **R / G**, averaged over five seeds. All 60 runs reached the requested count by step 120 and retained it through step 200.

| Input | Faces | Reference MSE | Fitted MSE | Coverage | Adjacency F1 |
|---|---:|---:|---:|---:|---:|
| [Slanted edge](../site/gallery/synthetic/slant.png) | 2 | 0.000351 | 0.014368 / 0.016358 | 61.96% / 61.12% | 100% / 100% |
| [Y junction](../site/gallery/synthetic/junction.png) | 3 | 0.000266 | 0.012299 / 0.006572 | 52.73% / 71.73% | 100% / 100% |
| [Offset junctions](../site/gallery/synthetic/offset.png) | 4 | 0.000000 | 0.010637 / 0.002047 | 80.00% / 86.21% | 92.00% / 100% |
| [Enclosed region](../site/gallery/synthetic/island.png) | 5 | 0.000630 | 0.013102 / 0.014391 | 65.82% / 54.38% | 72.00% / 85.71% |
| [10 Voronoi cells](../site/gallery/synthetic/cells-10.png) | 10 | 0.000892 | 0.017238 / 0.007822 | 52.23% / 68.92% | 59.33% / 71.95% |
| [30 Voronoi cells](../site/gallery/synthetic/cells-30.png) | 30 | 0.002024 | 0.019677 / 0.014351 | 65.19% / 70.64% | 63.80% / 70.84% |

G improves all three mean scores on the two larger partitions. The enclosed case splits the verdict. G recovers more of the neighbor graph while covering less of the actual boundary. The six fixtures each probe one arrangement. They cannot establish a ranking over all partitions of the same size.

## Reproduce locally

Run from the repository root after installing its dependencies. The first command regenerates the six PNGs, JSON and CSV in place.

```sh
python -m bench.recovery
python -m unittest tests.test_recovery -v
```

The JSON contains exact source geometry and floating-point fitted coordinates for seed 42. RGB display colors round to eight bits. The CSV preserves per-seed scores before display rounding. The field `reached` requires the expected count at steps 120 and 200. A group with no completed fits would have null means.
