# 03 · A and B, equal faces and increasing budget

## motivation

Compare paths at a fixed face count and measure the value of more faces under the same loss.

## related links

[Inputs](02-corpus.md) · [Site](07-showcase.md) · [Experiments](../docs/06-experiments.md)

## changes

Run R, G from one and M1/M2 from 80 and 240 to 30, then R and G to 80 and 240. For each of twelve inputs and seeds 42,0,1,2,3, use Adam .65, T1 every ten steps, 20 warm-up steps, edits through 120 and 80 refinement steps. Keep the original methods and disable extra relocation. Share the same starts where applicable, reuse 30-face runs and log all 600 paths. Cache checkpoints outside Git with input and configuration identity. Record step 120 and 200 counts, normalized RGB MSE, elapsed solver seconds, deadline progress at the shortest time within the same condition, failures, and post-hoc visible edge coverage. Sample the frozen polylines every pixel, require distance ≤2 px, direction within 20° and luminance jump ≥.08. Exclude missed targets from equal-count comparisons and disclose them. Average over seeds within image then weight images equally, report variability. Save per-run CSV, timing caveats, a rerunnable command and seed 42 final geometry for the site. Preserve stepwise shared vertices, rings and flat colors for seed 42 R, G and M2-240 at 30 for replay. No annotations in solver inputs.

## testing

Check coverage on known hits and misses, repeated prefix parity, seed counts, no duplicates, endpoints, checkpoint reuse and actual face counts. Inspect failures and summary calculations against raw run data. Run all inputs and include hard cases.

### Running the benchmark

From the repository root, run `python -m unittest tests.test_benchmark -v`, then
`python -m bench.benchmark --jobs 10 --cache .build/ab`. For a short check, append
`--images collins --seeds 42`. A subset writes `subset.csv` under the cache directory.
The complete run writes [the per-path CSV](../site/data/results.csv). Use `--csv`
to select another output. A fresh cache repeats the timing measurements.

The command writes one checkpoint per input and seed with arrays of face count,
loss and elapsed solver time from steps 0 through 200. Seed 42 also creates an
image-named JSON file with shared vertices, face rings and display colors. The R,
G and M2-240 entries at target 30 contain every step. The other entries contain
one endpoint each. Checkpoints are keyed to the RGB bytes, image dimensions,
manifest entry, seed, target list, solver sources and numerical runtime versions.
Partial files are excluded. Use a new cache after hardware or compiler changes.

`coverage` is a fraction of the total sampled length across the hand-drawn
polylines. Samples begin 0.5 px from each line's start, repeat every 1 px and
use the local segment direction. Only internal edges with absolute luminance
difference of at least 0.08 under weights (0.299, 0.587, 0.114) can qualify.
Each reference sample can match once. A result does not penalize surplus edges
or distinguish how much any individual feature matters to a viewer.

`reached` requires the target at steps 120 and 200. The console reports per-image
seed means and population standard deviations, then averages those quantities
over images with valid results. The fastest lane sets the time deadline within
each image, seed and target. The last fully completed step is used, with a blank
loss and count for uninitialized lanes. Timing includes initialization and search,
excludes rendering and measurement, and varies under concurrent CPU load.

### Verified locally, 2026-12-30 (Asia/Hong_Kong)

The two frozen six-image batches ran with 10 workers. Together they produced 360
target-30 paths and 240 additional paths at 80 and 240 faces. All 600 reached the
target by step 120 and retained it through step 200. No scheduled edit round failed.
The five benchmark tests passed. An independent local readback checked all CSV
rows against the cached measurements, all shared warm-ups, time deadlines and
all 7,320 frame/endpoint records for valid face indices and matching trace data.
Re-evaluating 300 sampled meshes at full precision reproduced every stored MSE.
Inputs and annotations came from the frozen manifest with no private portrait.

| Target | Path | Final MSE | Mean seed SD of MSE | Coverage | Solver seconds |
|---:|---|---:|---:|---:|---:|
| 30 | R | 0.012395 | 0.000862 | 37.49% | 1.58 |
| 30 | G | 0.010347 | 0.000455 | 43.00% | 2.42 |
| 30 | M1-80 | 0.009400 | 0.000412 | 46.64% | 2.37 |
| 30 | M1-240 | 0.008738 | 0.000195 | 49.70% | 9.02 |
| 30 | M2-80 | 0.009361 | 0.000441 | 46.54% | 3.95 |
| 30 | M2-240 | 0.008697 | 0.000246 | 49.56% | 23.08 |
| 80 | R | 0.008301 | 0.000569 | 47.63% | 1.83 |
| 80 | G | 0.006128 | 0.000207 | 55.86% | 5.33 |
| 240 | R | 0.005722 | 0.000280 | 55.70% | 3.06 |
| 240 | G | 0.003910 | 0.000086 | 63.10% | 15.89 |

At 30 faces, M2-240 improved the two image-wise seed means over R in all twelve
cases. The reduction in mean MSE was 29.84% and coverage rose by 12.07 percentage
points. None of these 60 M2-240 runs had reached 30 faces at its comparison's
shortest elapsed time. The hand-selected images and traces describe these cases
only. At 240 faces the arch image demonstrates a divergence between measures.
Growth reduced MSE by about 52% relative to R while covering 12.8 percentage
points less of the annotated geometry.
