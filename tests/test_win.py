"""win.run finds Windows tools even when PATH doesn't name them.

A systemd user service on WSL gets no /mnt/c directories on PATH (WSL adds them to
login shells only), so `ipconfig.exe` alone is FileNotFoundError and every probe comes
back empty. From 2026-10-22 the collector service stored ~17,000 such samples.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from netutils.win import _resolve


class TestResolve(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.system32 = self.root / "System32"
        self.ps_dir = self.system32 / "WindowsPowerShell" / "v1.0"
        self.ps_dir.mkdir(parents=True)
        for path in (self.system32 / "ipconfig.exe", self.ps_dir / "powershell.exe"):
            path.write_text("")
            path.chmod(0o755)
        self.dirs = (self.system32, self.ps_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_tool_on_path_is_left_to_path(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.system32)}):
            self.assertEqual(_resolve("ipconfig.exe", self.dirs), "ipconfig.exe")

    def test_a_tool_off_path_is_found_in_system32(self):
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin"}):
            self.assertEqual(_resolve("ipconfig.exe", self.dirs), str(self.system32 / "ipconfig.exe"))

    def test_powershell_is_found_in_its_own_dir(self):
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin"}):
            self.assertEqual(_resolve("powershell.exe", self.dirs), str(self.ps_dir / "powershell.exe"))

    def test_a_tool_found_nowhere_keeps_its_name(self):
        # run() then fails as before: FileNotFoundError, empty output.
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin"}):
            self.assertEqual(_resolve("nope.exe", self.dirs), "nope.exe")


if __name__ == "__main__":
    unittest.main()
