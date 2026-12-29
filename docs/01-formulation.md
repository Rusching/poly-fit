# 01 · Fitting an image with flat-colored regions

[Method guide](../README.md) · [Next — Gradients](02-gradients.md)

Suppose a single polygon covers the entire image. What color minimizes its reconstruction error? The answer is its average RGB. The same argument solves the color of every face once a partition is given. That leaves the shape of the partition as the search problem.

## The model

Use coordinates in pixels, with x pointing right and y pointing down. The image occupies the rectangle $[0,W] \times [0,H]$. Pixel $(j,k)$ contributes its RGB vector on the entire unit square $[j,j+1) \times [k,k+1)$. We divide the stored channels by 255 without applying a transfer function.

Let $P_i$ be a polygonal face with color $c_i$. Together the faces fill the rectangle, with disjoint interiors. Minimize the mean squared error per channel

$$
E = \frac{1}{3WH}\sum_{i=1}^N\int_{P_i}\lVert I(x,y)-c_i\rVert^2\,dA.
$$

The optimization uses only this term. The mesh must still be legal. Its straight sides can bound concave regions. Each face has one simple ring, and neighboring faces traverse their shared segment in opposite directions. Frame corners stay fixed and frame points slide along their sides.

## Eliminate color analytically

For each face, compute its area $A_i$ and the vector $S_i$ of integrated RGB. Let $Q$ be the sum of squared RGB components over the image. Expanding the squares gives

$$
3WH E=Q+\sum_i\left(A_i\lVert c_i\rVert^2-2c_i\cdot S_i\right).
$$

Setting each color derivative to zero yields

$$
c_i^*=S_i/A_i,\qquad
E^*=\frac{Q-\sum_i\lVert S_i\rVert^2/A_i}{3WH}.
$$

When a segment bisects a pixel, each side receives half that pixel's area and color integral. An infinitesimal displacement can therefore change the loss even when the set of pixel centers inside each face stays the same.

## Integrating across the grid

For a point $(x,y)$, let $F(x,y)=\int_0^x I(s,y)\,ds$. A row-wise prefix sum gives its value at the left edge of every pixel. Interpolate linearly inside that pixel. With positive signed-area rings, Green's theorem gives

$$
A_i=\oint_{\partial P_i} x\,dy,\qquad
S_i=\oint_{\partial P_i} F(x,y)\,dy.
$$

The [native evaluator](../energy.cpp) splits each segment at grid crossings. The integrand is affine on each piece, so midpoint integration is exact up to floating-point arithmetic. A shared segment contributes opposite signs to its incident faces. Horizontal segments have zero contribution to these two particular integrals. Moving one vertically can still change the objective.

## From partition to search

A random start clips Voronoi cells to the frame using reflected sites. The optimizer then moves the actual shared vertices. The sites play no further role. Growth can instead start at a single rectangle. A denser initialization can shrink by removing shared edges.

For example, an image containing equal areas of black and white has a single-face solution of $(0.5,0.5,0.5)$ with $E=0.25$. A legal two-face partition aligned with their straight interface gives zero error. Reaching that partition from a particular initialization is a separate question. The [synthetic experiments](recovery.md) measure the difference.

**Code** · [Python interface](../energy.py) · [Mesh and steps](../mesh.py) · [Tests](../tests/test_energy.py)
