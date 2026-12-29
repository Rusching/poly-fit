# 11 · Public collection and Pages build

## motivation

Publish the reviewed opening portrait and the 6 + 5 + 1 collection alongside the twelve frozen study images. Keep the research scores reproducible. A fresh clone must be sufficient to build the site without a personal photo library.

## related links

[Local selection](10-featured.md) · [Gallery](07-showcase.md) · [Edit replay](09-event-replay.md) · [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

## changes

The author approved publication of only the five selected low-resolution travel images and their reconstructions, together with seven generated images. This supersedes the local-only restriction in spec 10 for those specific derivatives. Keep the original files and the development cache private. Track a reviewed copy under `examples/featured` using the selection, gallery and replay layout of spec 10. Use working PNGs with a 512 px long side and no identifying metadata. Preserve order and fixed seed trajectories. No other cached items belong in this directory.

Build with `python -m bench.pages OUTPUT` into a fresh folder. Combine the static site with only the listed inputs from the tracked collection. Expose the combined catalog, PNG and compressed replay streams, never the build inputs or a directory listing. Check IDs, working-size images, endpoints, 201-frame paths and per-image edit counts. Reject incomplete inputs and existing nonempty destinations. Keep the original twelve study records, their measurement lines, quantitative summaries, CSV files and all six synthetic fixtures unchanged. The build must ignore `.build/featured` even on a developer machine. A fresh clone can use the reviewed collection for the local lab. Explicit private previews may still select their own local assets. Add an explicit `--featured` mode for the public single-file playback alongside the existing study-only and private modes.

Use GitHub Actions on main and manual dispatch to validate and build into an empty folder. Only upload that static output as the Pages artifact. Deploy it through the github-pages environment after a successful build. Scope write permissions to the deployment job. Keep computation on the user's machine.

## testing

Check a clean build, a build with an unrelated private cache, broken inputs and unsafe output locations. Verify that the 24 examples have valid final counts, replay and event data, and that original study measures do not change. Check release files for unapproved assets and metadata. Test actual project-path hosting separately in spec 12.

### Local verification on 2026-12-30 (Asia/Hong_Kong)

Only 49 files were selected for the public collection. These are one ordered
selection, twelve working PNGs, twelve final mesh records and 24 gzip streams.
All twelve PNGs have a 512 px long side, 8-bit RGB pixels, and exclusively IHDR,
IDAT and IEND chunks. The replay streams contain no filename or timestamp.

A standard-library-only copy containing the static sources, reviewed examples
and four Python modules built successfully with no private cache or installed
packages. The following commands ran in that copy.

```sh
python -B -S -m bench.pages out
python -B -S -m bench.portable study.html
python -B -S -m bench.portable featured.html --featured
```

The Pages output contained 90 allowlisted files. The study and featured offline
catalogs were decoded and checked separately with 48 and 84 embedded assets,
respectively. The study retained its twelve original rows and quantitative
summary. The public build checked all 24 sets of replay paths, event counts and
endpoints. Only the featured export embedded the twelve additional examples.

Five tests in `python -B -S -m unittest tests.test_pages -v` passed, including
invalid private cache isolation, malformed PNG, truncated streams, local preview
priority, fallback and output safeguards. Eleven further tests in
`python -B -m unittest tests.test_featured tests.test_fit_server -v` passed.
These local checks do not exercise an external deployment.
