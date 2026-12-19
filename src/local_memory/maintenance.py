"""Offline maintenance. No plaintext temporary databases or automatic deletion."""
from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import sqlite3
import uuid
import time

from .service import KINDS, MAX_CONTENT, namespace, string
from .vault import Vault
from .platform_security import private_directory, private_file, exclusive_file_lock, sync_directory, current_principal, create_private_file

MANIFEST_ID = "backup-manifest-v1"


@contextmanager
def vault_lock(path: Path):
    """Cooperative exclusive lock for daemon and all maintenance commands."""
    path = Path(path).absolute()
    private_directory(path.parent)
    lock = path.with_name(path.name + ".lock")
    with exclusive_file_lock(lock):
        yield

@contextmanager
def staged_file(destination: Path):
    """Publish only verified files, atomically, without replacing existing data."""
    destination = Path(destination).absolute()
    private_directory(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError("Destination exists")
    stage = destination.parent / (".memory-stage-" + uuid.uuid4().hex)
    create_private_file(stage)
    try:
        yield stage
        private_file(stage)
        with stage.open("r+b") as stream:
            os.fsync(stream.fileno())
        os.link(stage, destination)  # Atomic no-overwrite publication.
        sync_directory(destination.parent)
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
    private_file(source)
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
             "status": "proposed", "origin": "import", "origin_uid": current_principal(),
             "source_sha256": hashlib.sha256(raw).hexdigest(),
             "authority": "evidence", "version": 1, "created": time.time()}
    with vault.db:
        id_ = vault.insert(entry)
        if vault.get(id_) != entry:
            raise ValueError("Import verification failed")
        vault.insert({"type": "audit", "action": "import", "uid": current_principal(),
                      "outcome": "allow", "ids": [id_], "time": time.time()})
    return id_
