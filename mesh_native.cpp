#include <algorithm>
#include <cmath>
#include <vector>

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C"
#endif

namespace {
struct Point {
    double x, y;
    Point operator-(Point b) const { return {x - b.x, y - b.y}; }
    double dot(Point b) const { return x * b.x + y * b.y; }
    double cross(Point b) const { return x * b.y - y * b.x; }
};

struct Edge {
    int i, j;
    double left, right, top, bottom;
};

// Coordinate tolerance for contact tests, in working pixels.
constexpr double eps = 1e-9;

// Keep the same fan summation for both whole-mesh and local checks.
bool collapsed(const Point* p, const int* ring) {
    int n = *ring++;
    Point o = p[ring[0]];
    double area2 = 0;
    for (int k = 2; k < n; ++k)
        area2 += (p[ring[k-1]] - o).cross(p[ring[k]] - o);
    return area2 <= 2e-8;
}

Edge bounds(const Point* p, int i, int j) {
    Point a = p[i], b = p[j];
    return {i, j, std::min(a.x,b.x), std::max(a.x,b.x),
                  std::min(a.y,b.y), std::max(a.y,b.y)};
}

// Adjacent edges may meet only at their common vertex.
bool conflict(Edge a, Edge b, const Point* p) {
    Point u = p[a.j] - p[a.i], v = p[b.j] - p[b.i];
    if (a.i == b.i || a.j == b.i || a.i == b.j || a.j == b.j) {
        if (a.j == b.i || a.j == b.j) std::swap(a.i, a.j);
        if (a.i == b.j) std::swap(b.i, b.j);
        u = p[a.j] - p[a.i];
        v = p[b.j] - p[b.i];
        return u.dot(v) > 0 && std::abs(u.cross(v)) <= eps * std::sqrt(std::max(u.dot(u), v.dot(v)));
    }
    auto separated = [&](Edge f, Edge g, Point s) {
        double d = eps * std::sqrt(s.dot(s));
        double a = s.cross(p[g.i] - p[f.i]), b = s.cross(p[g.j] - p[f.i]);
        return (a > d && b > d) || (a < -d && b < -d);
    };
    return !separated(a, b, u) && !separated(b, a, v);
}
}

// Mark only vertices involved in a violation, allowing distant updates to proceed.
EXPORT void violations(const Point* p, const int* faces, int face_count, const int* edges,
                       int edge_count, unsigned char* bad) {
    for (int i = 0; i < face_count; ++i) {
        bool bad_area = collapsed(p, faces);
        int n = *faces++;
        if (bad_area)
            for (int k = 0; k < n; ++k) bad[faces[k]] = 1;
        faces += n;
    }
    std::vector<Edge> boxes;
    boxes.reserve(edge_count);
    for (int e = 0; e < edge_count; ++e) {
        int i = edges[2*e], j = edges[2*e+1];
        Point d = p[i] - p[j];
        if (d.dot(d) <= eps * eps) bad[i] = bad[j] = 1;
        boxes.push_back(bounds(p, i, j));
    }
    // A sweep limits exact segment checks to overlapping bounding boxes.
    std::sort(boxes.begin(), boxes.end(), [](Edge a, Edge b) { return a.left < b.left; });
    for (int i = 0; i < edge_count; ++i) {
        const Edge& a = boxes[i];
        for (int j = i+1; j < edge_count && boxes[j].left <= a.right + eps; ++j) {
            const Edge& b = boxes[j];
            if (b.bottom < a.top - eps || b.top > a.bottom + eps) continue;
            if (conflict(a, b, p)) bad[a.i] = bad[a.j] = bad[b.i] = bad[b.j] = 1;
        }
    }
}

namespace {
struct Star {
    std::vector<const int*> faces;
    std::vector<int> edges;
};

// Index the entire envelope between old and proposed endpoints. Every half-step
// stays inside, so accepted edits never invalidate the index during this sweep.
class Grid {
    int n, w, h;
    std::vector<std::vector<int>> bins;

    int cell(double z, int extent) const {
        return std::min(n-1, int(n * std::clamp(z, 0.0, double(extent)) / extent));
    }

public:
    Grid(int nf, int width, int height)
        : n(int(std::sqrt(nf))), w(width), h(height), bins(n*n) {}

    void insert(int index, Edge box, const Point* p, const Point* d) {
        for (int i : {box.i, box.j}) {
            double x = p[i].x + d[i].x, y = p[i].y + d[i].y;
            box.left = std::min(box.left, x);
            box.right = std::max(box.right, x);
            box.top = std::min(box.top, y);
            box.bottom = std::max(box.bottom, y);
        }
        for (int r = cell(box.top-eps, h); r <= cell(box.bottom+eps, h); ++r)
            for (int c = cell(box.left-eps, w); c <= cell(box.right+eps, w); ++c)
                bins[r*n+c].push_back(index);
    }

    // Recompute both boxes from the current, partially updated mesh.
    bool blocked(int index, const int* edges, const Point* p) const {
        Edge a = bounds(p, edges[2*index], edges[2*index+1]);
        Point d = p[a.i] - p[a.j];
        if (d.dot(d) <= eps * eps) return true;
        for (int r = cell(a.top, h); r <= cell(a.bottom, h); ++r) {
            for (int c = cell(a.left, w); c <= cell(a.right, w); ++c) {
                for (int j : bins[r*n+c]) {
                    if (j == index) continue;
                    Edge b = bounds(p, edges[2*j], edges[2*j+1]);
                    if (b.left > a.right+eps || a.left > b.right+eps ||
                        b.top > a.bottom+eps || a.top > b.bottom+eps) continue;
                    if (conflict(a,b,p)) return true;
                }
            }
        }
        return false;
    }
};

bool in_bounds(double old, double next, int extent) {
    if (old == 0 || old == extent) return old == next;
    return next > 0 && next < extent;
}
}

// Each trial changes only the incident faces and edges of the selected vertex.
EXPORT void local_step(Point* p, const Point* d, const int* order, int nv,
                       const int* faces, int nf, const int* edges, int ne, int w, int h) {
    std::vector<Star> stars(nv);
    Grid grid(nf, w, h);
    for (int i = 0; i < nf; ++i) {
        for (int j = 1; j <= *faces; ++j) stars[faces[j]].faces.push_back(faces);
        faces += *faces + 1;
    }
    for (int e = 0; e < ne; ++e) {
        int i = edges[2*e], j = edges[2*e+1];
        stars[i].edges.push_back(e);
        stars[j].edges.push_back(e);
        grid.insert(e, bounds(p,i,j), p, d);
    }
    for (int k = 0; k < nv; ++k) {
        int i = order[k];
        if (d[i].x == 0 && d[i].y == 0) continue;
        const Star& star = stars[i];
        Point old = p[i];
        for (double t = 1; t >= 1.0/256; t *= 0.5) {
            Point next{old.x + d[i].x*t, old.y + d[i].y*t};
            if (!in_bounds(old.x,next.x,w) || !in_bounds(old.y,next.y,h)) continue;
            p[i] = next;
            auto invalid = [&](const int* ring) { return collapsed(p, ring); };
            auto blocked = [&](int edge) { return grid.blocked(edge, edges, p); };
            if (std::none_of(star.faces.begin(), star.faces.end(), invalid)
                && std::none_of(star.edges.begin(), star.edges.end(), blocked)) break;
            p[i] = old;
        }
    }
}
