# 05 · Which shared edge can we afford to lose?

[Previous — Growth](04-growth.md) · [Next — Experiments](06-experiments.md)

A fine mesh may put several almost identical colors on a smooth surface. It may also place many short edges along a narrow shadow. Removing one shared segment changes both the colors and the geometric freedom available to its neighbors.

## A merge changes more than two colors

If two faces simply became one while their exterior remained exactly fixed, the loss increase would be

$$
\frac{ab}{(a+b)3WH}\lVert c_a-c_b\rVert^2.
$$

The actual edit removes the shared segment and its two endpoints. Each third face at an interior endpoint loses a corner. Straightening these neighboring boundaries transfers area between regions. A neighboring color can change enough to make an unchanged edge less visible.

The implementation therefore recomputes the area and color integral for every changed face. Let $U$ and $V$ be the affected face sets before and after a proposed merge. The change in whole-image MSE is

$$
E_{\mathrm{after}}-E_{\mathrm{before}} =
\frac{\sum_{i\in U}A_i\lVert c_i\rVert^2 -
      \sum_{j\in V}A'_j\lVert c'_j\rVert^2}{3WH}.
$$

The unchanged regions cancel. The sign can go either way. The solver ranks the candidates from all eligible interior seams by this immediate cost and runs full legality checks as it visits them. Corners and pinned vertices cannot be deleted. A valid merge removes one face, two vertices and three edges.

## Two policies

| Policy | Legal candidates considered | Local optimization | Selection |
|---|---:|---|---|
| M1 | First in the ranking | None | Lowest immediate loss |
| M2 | First three, or fewer if necessary | Up to six private updates per candidate, with step zero eligible | Lowest loss across those candidate traces |

For M2, only unpinned movable vertices on the merged face and straightened neighbors take local steps. Each branch starts with fresh Adam moments at 0.65. Shared vertices can also change the colors of incident faces outside this patch. The comparison uses the entire image and the complete affected neighborhood. The winning state inherits the surviving optimizer histories except where local motion has displaced a vertex.

A permanent reduction must spend a face to advance its schedule, so even the best candidate may raise loss. A missing legal candidate leaves the mesh intact. The step counter keeps advancing and the solver tries to catch up while the reduction window remains open.

## A case where the third choice wins

```python
from reduce import ReduceSimulation
from topology_trials import four_regions

rgb, _ = four_regions()
mesh = ReduceSimulation(rgb / 255., 12, 0, "adam", .65)
for _ in range(5):
    mesh.step()
event = mesh.reduce_one("M2", 0)
assert event["winner"] >= 0 and len(mesh.faces) == 11
print(event["before"]["loss"])
for i, attempt in enumerate(event["attempts"]):
    trace = attempt["trace"]
    print(i + 1, trace[0]["loss"], trace[attempt["best"]]["loss"])
```

In this small example the starting MSE is 0.020073. The values below come from the three actual trials, rounded for readability.

| Immediate rank | After merge | Best after local search |
|---:|---:|---:|
| 1 | 0.018833 | 0.017458 |
| 2 | 0.020002 | 0.018317 |
| 3 | 0.020079 | **0.016703** |

The third candidate initially raises the loss slightly. Moving its surviving vertices yields the lowest score of the three. This example illustrates the value of a local search without establishing a general advantage after many later edits.

## The 30-face comparison

M1 and M2 share the first 20 steps from the same starting density and seed. From step 21 through 120, the target follows the [growth schedule](04-growth.md) in reverse, rounding the number of deletions down. Going from 240 faces to 30 can require multiple merges in one step. Each merge restarts the ranking on the current mesh. Steps 121–200 refine the resulting geometry with the usual T1 search.

**Code** · [Ranking and trial traces](../reduce.py) · [Schedule](../reduce_trials.py) · [Independent reintegration tests](../tests/test_reduce.py)
