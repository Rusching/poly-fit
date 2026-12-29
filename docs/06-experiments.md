# 06 · What survives at a fixed face count?

[Previous — Reduction](05-reduction.md) · [Next — Limits](07-limitations.md) · [Full CSV](../site/data/results.csv)

The optimizer sees the image colors and the geometry. A person chose **62 polylines** on twelve images, in two batches before fitting each batch. Those lines are used only to evaluate the results. All six subject categories include a simple and a challenging example. These are deliberately chosen case studies, so aggregate results describe this collection only.

## A · Three paths to 30 faces

| Path | Start | RGB MSE ↓ | Coverage ↑ | Seconds | At target at shortest deadline |
|---|---:|---:|---:|---:|---:|
| R | 30 | 0.012395 ± 0.000862 | 37.49% ± 5.30 pp | 1.58 | 60/60 |
| G | 1 | 0.010347 ± 0.000455 | 43.00% ± 4.96 pp | 2.42 | 9/60 |
| M1-80 | 80 | 0.009400 ± 0.000412 | 46.64% ± 4.09 pp | 2.37 | 11/60 |
| M1-240 | 240 | 0.008738 ± 0.000195 | 49.70% ± 2.47 pp | 9.02 | 0/60 |
| M2-80 | 80 | 0.009361 ± 0.000441 | 46.54% ± 3.33 pp | 3.95 | 0/60 |
| M2-240 | 240 | 0.008697 ± 0.000246 | 49.56% ± 3.63 pp | 23.08 | 0/60 |

Each row covers 12 images × 5 seeds. We report the mean over seeds for each image, then the mean across images. The ± values are the mean within-image population standard deviations. Variation in coverage is expressed in percentage points. All paths reached 30 faces by step 120. These are step 200 results.

The M2 path from 240 faces had the smallest mean RGB error. Its error fell by **29.84%** relative to a random start, and coverage increased **12.07 percentage points**. Both metrics improved for each of the twelve images after averaging the five seeds. The cheaper M1 path from the same density covered slightly more of the selected boundaries on average. The difference between their coverage scores is small compared with variation across seeds.

A matched step count hides a substantial compute difference. For each image and seed we took the shortest cumulative solver time across the six paths, then found each path's last complete step by that deadline. **None of the 60 M2 runs from 240 had reached 30 faces** by then. An intermediate MSE with hundreds of remaining faces is a different comparison. The CSV preserves the actual face counts, times and errors. Timings include initialization, geometry checks and search. Ten concurrent workers and other activity on the test machine affect absolute values. Warm-up shared between M1 and M2 is charged to each.

## B · How much do extra polygons buy?

| Path | Target | RGB MSE ↓ | Coverage ↑ | Seconds | At target at shortest deadline |
|---|---:|---:|---:|---:|---:|
| R | 30 | 0.012395 ± 0.000862 | 37.49% ± 5.30 pp | 1.58 | 60/60 |
| G | 30 | 0.010347 ± 0.000455 | 43.00% ± 4.96 pp | 2.42 | 9/60 |
| R | 80 | 0.008301 ± 0.000569 | 47.63% ± 4.37 pp | 1.83 | 60/60 |
| G | 80 | 0.006128 ± 0.000207 | 55.86% ± 3.52 pp | 5.33 | 0/60 |
| R | 240 | 0.005722 ± 0.000280 | 55.70% ± 3.33 pp | 3.06 | 60/60 |
| G | 240 | 0.003910 ± 0.000086 | 63.10% ± 2.74 pp | 15.89 | 0/60 |

The 30-face R and G entries repeat the corresponding results from A. Only the 80 and 240 budgets add trials. Larger budgets leave more freedom to fit texture and shading. The extra faces need not follow the reference geometry.

**A counterexample** · For [Gateway Arch](../site/gallery/arch.png) at 240 faces, growth brought the mean error down from 0.000313 to 0.000150. Coverage dropped from 84.84% to 72.07%. The selected curves occupy only a small portion of the image. Compare the two paths in the Gallery using the same image and budget.

## C · Can the original mesh be recovered?

[Six known partitions](recovery.md) test a slant, a Y junction, offset junctions, an enclosed region and two random Voronoi partitions. The input raster hides the original topology. At the known face count, we measure adjacency F1 after optimal one-to-one matching by pixel overlap. On the two-face slant the two regions are always neighbors, even when the boundary is misplaced. A perfect adjacency score can coexist with poor geometric alignment.

## Measurement protocol

- Input is an 8-bit RGB raster, longest side 512 px for A and B, 256 px square for C. The 12 public inputs and annotation coordinates are pinned in the [manifest](../corpus/manifest.json). See [source notes](../corpus/SOURCES.md) for transformations.
- Seeds are 42, 0, 1, 2 and 3. Displays use 42 throughout. Only paths with the same initialization rule and density can share an identical starting mesh. M1 and M2 at each density share the full warm-up.
- Each step moves shared vertices with Adam at 0.65 and local legality backtracking. Every tenth step can change neighbors via T1. Steps 21–120 introduce splits or merges according to a fixed schedule. Steps 121–200 refine at the target. No extra relocation, semantic model, edge term or geometry penalty is enabled. M1 immediately accepts the best valid merge. M2 compares direct and six-step local trials for up to three finalists.
- RGB MSE integrates squared error over each pixel square and divides by three times image area. All colors are normalized to [0,1]. The rendered previews use 8-bit means. Canvas antialiasing and the display error map are visual aids. All scores use solver geometry and unrounded means.
- We sample each polyline about once per pixel. A point is covered if an interior segment lies within 2 px, its undirected tangent differs by at most 20°, and the neighboring face luminances differ by at least 0.08. Matching counts each point at most once. The metric does not penalize unrelated edges, and an unmarked feature contributes no points. The threshold is sensitive to where the line was traced.
- The deadline is computed independently at each target, per image and seed. A common seed does not equalize all search operations. The number of movable coordinates can also differ with boundary vertices.

## Reproduction

From the repository root, the following commands regenerate results from the included working images. They write the complete CSV, synthetic fixtures and static study in place. A first smoke run can use `python -m bench.benchmark --images collins --seeds 42 --jobs 1` to keep a subset under `.build/ab`. The event exporter needs the full seed-42 replays. Set a lower worker count if memory is limited.

```sh
python -m bench.benchmark --jobs 10
python -m bench.recovery
python -m bench.showcase
python -m bench.events --jobs 8
python -m bench.portable poly-fit-preview.html
```

The [run protocol](../specs/03-benchmark.md) describes the cache keys. Different compilers, library versions and numerical tie breaks can change a trajectory. The detailed [recovery study](recovery.md) gives the independent target geometry and scoring rule.
