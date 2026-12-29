# 02 · Cross-subject inputs and evaluation geometry

## motivation

Measure whether behavior persists away from the original private portrait.

## related links

[Protocol](03-benchmark.md) · [Credits](../corpus/SOURCES.md)

## changes

Freeze twelve RGB PNG working images in site/gallery, long side 512 with aspect preserved. Choose simple and challenging examples for portrait, animal, architecture, landscape, still life and flat illustration. Use redistributable sources, document author, license, links, transformations and hashes. Before fitting, inspect originals and hand trace representative structural polylines for each in working pixels. Store geometry only for evaluation. corpus/manifest.json is an ordered JSON array of {id,title,category,difficulty,lines}, each line a list of at least two [x,y] points. The filename is <id>.png and the first image is the lead portrait. Preserve the frozen list including difficult cases.

## testing

Validate all twelve images, working dimensions, bounds, ordered unique IDs, source and license evidence and RGB hashes. Review contact sheet and line overlays. Do not use optimizer results to select or trace.

### Local validation · 2026-12-30

The twelve source images were fixed in two batches before their respective fits. Existing IDs, images and traces were retained in the second batch. No solver output informed input selection or annotation. The collection comprises ten photographs and two original geometric studies. Its 62 hand-selected polylines contain 463 segments. A contact sheet overlay of all twelve images was inspected against the working PNGs. Annotations are sparse, subjective and approximate, especially on fur, foliage and smooth curves. Coverage at 2 px is a sensitive diagnostic and cannot establish semantic ground truth.

`python -B -m unittest discover -s tests -p test_corpus.py -v` passed both checks for the paired order and credits, dimensions, row-major RGB digests, bounded vertices and nonzero segments. Attribution for the flower preserves both names given in the upstream distribution. The sample size supports case studies only.
