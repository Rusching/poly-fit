"""Independent checks of known boundaries, correspondence and archived scores."""
import csv
import json
import unittest

import numpy as np
from PIL import Image

from bench.recovery import (SEEDS, SIDE, SITE, adjacency_f1, fit_pair, fixtures,
                            neighbors, paint, raster, reference)
from energy import Energy, _edges
from t1 import TopologySimulation
from trials import coverage


class RecoveryTests(unittest.TestCase):
    """Check that matching and reference geometry stay separate from fitting."""

    def test_geometry_and_identity(self):
        """All six fixtures are legal and their true visible segments hit themselves."""
        for count, (_, _, points, faces) in zip((2, 3, 4, 5, 10, 30), fixtures(), strict=True):
            with self.subTest(count=count):
                self.assertEqual(len(faces), count)
                self.assertEqual(len(points), 2 * count + 2)
                self.assertEqual(len(_edges(faces)), 3 * count + 1)
                labels = raster(points, faces)
                self.assertEqual(len(np.unique(labels)), count)
                colors = paint(faces) / 255.
                mesh = TopologySimulation(colors[labels], count, 0, "adam", .65,
                                          initial=(points, faces))
                self.assertFalse(mesh._violations(points).any())
                self.assertEqual(coverage(reference(points, faces), points, colors,
                                          _edges(faces)), 1.)
                if count == 4:
                    self.assertAlmostEqual(mesh.loss, 0., places=12)
                if count == 5:
                    self.assertEqual(sum(4 in edge for edge in neighbors(faces)), 4)

    def test_raster_ownership(self):
        """Analytic half-planes and nearest-site distances avoid testing the ray rule twice."""
        y, x = np.indices((SIDE, SIDE)) + .5
        (_, _, p, f), *_, (_, _, vp, vf) = fixtures()
        np.testing.assert_array_equal(raster(p, f), x >= 202 - (202 - 76) * y / SIDE)
        sites = np.random.default_rng(31415).random((30, 2)) * SIDE
        distance = np.stack([(x - a) ** 2 + (y - b) ** 2 for a, b in sites])
        np.testing.assert_array_equal(raster(vp, vf), distance.argmin(axis=0))
        with self.assertRaises(ValueError):
            raster(p, f[:1])
        with self.assertRaises(ValueError):
            raster(p, f * 2)
        p[5] = p[4]
        with self.assertRaises(ValueError):
            reference(p, f)

    def test_match_and_penalty(self):
        """Unmatched neighbors count against F1 even if a graph subset is perfect."""
        _, _, p, f = list(fixtures())[3]
        a = raster(p, f)
        shuffled = [f[i] for i in (3, 0, 4, 2, 1)]
        self.assertEqual(adjacency_f1(a, f, raster(p, shuffled), shuffled), 1.)
        flat = np.zeros_like(a)
        self.assertEqual(adjacency_f1(a, f, flat, [[0, 1, 2, 3]]), 0.)
        self.assertEqual(adjacency_f1(a, f, flat, f), 0.)

    def test_actual_schedules(self):
        """A two-face fit reaches the prescribed count at 120 and still refines to 200."""
        _, _, points, faces = next(fixtures())
        image = paint(faces)[raster(points, faces)]
        runs = list(fit_pair(image, 2, SEEDS[0]))
        self.assertEqual([name for name, _, _ in runs], ["R", "G"])
        for _, sim, count120 in runs:
            self.assertEqual((sim.iteration, count120, len(sim.faces)), (200, 2, 2))
            self.assertAlmostEqual(sim.loss, Energy(image / 255., sim.faces)
                                   .evaluate(sim.points)[0], places=12)

    def test_public_artifacts(self):
        """Check all published inputs, representative endpoints and five-seed means."""
        data = SITE / "data"
        examples = json.loads((data / "recovery.json").read_text(encoding="utf-8"))
        with (data / "recovery.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 60)
        self.assertEqual(len(examples), 6)
        for entry in examples:
            key, truth = entry["id"], entry["truth"]
            labels = raster(np.array(truth["p"]), truth["f"])
            rgb = np.array(truth["c"])[labels]
            with Image.open(SITE / "gallery" / "synthetic" / (key + ".png")) as image:
                np.testing.assert_array_equal(np.asarray(image), rgb)
            for method in ("R", "G"):
                all_rows = [r for r in rows if (r["id"], r["method"]) == (key, method)]
                self.assertCountEqual([int(r["seed"]) for r in all_rows], SEEDS)
                endpoint = entry[method]
                fitted = Energy(rgb / 255., endpoint["f"]).evaluate(endpoint["p"])
                self.assertAlmostEqual(fitted[0], endpoint["loss"], places=12)
                np.testing.assert_array_equal(np.rint(fitted[1] * 255), endpoint["c"])
                valid = [r for r in all_rows if int(r["reached"])]
                self.assertEqual(len(valid), entry["summary"][method]["reached"])
                for metric in ("loss", "coverage", "adjacency"):
                    self.assertAlmostEqual(float(all_rows[0][metric]), endpoint[metric])
                    self.assertAlmostEqual(np.mean([float(r[metric]) for r in valid]),
                                           entry["summary"][method][metric])
