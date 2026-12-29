# 10 · Local demo photographs

This describes the original private preview. [The Pages build](11-pages.md) uses a separately reviewed copy of the approved working images. The local cache stays private.

## motivation

The author wants to try a more expressive gallery with six generated studies, five travel photos and a newly generated raccoon, in that order. Keep the measured twelve-image benchmark intact and keep local material out of shared artifacts.

## related links

[Gallery](07-showcase.md) · [Event replay](09-event-replay.md) · [Study](03-benchmark.md)

## changes

Use a separate, ordered local collection. The first selected square image supplies the opening comparison and measured growth, and the collection appears first in Gallery, Compare and the local workbenches. Distinguish generated and personal inputs from the original annotated study. Preserve access to the study, the raccoon, all quantitative tables, downloads, example-specific reference lines and six synthetic fixtures. Only show reference lines where they exist.

Build local assets under an ignored folder outside the static source tree. Use seed 42 and the original protocol, recording measured 201-frame random, growth, and M2-from-240 paths, 80 and 240 face gallery endpoints, and all 29 split and 210 merge events per new image. Validate previous fit endpoints and face counts. Keep the photograph of a raccoon in the study, separate from the new AI example. In the featured opening portrait show the fit on the left and the source on the right, with a draggable divider. Keep the original orientation for the study-only site. Only the loopback preview and an explicitly requested private offline copy can use this set. Keep private image pixels, filenames and cached traces out of source control, original release archives and static site exports. Do not connect a remote, publish or replace the original images.

The server reads `.build/featured/selection.json` at startup for `--preview` or `--studio`. Each ordered row has a unique ID. Study IDs reuse existing data. New rows have a `demo-` prefix followed by lowercase letters or digits, plus a title and category. Supply a working PNG in `gallery/`, a JSON file with dimensions and final meshes in `data/`, and compressed replay and edit files with the same stem and the suffixes `.pf` and `-edits.pf`. The server adds an ordered ID list and a separate list of display records to the catalog in memory. It exposes only that catalog, the chosen working PNGs and their replay and edit streams alongside the static assets. Empty or absent selections use the original site. Invalid selections stop startup with an error. Offline export requires `--local` to embed the chosen images.

## testing

Check actual output geometry and endpoint errors against the local auditions. Exercise original and new galleries, live controls, comparison, event selection, benchmark references, mobile navigation and the no-local-data fallback. Verify loopback-only delivery, asset allowlisting, clean Git inventory and unchanged original study data.

Verified on Windows on 2026-12-30. All 136 Python tests passed, including seven synthetic collection tests. Chrome passed the static gallery, offline export and studio tests. The local collection passed a separate Chrome check across all 12 examples, the two collections, synchronized replay, split and merge controls, launch into the live lab, private offline playback and a 390 px viewport. The 7,236 frames, 348 splits and 2,520 merges were checked and all 84 endpoint errors matched recomputation. The working PNGs have no EXIF. The default offline export had 42 assets and the private copy had 78. Both retained the original study records unchanged. The new examples have no hand-traced reference lines or five-seed benchmark scores. Other platforms were not tested.
