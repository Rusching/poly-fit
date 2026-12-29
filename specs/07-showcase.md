# 07 · Static gallery and replay

## motivation

Make the method understandable on first visit without a native build.

## related links

[A and B](03-benchmark.md) · [C](04-recovery.md) · [Lab](06-lab.md)

## changes

Build a relative-path static site suitable for a project subdirectory. Lead with an animated growth from one to thirty, then show all twelve originals and 30/80/240 outputs, a synchronized three-path player, four illustrated operations, numerical results including failures, synthetic comparisons and the project story. Use measured frames and consistent seed 42, disclose step vs time. Provide play, seek, manual frame controls, accessible layers, reduced motion, mobile layout, working local lab entry when served locally, and clearly marked local instructions on static hosts. Include source credits, CSV downloads and replayable results without third-party services. Also bundle the same read-only site as one portable HTML file so the owner can inspect results with no web server. A local launcher provides live computation.

## testing

Test desktop and narrow screens, nested static serving without backend, control states, image and data loading, motion settings and no dead links. Inspect real browser screenshots and compare frame data to experiments.

2026-12-30 · Rendered all 7,236 measured overview frames and checked 600 metrics against the endpoint records. The Chrome test exercised all 12 examples and six synthetic selectors on a nested host, tested five widths (360 to 1440 px), reduced motion and the offline bundle. Manually checked desktop and mobile screenshots, including the growth wipe and the comparison player. Workbench links use the local preview host only. A static host receives local startup instructions.
