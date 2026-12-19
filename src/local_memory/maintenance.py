"""Offline maintenance. No plaintext temporary databases or automatic deletion."""
from __future__ import annotations

from contextlib import closing, contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import time

from .service import KINDS, MAX_CONTENT, namespace, string
from .vault import Vault, private_directory

MANIFEST_ID = "backup-manifest-v1"


@contextmanager
def vault_lock(path: Path):
    """Cooperative exclusive lock for daemon and all maintenance commands."""
    path = Path(path).absolute()
    private_directory(path.parent)
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Invalid lock ownership or mode")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@contextmanager
def staged_file(destination: Path):
    """Publish only verified files, atomically, without replacing existing data."""
    destination = Path(destination).absolute()
    private_directory(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError("Destination exists")
    fd, name = tempfile.mkstemp(prefix=".memory-stage-", dir=destination.parent)
    os.close(fd)
    stage = Path(name)
    try:
        yield stage
        with stage.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(stage, destination)  # Atomic no-overwrite publication.
        directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        stage.unlink(missing_ok=True)
        for suffix in ("-journal", "-wal", "-shm"):
            Path(str(stage) + suffix).unlink(missing_ok=True)


def _copy(vault: Vault, stage: Path):
    with closing(sqlite3.connect(stage)) as db:
        vault.db.backup(db)


def _manifest(vault: Vault) -> dict:
    rows = vault.db.execute("SELECT payload FROM backup_manifest").fetchall()
    if len(rows) != 1:
        raise ValueError("Invalid backup manifest")
    manifest = vault._open(MANIFEST_ID, rows[0][0])
    if manifest != vault.verify():
        raise ValueError("Backup inventory verification failed")
    return manifest


def backup(source: Path, destination: Path, password: str) -> dict:
    with vault_lock(source), Vault(source, password, existing=True) as vault:
        inventory = vault.verify()
        with staged_file(destination) as stage:
            _copy(vault, stage)
            with Vault(stage, password, existing=True) as copy:
                if copy.verify() != inventory:
                    raise ValueError("Snapshot mismatch")
                with copy.db:
                    copy.db.execute("CREATE TABLE backup_manifest(payload BLOB NOT NULL)")
                    copy.db.execute("INSERT INTO backup_manifest VALUES (?)", (copy._seal(MANIFEST_ID, inventory),))
                _manifest(copy)
        return inventory


def restore(source: Path, destination: Path, password: str) -> dict:
    # Copy the backup before opening it; original is never modified.
    source = Path(source).absolute()
    private_directory(source.parent)
    if source.is_symlink() or not source.is_file() or source.stat().st_uid != os.getuid() or source.stat().st_mode & 0o077:
        raise PermissionError("Backup must be an owner-only regular file")
    with vault_lock(destination), staged_file(destination) as stage:
        # Snapshot is closed/immutable; no live vault or journal is accepted as backup.
        for suffix in ("-journal", "-wal", "-shm"):
            if Path(str(source) + suffix).exists():
                raise ValueError("Backup has unexpected sidecar")
        with source.open("rb") as src, stage.open("wb") as dst:
            while chunk := src.read(1024 * 1024):
                dst.write(chunk)
        with Vault(stage, password, existing=True, allow_backup=True) as copy:
            inventory = _manifest(copy)
            with copy.db:
                copy.db.execute("DROP TABLE backup_manifest")
            if copy.verify() != inventory:
                raise ValueError("Restored inventory mismatch")
    return inventory


def import_document(vault: Vault, path: Path, scope: str, kind: str) -> str:
    """Explicit owner import of exact UTF-8 bytes as unapproved evidence."""
    scope = namespace(scope)
    if kind not in KINDS:
        raise ValueError("Invalid kind")
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_CONTENT * 4 + 1)
    if len(raw) > MAX_CONTENT * 4:
        raise ValueError("Document too large")
    content = string(raw.decode("utf-8"), MAX_CONTENT)
    entry = {"type": "record", "namespace": scope, "kind": kind, "content": content,
             "status": "proposed", "origin": "import", "origin_uid": os.getuid(),
             "source_sha256": hashlib.sha256(raw).hexdigest(),
             "authority": "evidence", "version": 1, "created": time.time()}
    with vault.db:
        id_ = vault.insert(entry)
        if vault.get(id_) != entry:
            raise ValueError("Import verification failed")
        vault.insert({"type": "audit", "action": "import", "uid": os.getuid(),
                      "outcome": "allow", "ids": [id_], "time": time.time()})
    return id_
