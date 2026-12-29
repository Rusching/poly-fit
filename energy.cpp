#include <algorithm>
#include <cmath>
#include <vector>

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C"
#endif

namespace {
struct Moment {
    long double area = 0;
    long double sum[3]{};
};

// Partition the parameter interval exactly at grid crossings, without rounding endpoints.
template <class Visit>
void cells(const double* a, double dx, double dy, int w, int h, Visit visit) {
    double bx = dx > 0 ? std::floor(a[0]) + 1 : std::ceil(a[0]) - 1;
    double by = dy > 0 ? std::floor(a[1]) + 1 : std::ceil(a[1]) - 1;
    double tx = dx == 0 ? 2 : (bx - a[0]) / dx;
    double ty = dy == 0 ? 2 : (by - a[1]) / dy;
    double start = 0;
    while (start < 1) {
        const double end = std::min({tx, ty, 1.0});
        const double mid = (start + end) * 0.5;
        const double x = a[0] + mid * dx;
        const int col = std::clamp(int(x), 0, w - 1);
        const int row = std::clamp(int(a[1] + mid * dy), 0, h - 1);
        visit(row, col, x - col, mid, end - start);
        if (end == tx) {
            bx += dx > 0 ? 1 : -1;
            tx = (bx - a[0]) / dx;
        }
        if (end == ty) {
            by += dy > 0 ? 1 : -1;
            ty = (by - a[1]) / dy;
        }
        start = end;
    }
}
}

// Compute mean colors with Green's theorem, then differentiate each shared edge once.
EXPORT int evaluate(int w, int h, int nf, int ne, const double* prefix, double squares,
                    const int* edges, const double* points, double* colors,
                    double* gradient, double* loss) {
    std::vector<Moment> moments(nf);
    const double scale = 1.0 / (3.0 * w * h);
    for (int e = 0; e < ne; ++e) {
        const int* edge = edges + 4 * e;
        const double* a = points + 2 * edge[0];
        const double* b = points + 2 * edge[1];
        const double dx = b[0] - a[0], dy = b[1] - a[1];
        if (dx == 0 && dy == 0) return 1;
        if (dy == 0) continue;
        const long double area = (static_cast<long double>(a[0]) + b[0]) * 0.5L * dy;
        long double sums[3]{};
        // The row primitive is affine inside a pixel, making midpoint quadrature exact.
        cells(a, dx, dy, w, h, [&](int row, int col, double u, double, double length) {
            const double* left = prefix + 3 * (row * (w + 1) + col);
            for (int c = 0; c < 3; ++c)
                sums[c] += length * (left[c] + u * (left[3 + c] - left[c]));
        });
        for (int side = 0; side < 2 && edge[2 + side] >= 0; ++side) {
            Moment& m = moments[edge[2 + side]];
            const int sign = side == 0 ? 1 : -1;
            m.area += sign * area;
            for (int c = 0; c < 3; ++c) m.sum[c] += sign * dy * sums[c];
        }
    }
    long double error = squares;
    for (int i = 0; i < nf; ++i) {
        const Moment& m = moments[i];
        if (m.area <= 0) return 1;
        for (int c = 0; c < 3; ++c) {
            const double mean = std::clamp(double(m.sum[c] / m.area), 0.0, 1.0);
            colors[3 * i + c] = mean;
            error -= m.sum[c] * mean;
        }
    }
    if (!std::isfinite(error) || error * scale < -1e-10L) return 2;
    *loss = std::max(0.0, double(error) * scale);

    for (int e = 0; e < ne; ++e) {
        const int* edge = edges + 4 * e;
        if (edge[3] < 0) continue;
        const double* a = points + 2 * edge[0];
        const double* b = points + 2 * edge[1];
        const double dx = b[0] - a[0], dy = b[1] - a[1];
        const double* ci = colors + 3 * edge[2];
        const double* cj = colors + 3 * edge[3];
        // A segment on a color jump uses the mean of the two one-sided derivatives.
        int offset = 0;
        if (dx == 0 && a[0] > 0 && a[0] < w && a[0] == std::floor(a[0])) offset = 3;
        if (dy == 0 && a[1] > 0 && a[1] < h && a[1] == std::floor(a[1])) offset = 3 * (w + 1);
        double ga = 0, gb = 0;
        cells(a, dx, dy, w, h, [&](int row, int col, double, double t, double length) {
            const double* p = prefix + 3 * (row * (w + 1) + col);
            double jump = 0;
            for (int c = 0; c < 3; ++c) {
                const double twice = (p[c+3] - p[c]) + (p[c+3-offset] - p[c-offset]);
                jump += (ci[c] - cj[c]) * (ci[c] + cj[c] - twice);
            }
            ga += (1 - t) * jump * length;
            gb += t * jump * length;
        });
        gradient[2 * edge[0]] += dy * ga * scale;
        gradient[2 * edge[0] + 1] -= dx * ga * scale;
        gradient[2 * edge[1]] += dy * gb * scale;
        gradient[2 * edge[1] + 1] -= dx * gb * scale;
    }
    return 0;
}
