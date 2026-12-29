"""Loopback integration tests for the studio, gallery and session boundaries."""
import base64
import http.client
import json
import threading
import unittest

from server import LabServer, SITE


class FitServerTests(unittest.TestCase):
    """Exercise the actual server with small RGB images and independent clients."""

    @classmethod
    def setUpClass(cls):
        cls.lab = LabServer()
        cls.thread = threading.Thread(target=cls.lab.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.lab.shutdown()
        cls.lab.server_close()
        cls.thread.join()

    def request(self, path, payload=None, status=200, **headers):
        """Keep the same HTTP error handling for both assets and commands."""
        conn = http.client.HTTPConnection(self.lab.host, timeout=30)
        try:
            if payload is None:
                conn.request("GET", path, headers=headers)
            else:
                headers.setdefault("Content-Type", "application/json")
                conn.request("POST", path, json.dumps(payload), headers)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, (path, raw[:180]))
            if status >= 400:
                self.assertTrue(json.loads(raw)["error"])
                return
            if payload is None:
                return raw
            return json.loads(raw)
        finally:
            conn.close()

    @staticmethod
    def body(**updates):
        """Keep a sharp two-tone boundary and non-square dimensions."""
        rgb = (bytes([224, 187, 58]) * 20 + bytes([39, 55, 101]) * 28) * 32
        return dict(width=48, height=32, rgb=base64.b64encode(rgb).decode(),
                    count=5, seed=42, lr=.65, steps=10, method="growth",
                    t1=True, merge="M2") | updates

    def start(self, **updates):
        session = self.request("/api/fit/start", self.body(**updates))
        self.addCleanup(self.request, "/api/close", {"id": session["id"]})
        return session["id"], session["frame"]

    def test_three_paths_reach_target(self):
        """All paths retain their pre-edit geometry until the first edit."""
        sessions = set()
        for method, start in (("random", 5), ("growth", 1), ("reduction", 9)):
            with self.subTest(method=method):
                sid, initial = self.start(method=method, start=start)
                self.assertNotIn(sid, sessions)
                sessions.add(sid)
                self.assertEqual(len(initial["f"]), start)
                self.assertNotIn("rgb", initial)
                states = [initial]
                for n in (1, 5, 4):
                    batch = self.request("/api/fit/advance", dict(id=sid, steps=n))
                    self.assertEqual(len(batch["frames"]), n)
                    states.extend(batch["frames"])
                self.assertEqual(len(states[1]["f"]), start)
                self.assertEqual([len(f["f"]) for f in states[6:]], [5] * 5)
                for frame in states:
                    self.assertEqual(len(frame["p"]), 2 * len(frame["f"]) + 2)
                    self.assertEqual(len(frame["c"]), len(frame["f"]))
                    self.assertTrue(0 <= frame["loss"] <= 1)
                    self.assertTrue(all(0 <= c <= 255 for color in frame["c"] for c in color))
                self.assertEqual(sorted(f["seconds"] for f in states),
                                 [f["seconds"] for f in states])
                self.request("/api/fit/advance", dict(id=sid, steps=1), 400)

    def test_invalid_settings(self):
        """Invalid requests must not consume the limited number of session slots."""
        for change in (dict(width=513), dict(height=1), dict(rgb="bad!"), dict(rgb="AA=="),
                       dict(count=True), dict(count=501), dict(t1=1), dict(steps=1),
                       dict(lr=0), dict(seed=-1), dict(method="other"), dict(merge="M3"),
                       dict(method="reduction", start=5), dict(method="growth", start=6)):
            with self.subTest(change=change):
                self.request("/api/fit/start", self.body(**change), 400)
        self.request("/api/fit/start", self.body(), 403, Origin="https://example.org")
        self.request("/api/fit/start", self.body(), 400, **{"Content-Type": "text/plain"})
        self.start()

    def test_route_and_step_limits(self):
        """Rejected actions must not spend any steps or update another session."""
        sid, _ = self.start(steps=3, t1=False)
        for n in (0, 7, 4, True):
            self.request("/api/fit/advance", dict(id=sid, steps=n), 400)
        self.request("/api/action", dict(id=sid, action="step", steps=1), 400)
        fixed = self.request("/api/start", self.body(optimizer="adam"))
        self.addCleanup(self.request, "/api/close", dict(id=fixed["id"]))
        self.request("/api/fit/advance", dict(id=fixed["id"], steps=1), 400)
        frames = self.request("/api/fit/advance", dict(id=sid, steps=3))["frames"]
        self.assertEqual(len(frames), 3)
        self.request("/api/close", dict(id=sid))
        self.request("/api/fit/advance", dict(id=sid, steps=1), 400)
        self.assertEqual(self.request("/api/close", dict(id=sid)), {})

    def test_static_routes(self):
        """Serve the public tree and the six local specialist tools in separate scopes."""
        for name in ("studio.html", "studio.js", "studio.css", "standalone.html", "index.html",
                     "growth.html", "reduce.html", "allocation.html", "repair.html",
                     "pair.html", "topology.html"):
            self.assertTrue(self.request("/" + name))
        self.assertEqual(self.request("/site/?local=1"), (SITE / "index.html").read_bytes())
        photo = self.request("/site/gallery/synthetic/slant.png?v=1")
        self.assertEqual(photo, (SITE / "gallery/synthetic/slant.png").read_bytes())
        self.assertTrue(self.request("/site/data/recovery.csv").startswith(b"id,method,seed,"))
        self.assertEqual(len(json.loads(self.request("/site/data/recovery.json"))), 6)
        for path in ("/site/../web/index.html", "/site/%2e%2e/web/index.html",
                     "/site/..\\web\\index.html", "/site//gallery/synthetic/slant.png",
                     "/site/./data/recovery.json", "/site/data/recovery.json:stream",
                     "/site/gallery/synthetic/", "/site/unknown.py", "/server.py",
                     "/api/sample"):
            with self.subTest(path=path):
                self.request(path, status=404)
        self.request("/site/data/recovery.json", status=403, Host="unrelated.invalid")
