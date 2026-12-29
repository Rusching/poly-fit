# 02 · How moving a vertex changes the loss

[Previous — Objective](01-formulation.md) · [Next — Topology](03-topology.md)

The simplest gradient check is a movable divider. If the divider sits too far left of a black-to-white transition, shifting it right transfers black area from the mixed face to the black face. That transfer lowers the loss. We can measure the first-order change using only the two colors and the image along the divider.

## One edge, two endpoint gradients

Take a shared edge oriented from $a$ to $b$ along face $i$'s positive ring. Face $j$ traverses it backwards. Write $b-a=(d_x,d_y)$ and $x(t)=a+t(b-a)$ for $t$ between 0 and 1. The length-weighted outward normal of $i$ is $n_L=(d_y,-d_x)$.

```text
       a ●          t = 0
         │
 face i  │ ───→     n_L       face j
         │
       b ●          t = 1
```

Expanding $i$ trades an infinitesimal strip of $j$ for the same strip of $i$. The change in squared error per unit traded area is

$$
J(t)=\lVert I(x(t))-c_i\rVert^2-\lVert I(x(t))-c_j\rVert^2.
$$

Perturb the endpoints independently. The point at $t$ moves by $(1-t)\delta a+t\delta b$. Only displacement normal to the edge sweeps area to first order. Consequently the two additive contributions are

$$
\nabla_a E \mathrel{+}= \frac{n_L}{3WH}\int_0^1 (1-t)J(t)\,dt,
$$

$$
\nabla_b E \mathrel{+}= \frac{n_L}{3WH}\int_0^1 tJ(t)\,dt.
$$

Add these terms over the incident edges of each vertex. Exterior sides have no admissible normal motion. The optimizer masks constrained components and pinned vertices.

**Why can we hold the mean colors fixed in this derivative?** Each current color minimizes its own squared error. In the chain rule, its multiplier is $2(A_ic_i-S_i)=0$. The implementation still recomputes every affected mean after moving a vertex.

## Pixel boundaries

Inside a pixel the jump $J$ is constant. Each subinterval therefore contributes its length in parameter space times the integrand at its midpoint. If a segment lies exactly on a color discontinuity for a nonzero length, the two one-sided slopes may differ. The implementation uses their symmetric average as a convention. See [the grid-jump test](../tests/test_energy.py).

## Check the arithmetic

Use three identical rows of five pixels. Each row reads black, black, black, white, white. Put the cut at $x=2$, one pixel left of the transition. Its two incident faces have average channels 0 and $2/3$. Moving both endpoints together by a small amount changes the loss according to

$$
E(x)=\frac{2(3-x)}{5(5-x)},\qquad E'(2)=-\frac{4}{45}.
$$

The two endpoints contribute equally here, each supplying $-2/45$ in the x direction. In general the endpoint weights give different answers.

Run this snippet at the repository root. The numerical check refits colors after both perturbations.

```python
import numpy as np
from energy import Energy

image = np.zeros((3, 5, 3))
image[:, 3:] = 1
model = Energy(image, [[0, 1, 4, 5], [1, 2, 3, 4]])
p = np.array([[0, 0], [2, 0], [5, 0], [5, 3], [2, 3], [0, 3]], float)
loss, colors, gradient = model.evaluate(p)
shift = np.zeros_like(p)
shift[[1, 4], 0] = 1e-5
numeric = (model.evaluate(p + shift)[0] - model.evaluate(p - shift)[0]) / 2e-5
analytic = gradient[[1, 4], 0].sum()
np.testing.assert_allclose([loss, analytic, numeric], [2/15, -4/45, -4/45])
print(loss, analytic, numeric)
```

The full suite adds diagonals, concave faces, constant images, a random interior fan, coincident grid lines and invalid geometry.

```sh
python -m unittest tests.test_energy -v
```

**Code** · [Grid traversal and edge integration](../energy.cpp) · [Differentiation checks](../tests/test_energy.py)
