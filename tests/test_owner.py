from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag

from local_memory.maintenance import vault_lock
from local_memory.owner import IDLE_SECONDS, OwnerSession
from local_memory.vault import Vault

PASSWORD = "disposable-passphrase-for-tests"


class OwnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private" / "vault.db"
        with Vault(self.path, PASSWORD):
            pass
        self.now = 0
        self.owner = OwnerSession(self.path, clock=lambda: self.now)
        self.addCleanup(self.owner.lock)
        # Windows CI runs as Administrator. Exercise the privilege check separately.
        guard = patch("local_memory.owner.privileged", return_value=False)
        guard.start()
        self.addCleanup(guard.stop)

    def test_authentication_and_exclusion(self):
        with patch("local_memory.owner.privileged", return_value=True), self.assertRaises(PermissionError):
            self.owner.unlock(PASSWORD)
        with self.assertRaises(InvalidTag):
            self.owner.unlock(PASSWORD + "wrong")
        with self.assertRaises(PermissionError):
            self.owner.records()
        with vault_lock(self.path), self.assertRaises(BlockingIOError):
            self.owner.unlock(PASSWORD)
        self.owner.unlock(PASSWORD)
        self.assertTrue(self.owner.active())
        self.owner.lock()
        with vault_lock(self.path):
            self.assertFalse(self.owner.active())

    def test_timeout_and_reopen(self):
        self.owner.unlock(PASSWORD)
        self.now += IDLE_SECONDS - 1
        self.owner.touch()
        self.now += 2
        self.assertTrue(self.owner.active())
        self.now += IDLE_SECONDS
        self.owner.touch()
        with self.assertRaises(PermissionError):
            self.owner.create("demo", "skill", "disallowed")
        self.owner.unlock(PASSWORD)
        self.assertEqual(self.owner.records(), [])

    def test_revisions_and_ciphertext(self):
        self.owner.unlock(PASSWORD)
        body = "# SOUL.md\n\nsynthetic-private-canary-831\n"
        old = self.owner.create("orchid", "document", body)
        new = self.owner.save(old["id"], body + "Updated")
        with self.assertRaises(ValueError):
            self.owner.save(old["id"], "stale")
        self.owner.lock()
        for file in self.path.parent.iterdir():
            self.assertNotIn(b"synthetic-private-canary", file.read_bytes())
        self.owner.unlock(PASSWORD)
        self.assertEqual(self.owner.inspect(new["previous_id"])["content"], body)
        self.assertEqual(self.owner.inspect(old["id"])["status"], "revoked")
        self.assertEqual(self.owner.inspect(new["id"])["version"], 2)
        self.assertNotIn("content", self.owner.records()[0])

    def test_review_and_secret_exclusion(self):
        self.owner.unlock(PASSWORD)
        service = self.owner.service
        peer = 1001 if service.owner_uid != 1001 else 1002
        if isinstance(service.owner_uid, str):
            peer = "S-1-5-21-99-99-99-1001"
        token = self.owner._call("grant", principal=peer, task="demo", scopes=["demo"],
                                 actions=["propose", "read"])["token"]
        ref = service.execute(peer, dict(action="propose", token=token, namespace="demo",
                                         kind="skill", content="synthetic skill"))["id"]
        request = dict(action="read", id=ref, token=token)
        with self.assertRaises(PermissionError):
            service.execute(peer, request)
        self.owner.review(ref, "activate")
        self.assertEqual(service.execute(peer, request)["origin"], "agent")
        self.owner.review(ref, "revoke")
        with self.assertRaises(PermissionError):
            service.execute(peer, request)
        secret = self.owner._call("put", namespace="x", kind="secret", content="hidden")["id"]
        for i in range(21):
            self.owner.create("demo", "fact", f"entry {i}")
        self.assertEqual(len(self.owner.records()), 22)
        with self.assertRaises(PermissionError):
            self.owner.inspect(secret)
        with self.assertRaises(PermissionError):
            self.owner.save(secret, "overwrite")
