# 04 · Growing a partition one cut at a time

[Previous — Topology](03-topology.md) · [Next — Reduction](05-reduction.md)

Begin with one rectangle colored by the mean of the entire image. Its four corners are fixed. A new segment gives this model its first two independent colors and its first movable vertices.

## Where to cut

For each face $P_i$, integrate the remaining total squared error

$$
R_i=\int_{P_i}\lVert I\rVert^2\,dA-A_i\lVert c_i\rVert^2.
$$

This is the total residual over the region. A large patch with modest variation can outrank a tiny, high-contrast detail. The search visits up to twelve of the highest-residual faces, trying sixteen chords per face. If none is legal, it samples another group or retries the available faces.

Each trial joins points on two distinct sides of the parent. Initial endpoint fractions lie between 0.06 and 0.94 of their respective sides. A chord that leaves a concave parent, crosses a side or degenerates a child is invalid. New vertices on shared edges must also be inserted into the incident neighbors.

A legal cut into regions of areas $a$ and $b$ with means $c_a,c_b$ improves normalized error by

$$
\Delta E=\frac{ab}{(a+b)3WH}\lVert c_a-c_b\rVert^2.
$$

This follows by subtracting the children's within-region errors from the parent's. It explains why a high-residual face can be a poor candidate if neither child would have a distinctive mean.

## Refining the cut

Rank legal candidates by immediate error reduction. For each of the top three, let the endpoints slide along their host edges for six Adam steps with fresh moments. At each endpoint the scalar derivative is the dot product of its position gradient and the unit tangent of its host. Keep the best of steps 0 through 6, then compare candidates by their best scores.

The winner must pass a whole-mesh check. A neutral cut within $10^{-12}$ is allowed to meet the requested budget, including on a flat image. If no candidate passes, the solver leaves the mesh unchanged and can try to catch up at the next scheduled step.

A cut adds one face, two vertices and three edges. New vertices start with empty optimizer histories. Existing vertices keep their histories. Subsequent ordinary steps allow the newly inserted interior vertices to leave their original host lines.

## Why the first split can appear late

For the 200-step comparison, let $n_0$ be the start count and $N$ the target. Between steps 20 and 120 the scheduled count is

$$
n(t)=n_0+\left\lfloor\frac{(N-n_0)(t-20)}{100}\right\rfloor.
$$

Starting at one face and targeting 30, the first split occurs at step 24 if a valid cut exists. Targeting just two faces delays that split until step 120. The two-face growth path then has only 80 ordinary steps to adjust its divider. This schedule matters when interpreting the [synthetic results](recovery.md).

## Inspect a first cut

```python
from growth import GrowthSimulation
from topology_trials import four_regions

rgb, _ = four_regions()
mesh = GrowthSimulation(rgb / 255., 1, 42, "adam", .65)
before = mesh.loss
event = mesh.grow(42)
assert event is not None and len(mesh.faces) == 2
print(len(event["candidates"]), event["best"], before, mesh.loss)
```

This example explicitly requests a split at iteration zero. The implementation evaluates 16 legal initial chords and the selected cut lowers MSE from about 0.072454 to 0.040242.

## Revisiting earlier decisions

[Reallocation](../relocate.py) exchanges a merge at one location for a cut in a disjoint region. [Repair](../repair.py) also allows a new cut in the just-merged area and can move a frame endpoint to another side subject to the frame count. Both are separate fixed-budget experiments. Each requires an improvement over a matched trial of the original configuration. The main R and G comparisons disable these optional edits.

**Code** · [Growth](../growth.py) · [Schedules](../growth_trials.py) · [Tests](../tests/test_growth.py)
