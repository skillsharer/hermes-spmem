"""Encrypted record persistence. Only the trusted service opens this vault."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


from .platform_security import private_directory, private_file, create_private_file


class Vault:
    """SQLite stores opaque authenticated ciphertext, not searchable plaintext.

    A random DEK is wrapped by a scrypt-derived KEK. No plaintext fallback.
    A trusted, non-writable parent path is a deployment prerequisite.
    """
    def __init__(self, path: Path, password: str, *, existing: bool = False, allow_backup: bool = False):
        path = Path(path).absolute()
        private_directory(path.parent)
        if not isinstance(password, str) or len(password) < 16:
            raise ValueError("Use a strong passphrase of at least 16 characters")
        fresh = False
        if existing and not path.exists():
            raise FileNotFoundError("Vault does not exist")
        try:
            create_private_file(path)
        except FileExistsError:
            private_file(path)
        else:
            fresh = True
            private_file(path)
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = Path(str(path) + suffix)
            if os.path.lexists(sidecar):
                private_file(sidecar)
        self.db = sqlite3.connect(path)
        try:
            self.db.execute("PRAGMA temp_store=MEMORY")
            self.db.execute("PRAGMA trusted_schema=OFF")
            self.db.execute("PRAGMA journal_mode=DELETE")
            if fresh:
                salt = os.urandom(16)
                key = os.urandom(32)
                kek = self._derive(password, salt)
                nonce = os.urandom(12)
                wrapped = nonce + AESGCM(kek).encrypt(nonce, key, b"local-memory:v1:dek")
                with self.db:
                    self.db.execute("CREATE TABLE header(salt BLOB NOT NULL, wrapped BLOB NOT NULL)")
                    self.db.execute("INSERT INTO header VALUES (?, ?)", (salt, wrapped))
                    self.db.execute("CREATE TABLE objects(id TEXT PRIMARY KEY, payload BLOB NOT NULL)")
                    self.db.execute("PRAGMA user_version=3")
            else:
                if self.db.execute("PRAGMA user_version").fetchone()[0] != 3:
                    raise ValueError("Unsupported vault; no automatic migration")
                if not allow_backup and self.db.execute("SELECT 1 FROM sqlite_master WHERE name='backup_manifest'").fetchone():
                    raise ValueError("Restore verified backup before opening")
                key = self._unwrap(self.db, password)
            self.cipher = AESGCM(key)
        except Exception:
            self.db.close()
            raise

    @classmethod
    def _unwrap(cls, db, password):
        salt, wrapped = db.execute("SELECT salt, wrapped FROM header").fetchone()
        if len(salt) != 16 or len(wrapped) != 60:
            raise ValueError("Invalid vault header")
        return AESGCM(cls._derive(password, salt)).decrypt(
            wrapped[:12], wrapped[12:], b"local-memory:v1:dek")

    @classmethod
    def verify_password(cls, path, password):
        """Check the existing header locally without modifying the live database."""
        if not isinstance(password, str) or len(password) < 16:
            raise ValueError("Invalid password")
        path = Path(path).absolute()
        private_file(path)
        private_directory(path.parent)
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            cls._unwrap(db, password)
        finally:
            db.close()

    @staticmethod
    def _derive(password: str, salt: bytes) -> bytes:
        return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode())

    def _seal(self, id_: str, obj: dict, *, cipher=None) -> bytes:
        nonce = os.urandom(12)
        plain = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        return nonce + (cipher or self.cipher).encrypt(nonce, plain, ("local-memory:v1:" + id_).encode())

    def _open(self, id_: str, blob: bytes) -> dict:
        return json.loads(self.cipher.decrypt(blob[:12], blob[12:], ("local-memory:v1:" + id_).encode()))

    def insert(self, obj: dict) -> str:
        id_ = uuid.uuid4().hex
        self.db.execute("INSERT INTO objects VALUES (?, ?)", (id_, self._seal(id_, obj)))
        return id_

    def get(self, id_: str) -> dict | None:
        row = self.db.execute("SELECT payload FROM objects WHERE id=?", (id_,)).fetchone()
        return self._open(id_, row[0]) if row else None

    def replace(self, id_: str, obj: dict) -> None:
        if self.db.execute("UPDATE objects SET payload=? WHERE id=?", (self._seal(id_, obj), id_)).rowcount != 1:
            raise ValueError("Unknown record")

    def objects(self):
        for id_, blob in self.db.execute("SELECT id,payload FROM objects"):
            yield id_, self._open(id_, blob)

    def verify(self) -> dict:
        if self.db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
        digest = hashlib.sha256()
        count = 0
        for id_, blob in self.db.execute("SELECT id,payload FROM objects ORDER BY id"):
            obj = self._open(id_, blob)
            if not isinstance(obj, dict) or obj.get("type") not in {"record", "audit"}:
                raise ValueError("Invalid encrypted object")
            digest.update(id_.encode() + len(blob).to_bytes(8, "big") + blob)
            count += 1
        return {"count": count, "sha256": digest.hexdigest()}

    def rotate(self, new_password: str) -> None:
        """Offline full DEK rotation in one SQLite transaction."""
        if not isinstance(new_password, str) or len(new_password) < 16:
            raise ValueError("Use a strong passphrase of at least 16 characters")
        self.verify()
        key, salt, nonce = os.urandom(32), os.urandom(16), os.urandom(12)
        new_cipher = AESGCM(key)
        wrapped = nonce + AESGCM(self._derive(new_password, salt)).encrypt(nonce, key, b"local-memory:v1:dek")
        with self.db:
            # Fetch ciphertext, not decrypted corpus. Verify each new blob before commit.
            for id_, blob in self.db.execute("SELECT id,payload FROM objects").fetchall():
                obj = self._open(id_, blob)
                replacement = self._seal(id_, obj, cipher=new_cipher)
                if json.loads(new_cipher.decrypt(replacement[:12], replacement[12:], ("local-memory:v1:" + id_).encode())) != obj:
                    raise ValueError("Rotation verification failed")
                self.db.execute("UPDATE objects SET payload=? WHERE id=?", (replacement, id_))
            self.db.execute("UPDATE header SET salt=?, wrapped=?", (salt, wrapped))
        self.cipher = new_cipher

    def close(self):
        self.db.close()
        del self.cipher

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
