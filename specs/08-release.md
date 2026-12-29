# 08 · Research guide and local release review

This records the pre-release review. The author subsequently chose MIT and a public project site. See [the first public release](13-release.md).

## motivation

Make a reproducible local preview that the author can inspect before any external publication.

## related links

[Core](01-core.md) · [Showcase](07-showcase.md)

## changes

Provide an English README with working local usage, sample output and gallery, seven linked method notes, story, related work, limitations, tested dependencies, and image rights separately from ownership of the code. Include a local preview launcher and a clean snapshot without developer notes or caches. Keep internal handoff outside that snapshot. Distinguish measured results from future plans. Leave choice of software license, external account and remote release to the owner.

## testing

Verify links, inspect the tracked inventory and dependencies, smoke-test an extracted snapshot and confirm no publishing, external push, cloud synchronization or release tag.

### Local review · 2026-12-30 (Asia/Hong_Kong)

- Wrote seven method notes, the recovery appendix, and an English README. Its 81-frame fox animation uses stored seed-42 geometry, with no interpolation. Four examples in the method notes were exercised, including the moving-edge gradient against central differences.
- Verified 94 relative links across project Markdown, the 12 study images and separate attribution records. The flower has conflicting name and profile information upstream. Both names are preserved for owner review.
- All 129 Python tests passed. Chrome ran the studio, the gallery beneath a nested static path, and a standalone HTML with all 42 embedded assets. The display data covers all 12 subjects. Each seed-42 growth and local-reduction event can be inspected separately. A fresh extraction rebuilt the native libraries and produced a 30-face SVG from the Chelsea cat sample with local reduction (MSE 0.0063116). Ten targeted Python tests and both browser suites also passed in that extraction.
- Public archive entries exclude Git history, raw benchmark caches, original study notes, machine settings and the earlier research portrait. There is no configured publication remote. A code license, publication identity and external publication await owner review. Only the Windows environment has been validated.
