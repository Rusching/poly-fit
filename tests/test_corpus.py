"""Check the pre-registered public RGB inputs and the separate evaluation geometry."""

import csv
import hashlib
import json
from pathlib import Path
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"
IDS = "collins hopper chelsea raccoon arch pavilion rainier cathedral dahlia espresso sail fox".split()


class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = json.loads((CORPUS / "manifest.json").read_text(encoding="utf8"))

    def test_paired_order_and_credits(self):
        credits = (CORPUS / "SOURCES.md").read_text(encoding="utf8")
        self.assertEqual([item["id"] for item in self.entries], IDS)
        pairs = list(zip(self.entries[::2], self.entries[1::2]))
        self.assertEqual(len({a["category"] for a, b in pairs}), 6)
        for a, b in pairs:
            self.assertEqual(a["category"], b["category"])
            self.assertEqual((a["difficulty"], b["difficulty"]), ("simple", "challenging"))
        for name in IDS:
            self.assertIn(f"`{name}`", credits)
        for name in ("sail", "fox"):
            self.assertTrue((CORPUS / f"{name}.svg").is_file())

    def test_working_rgb_and_contours(self):
        with (CORPUS / "rgb.csv").open(encoding="utf8", newline="") as stream:
            hashes = list(csv.DictReader(stream))
        self.assertEqual([row["id"] for row in hashes], IDS)
        for entry, row in zip(self.entries, hashes):
            with self.subTest(image=entry["id"]):
                with Image.open(ROOT / "site" / "gallery" / (entry["id"] + ".png")) as picture:
                    self.assertEqual((picture.format, picture.mode), ("PNG", "RGB"))
                    width, height = picture.size
                    self.assertEqual((width, height), (int(row["width"]), int(row["height"])))
                    self.assertEqual(max(width, height), 512)
                    self.assertEqual(hashlib.sha256(picture.tobytes()).hexdigest(), row["rgb_sha256"])
                self.assertTrue(entry["lines"])
                for line in entry["lines"]:
                    self.assertGreaterEqual(len(line), 2)
                    for x, y in line:
                        self.assertTrue(0 <= x <= width and 0 <= y <= height)
                    for start, end in zip(line, line[1:]):
                        self.assertNotEqual(start, end)


if __name__ == "__main__":
    unittest.main()
