"""Guard the compression policy for both Windows packagers."""

import shlex
import unittest
from pathlib import Path


class PortableBuildTests(unittest.TestCase):
    def test_packagers_do_not_use_ambient_binary_processing(self):
        workflows = Path(__file__).resolve().parents[2] / ".github" / "workflows"
        for package in ("corridor-lab", "tracecanary"):
            with self.subTest(package=package):
                path = workflows / f"{package}-portable-windows.yml"
                commands = [line.strip().removeprefix("run: ") for line in path.read_text().splitlines()
                            if line.strip().startswith("run: pyinstaller ")]
                self.assertEqual(len(commands), 1)
                args = shlex.split(commands[0])
                self.assertIn("--noupx", args)
                self.assertNotIn("--strip", args)
                self.assertNotIn("-s", args)
