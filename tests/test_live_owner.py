import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from local_memory.maintenance import vault_lock
from local_memory.owner import LiveOwnerSession
from local_memory.service import Service
from local_memory.vault import Vault


class LiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "private" / "live #1.db"
        self.password = "synthetic-owner-test-passphrase"
        guard = patch("local_memory.owner.privileged", return_value=False)
        guard.start()
        self.addCleanup(guard.stop)
        lock = vault_lock(self.path)
        lock.__enter__()
        self.addCleanup(lock.__exit__, None, None, None)
        self.vault = Vault(self.path, self.password)
        self.addCleanup(self.vault.close)
        self.server = Service(self.vault, 1000)
        self.requests = []
        self.now = 0

        def request(payload):
            self.requests.append(json.dumps(payload))
            return {"ok": True, "result": self.server.execute(1000, payload)}

        self.owner = LiveOwnerSession(self.path, request, clock=lambda: self.now)
        self.addCleanup(self.owner.lock)

    def test_owner_auth_and_restart(self):
        with self.assertRaises(InvalidTag):
            self.owner.unlock(self.password + "bad")
        self.assertFalse(self.owner.active())
        self.owner.unlock(self.password)
        self.assertNotIn(self.password, str(self.requests))
        self.server = Service(self.vault, 1000)
        with self.assertRaises(PermissionError):
            self.owner.create("demo", "fact", "misdirected")
        self.assertFalse(self.owner.active())
        self.assertEqual(self.server.execute(1000, {"action":"list"}), [])

    def test_wrong_path_and_peer(self):
        self.owner.path = self.path.parent / "other.db"
        self.owner.path.touch()
        with self.assertRaises(PermissionError):
            self.owner.unlock(self.password)
        for action in ("editor_info", "editor_list"):
            with self.assertRaises(PermissionError):
                self.server.execute(1001, {"action":action, "uid":1000})
        with self.assertRaises(PermissionError):
            self.server.execute(1001, {"action":"list", "editor_instance":self.server.instance})

    def test_live_revision_and_lock(self):
        self.owner.unlock(self.password)
        ref = self.owner.create("alpha", "fact", "old")["id"]
        token = self.server.execute(1000, dict(action="grant", principal=1001, scopes=["alpha"],
                                    actions=["read"], task="demo", ttl=60))["token"]
        def read(id_):
            return self.server.execute(1001, dict(action="read", id=id_, token=token))["content"]
        self.assertEqual(read(ref), "old")
        updated = self.owner.save(ref, "new")
        with self.assertRaises(PermissionError):
            read(ref)
        self.now = 301
        self.assertFalse(self.owner.active())
        self.assertEqual(read(updated["id"]), "new")

    def test_editor_metadata_and_review_race(self):
        self.owner.unlock(self.password)
        ref = self.owner.create("demo", "document", "private text")["id"]
        secret = self.server.execute(1000, dict(action="put", namespace="demo", kind="secret",
                                                content="synthetic-key"))["id"]
        info = self.server.execute(1000, dict(action="editor_list"))
        self.assertEqual([r["id"] for r in info], [ref])
        self.assertNotIn("content", info[0])
        with self.assertRaises(PermissionError):
            self.server.execute(1000, dict(action="inspect", id=secret, editor_instance=self.server.instance))
        with self.assertRaises(PermissionError):
            self.server.execute(1000, dict(action="review", decision="revoke", id=ref,
                                          expected_status="proposed", editor_instance=self.server.instance))
        self.assertEqual(self.owner.inspect(ref)["status"], "active")
