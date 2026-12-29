# 03 · Changing neighbors

[Previous — Gradients](02-gradients.md) · [Next — Growth](04-growth.md)

A vertex can move a long way while its incident polygons keep the same neighbors. When two junctions are almost on top of each other, the better move may be to connect the opposite pair of regions. A T1 exchange tests that change explicitly.

## The local edit

```text
           C                         C
       \       /                 \       /
         \ u /                     \   /
      A    |    B        →     A    u─v    B
         / v \                     /   \
       /       \                 /       \
           D                         D
```

The shared edge between A and B disappears. C and D gain an edge. The edit reuses the same vertex identifiers and changes four face rings. The contact point suggested by collapsing the edge is a construction aid. A committed state must have two distinct endpoints.

The original endpoints must be unpinned interior junctions of degree three. The four incident regions must be distinct. A and B each need at least four vertices, since each loses one. C and D must have no existing shared edge. The search also checks orientation, degeneracy, intersections and full-mesh legality.

## Which proposal wins?

First test several openings around the old midpoint. The directions come from the old edge's perpendicular and the four surrounding arms. Scale them by the median distance to the outer arm endpoints. Retain the legal opening with the lowest RGB error.

Simply comparing the result after six local steps against the old mesh before those six steps would favor the new connection. The main comparison gives both links the same opportunity.

1. Keep the original connectivity in one branch and use the new opening in the other.
2. In each branch, clear local Adam history and move only the two endpoints for six trial steps. Intermediate error may rise.
3. Take each branch's lowest loss over its initial state and six updates.
4. Commit the exchange only when the new minimum beats the old minimum by more than $10^{-12}$. Verify legality and recompute the whole-image score again before committing.

A rejection leaves the current mesh and optimizer history intact. An accepted exchange clears the two reused vertices' Adam moments and ages. Other vertices retain theirs. The old branch is a control, so its trial updates never leak into the simulation.

## Search budget and ordinary steps

In the main comparisons, the solver attempts exchanges every tenth ordinary step. Each search considers up to 12 eligible edges, prioritizing up to six shorter than one pixel and filling the rest by a seeded random permutation. It rechecks each edge against the current mesh because an earlier accepted edit may have changed its neighborhood.

For ordinary Adam updates, the local geometric solver visits vertices in seeded order. If a proposed coordinate change would invalidate the mesh, it halves that vertex's displacement up to eight times. Other vertices can keep moving. An ordinary step enforces legal geometry but can raise RGB error. The strict improvement rule above applies to T1 acceptance.

## Check one exchange

```python
from t1 import TopologySimulation
from topology_trials import four_regions

rgb, start = four_regions()
mesh = TopologySimulation(rgb / 255., 4, 42, "adam", .65, initial=start)
event = mesh.exchange(4, 5, trials=6)
assert event is not None
old = min(s["loss"] for s in event["oldTrace"])
new = event["newTrace"][event["best"]]["loss"]
assert new < old - 1e-12
print(event["ids"], old, new)
```

For this fixture the original connection reaches approximately 0.020458 and the new one reaches 0.001087. The [exchange tests](../tests/test_t1.py) independently reconstruct both traces and check the exact neighbor pairs before and after acceptance.

**Code** · [Candidate generation](../topology_trials.py) · [T1 edit](../t1.py) · [Local collision checks](../mesh_native.cpp)
