# 05 · Fit API, local command and standalone replays

## motivation

Let users reproduce and export a single fit without opening the experiment UI.

## related links

[Core](01-core.md) · [Lab](06-lab.md)

## changes

Expose polyfit.fit for local RGB photos and arrays, face target, random/growth/reduction, initial faces, seed and steps, with a checked command line entry. Use the same solver and scheduling rules as the trials. Enforce input bounds, report unreachable targets and invalid combinations. Save antialiased PNG and vector SVG, plus standalone replay HTML with exact frame data, counts and loss. Never send captures off device. Document which exports contain image data. Keep imports local and do not register a package.

## testing

Check all methods and invalid input, compare against the original trial endpoints and exercise exported files, player, and CLI on a clean path.
2026-12-30 · Four Python tests passed, including coordinate parity with three original paths through step 24. Ran the CLI for 200 steps on the new public portrait and exported a standalone replay.
