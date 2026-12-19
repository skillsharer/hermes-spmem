from argparse import Namespace
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from local_memory import residue
from local_memory.hermes_connect import connect


class ResidueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def scan(self):
        return residue.scan([self.root], residue.MARKERS)

    def test_sqlite_wal_and_checkpoint(self):
        db = sqlite3.connect(self.root / "state.db")
        try:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            db.execute("CREATE TABLE messages(content TEXT)")
            db.execute("INSERT INTO messages VALUES(?)", (residue.ALLOWED,))
            db.commit()
            self.assertIn("allowed/sqlite_sidecar", self.scan()["hits"])
        finally:
            db.close()
        self.assertIn("allowed/database", self.scan()["hits"])

    def test_split_markers_unicode_and_redaction(self):
        for i, encoding in enumerate(("utf-8", "utf-16le", "utf-16be")):
            data = residue.SECRET.encode(encoding)
            (self.root / f"private-{i}.log").write_bytes(b"x" * (residue.BLOCK - 3) + data + data)
        (self.root / "history.md").write_text(residue.HIDDEN)
        report = self.scan()
        self.assertEqual(report["hits"], {"secret/log":3, "other_scope/markdown":1})
        self.assertEqual(residue.exit_code(report), 2)
        for value in (residue.SECRET, residue.HIDDEN, "private-", str(self.root)):
            self.assertNotIn(value, json.dumps(report))

    def test_expected_lease_only(self):
        path = self.root / "lease"
        token = "z" * 43
        path.write_bytes(token.encode())
        def check():
            return residue.scan([self.root], {"lease": token}, lease_file=path)
        self.assertEqual(residue.exit_code(check()), 0)
        (self.root / "trace.log").write_text(token)
        self.assertEqual(check()["hits"], {"lease/log":1})
        path.write_text(token + "duplicate")
        self.assertEqual(check()["hits"]["lease/other"], 1)

    def test_incomplete_is_never_clean(self):
        self.assertEqual(residue.exit_code(self.scan()), 3)
        (self.root / "big").write_text("12345")
        with patch.object(residue, "MAX_BYTES", 4):
            self.assertEqual(residue.exit_code(self.scan()), 3)
        with patch.object(residue, "MAX_ENTRIES", 1):
            self.assertEqual(residue.exit_code(self.scan()), 3)
        with patch.object(os, "open", side_effect=PermissionError("private")):
            self.assertEqual(residue.exit_code(self.scan()), 3)

    @unittest.skipIf(os.name == "nt", "POSIX special files")
    def test_links_and_fifo_are_skipped(self):
        (self.root / "cycle").symlink_to(self.root)
        os.mkfifo(self.root / "pipe")
        report = self.scan()
        self.assertEqual(report["skipped"], 2)
        self.assertEqual(residue.exit_code(report), 3)

    def trial(self, rows):
        args = Namespace(model="local-model", port=8080, pipe="trial", owner_sid="sid",
                         socket=Path("/run/trial.sock"), owner_uid=1701,
                         token_file=None, check_only=False, audit_trial=True)
        client = Mock()
        client.check.return_value = {"search"}
        client.call.return_value = rows
        def child(command, **kwargs):
            if "chat" in command:
                (Path(kwargs["env"]["HERMES_HOME"]) / "trace.jsonl").write_text(residue.ALLOWED)
            return Mock(returncode=0)
        with patch("local_memory.hermes_connect.privileged", return_value=False), \
             patch("local_memory.hermes_connect.prompt_password", return_value="z"*43), \
             patch("local_memory.hermes_connect.TaskClient.from_env", return_value=client), \
             patch("local_memory.hermes_connect.subprocess.run", side_effect=child) as run:
            self.run_child = run
            return connect(self.root, args)

    def test_trial_scans_after_chat(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(self.trial([{"content":residue.ALLOWED}]), 2)
        self.assertEqual(self.run_child.call_count, 2)
        self.assertIn("allowed/log", output.getvalue())
        self.assertNotIn("z"*43, output.getvalue())

    def test_wrong_fixture_stops_before_chat(self):
        with self.assertRaises(PermissionError):
            self.trial([])
        self.run_child.assert_not_called()
