"""Use a disposable four-file Git fixture. CI separately exercises the pinned checkout."""
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

# Keep the optional source editor outside the provider distribution.
script = Path(__file__).resolve().parents[1] / "integrations/hermes-desktop/desktop.py"
spec = importlib.util.spec_from_file_location("desktop_setup", script)
desktop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(desktop)


@unittest.skipUnless(shutil.which("git"), "Git is required for Desktop source installs")
class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="desktop checkout ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.paths = [self.root / p for p in sorted(desktop.TARGETS)]
        for path in self.paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"before\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        for path in self.paths:
            path.write_bytes(b"after\n")
        diff = self.git("diff", "--full-index") + b"\n"
        self.git("restore", ".")
        patches = patch.multiple(desktop, REVISION=self.git("rev-parse", "HEAD").decode(),
                                 bundled_patch=lambda: diff)
        patches.start()
        self.addCleanup(patches.stop)

    def git(self, *args):
        return desktop.git(self.root, *args)

    def test_round_trip_and_unrelated_edits(self):
        unrelated = self.root / "other"
        unrelated.write_bytes(b"preserve")
        with patch.dict(os.environ, {"GIT_WORK_TREE": str(self.paths[0].parent)}):
            for action, expected in [("check","unpatched"), ("install","installed"),
                                     ("install","installed"), ("check","installed"),
                                     ("remove","unpatched"), ("remove","unpatched")]:
                self.assertEqual(desktop.manage(self.root, action), expected)
                content = b"before\n" if expected == "unpatched" else b"after\n"
                self.assertTrue(all(path.read_bytes() == content for path in self.paths))
        self.assertEqual(unrelated.read_bytes(), b"preserve")
        self.assertEqual(self.git("diff", "HEAD"), b"")

    def test_staged_partial_and_edited(self):
        first = self.paths[0]
        first.write_bytes(b"after\n")
        with self.assertRaisesRegex(ValueError, "Partial"):
            desktop.manage(self.root, "install")
        self.assertEqual(self.paths[-1].read_bytes(), b"before\n")
        self.git("add", ".")
        first.write_bytes(b"before\n")
        with self.assertRaisesRegex(ValueError, "staged"):
            desktop.manage(self.root, "install")
        self.git("restore", "--staged", ".")
        desktop.manage(self.root, "install")
        first.write_bytes(b"local edit\n")
        with self.assertRaisesRegex(ValueError, "Local changes"):
            desktop.manage(self.root, "remove")
        self.assertEqual(first.read_bytes(), b"local edit\n")
        self.assertEqual(self.paths[-1].read_bytes(), b"after\n")

    def test_wrong_revision_and_subdirectory(self):
        with patch.object(desktop, "REVISION", "0" * 40), self.assertRaisesRegex(ValueError, "revision"):
            desktop.manage(self.root, "install")
        with self.assertRaisesRegex(ValueError, "root"):
            desktop.manage(self.paths[0].parent, "install")
        self.assertEqual(self.git("diff"), b"")
