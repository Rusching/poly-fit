# 09 · Inspect individual splits and merges

## motivation

A global step can include multiple cuts or merges after vertex motion and T1 changes.
Show exactly which separator appears or disappears, what other refined choices
were considered and how much the adopted operation changed full-image error.

## related links

[Benchmark trajectories](03-benchmark.md) · [Static showcase](07-showcase.md)

## changes

Replay the two seed-42 paths G and M2-240 using the original 200-step schedule
and the frozen gallery inputs. Capture each adopted edit immediately before and
after the solver transaction. Preserve the order of edits at the same global
step. Verify each whole-step mesh, color, point and loss against the independent
A/B run before writing an image's record. Ignore elapsed seconds, which vary by run.
No annotated feature is an input to the solver.

Produce one gzip JSON file per image in site/data named by adding -edits.pf
to its ID. Use a zero timestamp and no embedded path. Each path has an ordered
array of events with the global step, before and after frames, seam endpoints,
all local finalist loss traces, zero-based winner among those traces and the
winning zero-based local step. Each trace starts with the immediate edit and
continues through six local optimization steps. The seam is measured after an
accepted split or before an accepted merge. Each frame contains shared positions
rounded to 0.001 pixels, exact face rings, 8-bit RGB colors and double precision
loss. Trials refer to finalists, excluding proposals that never reached local
refinement. The static display must not use these rounded positions for metrics.

## testing

Check seed-42 replays against all 201 stored frames per lane, 29 splits and 210
merges per image. Check seam adjacency, consecutive edits, selected local losses,
gzip round-trip and deliberate replay differences. Rebuild all twelve examples
and report actual verification counts.

### Verification on 2026-12-30 (Asia/Hong_Kong)

Run `python -m bench.events --jobs 8 --cache .build/ab` after the A/B benchmark,
using the same cache directory. Run `python -m unittest tests.test_events -v` for
checks. All three tests passed locally. The replay exporter matched 4,824 full
states against the A/B checkpoints. Twelve files contain 348 splits and 2,520
merges in total, each with three seven-point trial curves. The merge solver picked
the second or third immediate candidate in 1,363 cases. A total of 1,338 adopted
merges increased image MSE while lowering the face count. Output size across all
twelve compressed payloads was 5,548,137 bytes.

The static player opens each subject's event log on demand. It pairs before and after views with a highlighted seam, seven-point local traces, a shortcut to a result that changed candidate choice and a jump to the corresponding global step. Chrome tests exercised the two event modes for every subject on a nested static host, then repeated two examples in the portable offline HTML.
