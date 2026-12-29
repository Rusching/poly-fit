# 07 · Limits and open questions

[Previous — Experiments](06-experiments.md) · [Back to the project](../README.md)

## A smaller RGB error can hide an important edge

A narrow shadow costs little in a whole-image average. Improving a broad region can compensate for losing it. Two adjacent regions may retain a geometric boundary while their mean colors become almost identical. Use the flat-colored view and the source overlay together. Inspecting only the mesh can overstate what remains visible.

A face receives one mean color in the stored RGB channels. A smooth gradient consumes several faces to represent well. A change in brightness, a hue shift and an object boundary can each prompt a split. The objective gives no special status to an eye, a roofline or a silhouette.

## The search can get stuck

The vertex gradient describes an infinitesimal change with fixed connectivity. At a grid-aligned color jump the two directional derivatives can differ. A legal displacement can increase loss. Early cuts also constrain later motion, particularly where frame endpoints can only slide along one side.

T1 exchanges, split candidates and M2 trials explore finite neighborhoods. They cannot certify global optimality. Even the [known two-face slant](recovery.md) has runs where the divider misses almost all of its target. That example has the right face count, a legal source mesh and a trivial neighbor graph.

## Equal face counts leave other quantities unequal

On the standard mesh, $N$ bounded faces imply $2N+2$ vertices and $3N+1$ edges, counting the frame. This follows from the four degree-two corners, all other vertices having degree three, and Euler's relation for a connected planar graph. A side vertex has one free coordinate and an interior vertex has two. Two meshes with the same number of faces can therefore have different geometric freedom.

An optimization step can include multiple merges and many private trial updates. Equal step counts do not imply equal work. The equal-time results should be read with actual face counts and machine conditions. A partial run at the deadline may still have far more surviving polygons.

## Scores answer different questions

- **RGB error** uses area integrals on a piecewise constant image. A screenshot or a rasterized SVG includes rendering choices such as antialiasing and color rounding, so its sampled error can differ.
- **Boundary coverage** depends on which lines are included. It counts a match under the stated distance, angle and brightness thresholds, without penalizing extra lines. Small changes near a threshold can flip a hit. Hue-only contrasts can be visually apparent despite missing the brightness cutoff.
- **Adjacency recovery** on synthetic examples first assigns region labels by pixel-center overlap. Several labelings can be plausible, and a tiny face can contain no pixel centers. Matching the entire neighbor graph still permits large vertex displacement.

The source partition and its rasterization describe different objects. Holding the generating coordinates fixed and refitting colors measures one reference error. Another geometry can fit the raster more closely.

## Scope of the evidence

The twelve selected inputs are examples across six subjects. The five seeds measure sensitivity to initialization and randomized proposals **on the same images**. They do not increase the number of independent source images. Similarly, each synthetic fixture samples just one layout at its face count. The comparisons characterize these inputs, schedules and solver variants. A broader claim about visual quality would need more inputs and independent perceptual evaluation.

## Useful next tests

- Repeat at multiple working resolutions, scaling geometric evaluation tolerances explicitly.
- Compare with longer fixed-count runs at measured compute budgets.
- Test whether occasional equal-count recuts during reduction recover lost boundaries better than refinement alone. Track incidental recovery in the unmodified control too.
- Study how often the same graph admits visibly different reconstructions and whether multiple near-optimal geometries are equally useful.

These are research questions for later comparisons. The current permanent-reduction benchmark does not perform corrective splits.
