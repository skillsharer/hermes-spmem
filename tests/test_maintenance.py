import os
import sys
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from local_memory.vault import Vault
from local_memory.maintenance import backup, restore, import_document, vault_lock
from local_memory.service import Service
from local_memory.platform_security import private_directory, private_file, current_principal
if sys.platform != "win32":
    from local_memory.launcher import task_unit, trusted_path

PASS = "synthetic-only-passphrase"
NEW = "rotated-synthetic-passphrase"
CANARY = "EXACT-SENSITIVE-4C8A\r\n keep trailing space "

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "private"
        private_directory(self.root)
        self.path = self.root / "vault.db"
        with Vault(self.path, PASS) as vault:
            self.id = Service(vault, current_principal()).execute(current_principal(), {
                "action":"put","namespace":"private","kind":"secret","content":CANARY})["id"]

    def test_backup_restore_and_inventory(self):
        snapshot, restored = self.root / "backup.db", self.root / "restore.db"
        result = backup(self.path, snapshot, PASS)
        before = snapshot.read_bytes()
        self.assertEqual(result, restore(snapshot, restored, PASS))
        self.assertEqual(before, snapshot.read_bytes())
        with Vault(restored, PASS) as vault:
            self.assertEqual(vault.get(self.id)["content"], CANARY)
            self.assertEqual(vault.verify(), result)
        for file in (self.path, snapshot, restored):
            private_file(file)
            self.assertNotIn(CANARY.encode(), file.read_bytes())
        with self.assertRaises(ValueError):
            Vault(snapshot, PASS)
        with self.assertRaises(FileExistsError):
            restore(snapshot, restored, PASS)
        with self.assertRaises(FileExistsError):
            backup(self.path, snapshot, PASS)

    def test_backup_detects_object_deletion_and_wrong_key(self):
        snapshot, restored = self.root / "backup.db", self.root / "restore.db"
        backup(self.path, snapshot, PASS)
        with self.assertRaises(InvalidTag):
            restore(snapshot, restored, NEW)
        self.assertFalse(restored.exists())
        with sqlite3.connect(snapshot) as db:
            db.execute("DELETE FROM objects WHERE id=?", (self.id,))
        with self.assertRaises(ValueError):
            restore(snapshot, restored, PASS)
        self.assertFalse(restored.exists())

    def test_rotation_changes_ciphertext_and_password(self):
        with Vault(self.path, PASS) as vault:
            old = vault.verify()
            vault.rotate(NEW)
            self.assertNotEqual(vault.verify()["sha256"], old["sha256"])
            self.assertEqual(vault.get(self.id)["content"], CANARY)
        with self.assertRaises(InvalidTag):
            Vault(self.path, PASS)
        with Vault(self.path, NEW) as vault:
            self.assertEqual(vault.get(self.id)["content"], CANARY)

    def test_rotation_rolls_back_on_error(self):
        with Vault(self.path, PASS) as vault:
            old = vault.verify()
            original = vault._seal
            def fail(id_, obj, **kwargs):
                if id_ == self.id:
                    raise RuntimeError("injected failure")
                return original(id_, obj, **kwargs)
            with patch.object(vault, "_seal", side_effect=fail):
                with self.assertRaises(RuntimeError):
                    vault.rotate(NEW)
            self.assertEqual(old, vault.verify())
        with Vault(self.path, PASS) as vault:
            self.assertEqual(vault.get(self.id)["content"], CANARY)

    def test_lock_excludes_maintenance(self):
        with vault_lock(self.path):
            with self.assertRaises(BlockingIOError):
                backup(self.path, self.root / "blocked.db", PASS)
        self.assertFalse((self.root / "blocked.db").exists())

    def test_import_preserves_exact_source_and_is_proposed(self):
        source = self.root / "SKILL.md"
        source.write_bytes(CANARY.encode())
        with Vault(self.path, PASS) as vault:
            id_ = import_document(vault, source, "alpha", "skill")
            obj = vault.get(id_)
            self.assertEqual(obj["content"], CANARY)
            self.assertEqual((obj["status"], obj["origin"], obj["authority"]), ("proposed", "import", "evidence"))
            service = Service(vault, current_principal())
            token = service.execute(current_principal(), {"action":"grant","uid":(current_principal()+1 if hasattr(os, "getuid") else "S-1-5-21-99-99-99-1001"),"task":"test","scopes":["alpha"],"actions":["read"]})["token"]
            with self.assertRaises(PermissionError):
                service.execute((current_principal()+1 if hasattr(os, "getuid") else "S-1-5-21-99-99-99-1001"), {"action":"read","id":id_,"token":token})
        self.assertEqual(source.read_bytes(), CANARY.encode())
        self.assertNotIn(CANARY.encode(), self.path.read_bytes())

    def test_missing_source_not_created(self):
        missing = self.root / "missing.db"
        with self.assertRaises(FileNotFoundError):
            backup(missing, self.root / "backup.db", PASS)
        self.assertFalse(missing.exists())

@unittest.skipIf(sys.platform == "win32", "POSIX launcher")
class LauncherTests(unittest.TestCase):
    def test_unit_properties_and_no_token(self):
        args = task_unit(unit="local-memory-"+"a"*32+".service",uid=1001,gid=1001,
                         rootfs="/opt/task-root",socket_path="/run/vault.sock",credential_path="/run/token",
                         ttl=30,command=["/usr/bin/python3","-c","print(1)"])
        for value in ["PrivateNetwork=yes","RestrictAddressFamilies=AF_UNIX","NoNewPrivileges=yes",
                      "ProtectSystem=strict","CapabilityBoundingSet=","KillMode=control-group",
                      "RuntimeMaxSec=30s","StandardOutput=null","RootDirectory=/opt/task-root",
                      "LoadCredential=memory-token:/run/token","--expand-environment=no","MemorySwapMax=0","LimitCORE=0"]:
            self.assertIn(value,args)
        self.assertEqual(args[-4:], ["--","/usr/bin/python3","-c","print(1)"])
        with self.assertRaises(ValueError):
            task_unit(unit="arbitrary.service",uid=0,gid=0,rootfs="/",socket_path="/run/socket",
                      credential_path="/run/token",ttl=30,command=["/bin/sh"])

    def test_unsafe_path_rejected(self):
        with self.assertRaises(ValueError):
            trusted_path(Path("/root/../../tmp"), owners={0}, expected="directory")
        with self.assertRaises(ValueError):
            trusted_path(Path("/tmp/space dir"), owners={0}, expected="directory")

if __name__ == "__main__":
    unittest.main()
