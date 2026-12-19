"""Encrypted record persistence. Only the trusted service opens this vault."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import stat
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


def private_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Vault requires an owner-only directory")


class Vault:
    """SQLite stores opaque authenticated ciphertext, not searchable plaintext.

    A random DEK is wrapped by a scrypt-derived KEK. No plaintext fallback.
    A trusted, non-writable parent path is a deployment prerequisite.
    """
    def __init__(self, path: Path, password: str):
        path = Path(path).absolute()
        private_directory(path.parent)
        if not isinstance(password, str) or len(password) < 16:
            raise ValueError("Use a strong passphrase of at least 16 characters")
        fresh = False
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError("Vault file must be owner-only")
        else:
            os.close(fd)
            fresh = True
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
                salt, wrapped = self.db.execute("SELECT salt, wrapped FROM header").fetchone()
                if len(salt) != 16 or len(wrapped) != 60:
                    raise ValueError("Invalid vault header")
                key = AESGCM(self._derive(password, salt)).decrypt(wrapped[:12], wrapped[12:], b"local-memory:v1:dek")
            self.cipher = AESGCM(key)
        except Exception:
            self.db.close()
            raise

    @staticmethod
    def _derive(password: str, salt: bytes) -> bytes:
        return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode())

    def _seal(self, id_: str, obj: dict) -> bytes:
        nonce = os.urandom(12)
        plain = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        return nonce + self.cipher.encrypt(nonce, plain, ("local-memory:v1:" + id_).encode())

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

    def close(self):
        self.db.close()
        del self.cipher

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
