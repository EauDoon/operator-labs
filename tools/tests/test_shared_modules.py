"""The two packages ship identical copies of the drawing, page and theme code."""

import unittest
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2] / "packages"


class SharedModuleTests(unittest.TestCase):
    def test_copies_are_identical(self):
        for name in ("figure.py", "page.py", "theme.py"):
            with self.subTest(name=name):
                corridor = (PACKAGES / "corridor-lab" / "src" / "corridor_lab" / name).read_text(encoding="utf-8")
                canary = (PACKAGES / "tracecanary" / "src" / "tracecanary" / name).read_text(encoding="utf-8")
                self.assertEqual(corridor, canary, f"copy the changed {name} to the other package")


if __name__ == "__main__":
    unittest.main()
