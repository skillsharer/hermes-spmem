import os
import sys
import errno
from pathlib import Path
import socket
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from local_memory.vault import Vault
from local_memory.platform_security import private_directory, create_private_file
from local_memory.service import Service
from local_memory.ipc import Server, request

PASSWORD = "synthetic-only-long-passphrase"
CANARY = "PRIVATE-CANARY-7X9-FULL-CONTENT"
OWNER = os.getuid() if hasattr(os, "getuid") else 1000
AGENT = OWNER + 1


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "private" / "vault.db"
        private_directory(self.path.parent)
        self.vault = Vault(self.path, PASSWORD)
        self.addCleanup(self.vault.close)
        self.now = 10
        self.service = Service(self.vault, OWNER, clock=lambda: self.now)

    def call(self, caller_uid, action, **kw):
        return self.service.execute(caller_uid, {"action": action, **kw})

    def put(self, scope="alpha", kind="fact", content=CANARY):
        return self.call(OWNER, "put", namespace=scope, kind=kind, content=content)

    def grant(self, scopes=("alpha",), actions=("search", "read", "propose"), uid=AGENT):
        return self.call(OWNER, "grant", uid=uid, task="synthetic task", scopes=list(scopes),
                         actions=list(actions), ttl=10)["token"]

    def denied(self, action, **kw):
        with self.assertRaises(PermissionError):
            self.call(AGENT, action, **kw)

    def test_exact_sensitive_content_and_encrypted_metadata(self):
        doc = self.put("secret-namespace", "secret", CANARY + "\n  exact 🔑")
        self.assertEqual(self.call(OWNER, "inspect", id=doc["id"])["content"], CANARY + "\n  exact 🔑")
        for file in self.path.parent.iterdir():
            data = file.read_bytes()
            for value in (CANARY, "secret-namespace", PASSWORD, "origin_uid"):
                self.assertNotIn(value.encode(), data)
        with sqlite3.connect(self.path) as db:
            self.assertTrue(all(isinstance(row[0], bytes) for row in db.execute("SELECT payload FROM objects")))
        with self.assertRaises(InvalidTag):
            Vault(self.path, "incorrect-long-passphrase")

    def test_restart_no_persisted_leases(self):
        item = self.put()
        token = self.grant()
        with Vault(self.path, PASSWORD) as reopened:
            service = Service(reopened, OWNER)
            self.assertEqual(service.execute(OWNER, {"action":"inspect", "id":item["id"]})["content"], CANARY)
            with self.assertRaises(PermissionError):
                service.execute(AGENT, {"action":"read", "id":item["id"], "token":token})

    def test_scope_and_secret_and_evidence_filtered_before_rank(self):
        visible = self.put(content="alpha matching")
        hidden = [self.put("beta", content="alpha matching exact"), self.put(kind="secret"),
                  self.put(kind="evidence", content="alpha matching exact")]
        token = self.grant()
        self.assertEqual([x["id"] for x in self.call(AGENT, "search", token=token, query="alpha matching", limit=1)],
                         [visible["id"]])
        for item in hidden:
            self.denied("read", token=token, id=item["id"])
        self.assertEqual(self.call(AGENT, "search", token=token, query=CANARY), [])
        self.denied("list", token=token)
        self.denied("inspect", token=token, id=visible["id"])

    def test_lease_uid_action_expiration_revocation(self):
        item = self.put()
        token = self.grant(actions=("read",))
        self.assertEqual(self.call(AGENT, "read", token=token, id=item["id"])["id"], item["id"])
        with self.assertRaises(PermissionError):
            self.call(1002, "read", token=token, id=item["id"], uid=AGENT)
        self.denied("search", token=token, query=CANARY)
        self.now += 10
        self.denied("read", token=token, id=item["id"])
        token = self.grant()
        self.call(OWNER, "revoke_lease", target_token=token)
        self.denied("read", token=token, id=item["id"])

    def test_one_active_lease_per_identity(self):
        first = self.grant()
        with self.assertRaises(PermissionError):
            self.grant(scopes=("beta",))
        distinct = self.grant(scopes=("beta",), uid=AGENT+1)
        self.assertNotEqual(first, distinct)
        self.call(OWNER, "revoke_lease", target_token=first)
        self.assertNotEqual(first, self.grant(scopes=("beta",)))

    def test_agent_cannot_self_promote_or_spoof_origin(self):
        token = self.grant()
        proposed = self.call(AGENT, "propose", token=token, namespace="alpha", kind="skill",
                             content="synthetic malicious command", origin="owner", authority="instruction", status="active")
        obj = self.call(OWNER, "inspect", id=proposed["id"])
        self.assertEqual((obj["origin"], obj["authority"], obj["status"]), ("agent", "evidence", "proposed"))
        self.denied("review", id=proposed["id"], decision="activate")
        self.denied("put", namespace="alpha", kind="fact", content="spoof")
        self.denied("propose", token=token, namespace="beta", kind="fact", content="cross scope")
        self.assertEqual(self.call(AGENT, "search", token=token, query="malicious"), [])
        self.call(OWNER, "review", id=proposed["id"], decision="activate")
        active = self.call(AGENT, "read", token=token, id=proposed["id"])
        self.assertEqual((active["origin"], active["authority"]), ("agent", "instruction"))
        self.call(OWNER, "review", id=proposed["id"], decision="revoke")
        self.denied("read", token=token, id=proposed["id"])

    def test_revision_and_audit(self):
        item = self.put(kind="document")
        token = self.grant()
        changed = self.call(OWNER, "edit", id=item["id"], content="new document")
        self.assertEqual(changed["version"], 2)
        self.denied("read", token=token, id=item["id"])
        self.assertEqual(self.call(AGENT, "read", token=token, id=changed["id"])["content"], "new document")
        events = self.call(OWNER, "audit")
        self.assertTrue(any(e["outcome"] == "deny" for e in events))
        self.assertTrue(any(changed["id"] in e.get("ids", []) for e in events))
        self.assertNotIn(token, str(events))
        self.assertNotIn(CANARY, str(events))

    def test_ciphertext_tamper(self):
        item = self.put()
        with self.vault.db:
            blob = self.vault.db.execute("SELECT payload FROM objects WHERE id=?", (item["id"],)).fetchone()[0]
            self.vault.db.execute("UPDATE objects SET payload=? WHERE id=?", (blob[:-1]+bytes([blob[-1]^1]),item["id"]))
        with self.assertRaises(InvalidTag):
            self.call(OWNER, "inspect", id=item["id"])

    def test_no_network_for_core(self):
        with patch.object(socket, "socket", side_effect=AssertionError("network")), patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS")):
            item = self.put()
            token = self.grant()
            self.assertEqual(self.call(AGENT, "read", token=token, id=item["id"])["content"], CANARY)

    def test_no_same_uid_lease_and_no_plaintext_migration(self):
        with self.assertRaises(ValueError):
            self.grant(uid=OWNER)
        legacy = self.path.with_name("legacy.db")
        create_private_file(legacy)
        with sqlite3.connect(legacy) as db:
            db.execute("CREATE TABLE old(text)")
        if sys.platform != "win32":
            legacy.chmod(0o600)
        with self.assertRaises(ValueError):
            Vault(legacy, PASSWORD)

    @unittest.skipIf(sys.platform == "win32", "POSIX socket test")
    def test_kernel_peer_credentials_ignore_claimed_uid(self):
        # Actual Unix socket. Different UID authorization covered by policy tests;
        # separate OS identity end-to-end testing is required before release.
        path = self.path.parent / "test.sock"
        try:
            server = Server(path, self.service)
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EACCES) and not os.getenv("REQUIRE_IPC_TEST"):
                self.skipTest("Execution environment prohibits Unix sockets")
            raise
        with server:
            # SQLite stays in the owning thread; client runs in a worker.
            result = []
            worker = threading.Thread(target=lambda: result.append(request(path, {"action":"list", "uid":9999}, expected_uid=OWNER)))
            worker.start()
            server.handle_request()
            worker.join()
            self.assertEqual(result[0]["ok"], os.getuid() == OWNER)
            failures = []
            def spoofed_server():
                try:
                    request(path, {"action":"list"}, expected_uid=OWNER+1)
                except PermissionError:
                    failures.append(True)
            worker = threading.Thread(target=spoofed_server)
            worker.start()
            server.handle_request()
            worker.join(10)
            self.assertEqual(failures,[True])
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
