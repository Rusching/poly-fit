# 12 · Public gallery and repository links

## motivation

Open the site at the project URL with the same visual identity as the local review. A visitor should see the portrait immediately, try measured replays and find the code and local instructions.

## related links

[Showcase](07-showcase.md) · [Public data](11-pages.md) · [Repository](https://github.com/Rusching/poly-fit)

## changes

Keep the English website, portrait comparison, Featured and Study images switch, three recorded paths, separate benchmark scores and downloadable data. For the public presentation, replace private-preview wording, add a GitHub link near the top, author and v0.1.0 in the footer and a clear path to the local solver. Describe the generated pictures, travel photography and unchanged study credits separately. Include a canonical project URL, social metadata and the approved vermilion portrait as a sharing image. Use relative runtime asset paths under `/poly-fit/`. Keep live solver controls available on the loopback server only.

Prioritize the opening image. Avoid fetching every full-resolution gallery image or every trajectory before it is needed. Load individual replays and edit streams on demand and preserve offline and study-only operation. Keep the surrounding layout, controls and mobile navigation intact. Handle missing assets with a visible error.

## testing

Use Chrome with a local subdirectory-only server and standalone HTML. Check the opening portrait, navigation, mobile widths, all 24 examples, splits and merges, reference-line visibility, numerical results, fixtures and the fallback study site. Inspect the page preview and confirm the deployed URL after publication.

### Local checks · 2026-12-30

The study-only run of `node tests/test_site.cjs` passed all twelve subjects. The public build made with `python -B -m bench.pages .build/gallery-review/static` and `python -B -m bench.portable .build/gallery-review/one.html --featured` passed `node tests/test_site.cjs .build/gallery-review/one.html .build/gallery-review/static`. Headless Chrome served locally under `/poly-fit/` exercised 24 replays, both image groups, per-subject split and merge inspection, reference visibility, score scope, six synthetic partitions and navigation. The offline check opened four representative replays across both groups without HTTP requests.

The initial 1440 × 810 viewport requested only the opening PNG and its single group of trajectories. No edit stream was requested before inspection. A simulated missing replay showed an error, left the synthetic section available and recovered on retry. Checked widths of 1440, 1024, 768, 393, 360 and 320 CSS pixels for horizontal overflow. Visual review covered desktop and mobile opening views, the mobile gallery and local setup with attribution. These checks cover local builds. The live URL requires a separate post-deployment check.
