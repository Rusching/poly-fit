# 04 · C, known structure recovery

## motivation

Separate representational limits and optimization failures on images with a known planar partition.

## related links

[Benchmark](03-benchmark.md) · [Limitations](../docs/07-limitations.md)

## changes

Construct six RGB fixtures with visible shared edges, including a slant, Y junction, offset junctions, enclosed region and deterministic 10 and 30 face Voronoi partitions. Publish exact rings, points and colors, rasterization rule and input images. Check legal geometry and disclose any unavoidable mismatch. Fit to known count with random and growth methods using five fixed seeds and the common schedule. Evaluate only afterward. Report reconstruction error, segment coverage, adjacency recovery after geometric label matching and ground-truth rasterization floor. Expose fixed seed visuals for all six and both fits, plus machine-readable scores, independent of the old portrait.

## testing

Test fixture counts, matching under face permutation, identity metrics, degenerate or unmatched outcomes and real fits for all six. Save actual run results and known limitations.

### Implemented and verified

[Protocol and results](../docs/recovery.md) · [Implementation](../bench/recovery.py) · [Tests](../tests/test_recovery.py)

The fixed-geometry RGB reference is a rasterization benchmark. It cannot serve as a universal loss floor because a shifted segment can reduce the raster error. Each target uses 256 × 256 pixel-center samples. The optimizer receives the working image and count, never the reference mesh. The enclosed fixture uses four outer faces and a central diamond. Region assignment maximizes total overlapping pixel centers before computing adjacency F1.

The full generator ran all six cases at seeds 42, 0, 1, 2 and 3 on both paths. All 60 reached their count by step 120 and kept it through 200. Five recovery unit tests and six energy tests passed. Separate polygon-union checks with Shapely validated the 18 source and seed 42 meshes for complete coverage, positive area and no overlap. Shapely is unnecessary for the experiment or test suite.

Mean coverage on the 30-cell example was 65.19% for R and 70.64% for G. The enclosed region gave 65.82% and 54.38%. Both methods always recovered the sole adjacency in the slant, yet average boundary coverage was only 61.96% and 61.12%. The examples cannot predict performance for arbitrary geometries.
