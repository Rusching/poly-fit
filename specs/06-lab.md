# 06 · Unified local lab

## motivation

Make personal fitting, comparisons and inspection discoverable without losing access to specialist experiments.

## related links

[Core](01-core.md) · [Site](07-showcase.md)

## changes

Expose a loopback-only start command and common navigation between site, Playground, Compare and Inspector. Let visitors upload a local file, select method and parameters, run/pause/step/replay, and export. Retain fixed mesh dragging and locks in the interactive vertex mode. Compare original, random, growth and reduction in sync, with elapsed time, actual faces, loss trace, common zoom, error, edges and overlay. Allow exploring other densities, T1, relocation, repair, splits, merge alternatives, intermediate costs and rejected candidates through specialist views. Keep local sessions independent of public static files. No absolute sample paths. Clearly label availability of controls and limits.

## testing

Exercise navigational links and uploads, live fitting and replay with a local browser, pausing, stepping, exporting and inspector event controls. Verify path handling, no private sample and no accidental sharing.

2026-12-30 · Added a local study image picker to the specialist workbenches. Fixed numeric input resetting and initialization states. Four API integration tests and a Chrome 159 studio run passed, including local upload, single step, pause/resume, seek and replay, three lanes, zoom, layer changes, decoded PNG and SVG, portable HTML, all six inspector links, a T1 event and the fixed editor. The fixed editor retains its separate live state. Editing a vertex during growth, replay time or a synchronized run is intentionally unavailable.

Changing the target in comparison mode now raises an invalid default reduction start to twice the target or 240, whichever is greater. An explicitly invalid start leaves the current canvases intact with an explanation. The Chrome test covers 240 → 480 auto-adjustment, invalid input, single-face labeling and loading a study in the growth and reduction inspectors.
