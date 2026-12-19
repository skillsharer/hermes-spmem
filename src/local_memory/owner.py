"""Offline owner session. No agent RPC or remote endpoints."""
from contextlib import ExitStack
from pathlib import Path
import time

from .maintenance import vault_lock
from .platform_security import current_principal, privileged, private_file
from .service import Service
from .vault import Vault

KINDS = ("fact", "document", "skill")
IDLE_SECONDS = 300


class OwnerSession:
    def __init__(self, path, clock=time.monotonic):
        self.path = Path(path).absolute()
        self.clock = clock
        self.resources = ExitStack()
        self.service = None
        self.deadline = 0

    def unlock(self, password):
        self.lock()
        if privileged():
            raise PermissionError("Use the non-admin vault owner account")
        private_file(self.path)
        with ExitStack() as stack:
            stack.enter_context(vault_lock(self.path))
            vault = stack.enter_context(Vault(self.path, password, existing=True))
            self.service = Service(vault, current_principal())
            self.resources = stack.pop_all()
            self.deadline = self.clock() + IDLE_SECONDS

    def lock(self):
        self.service = None
        self.deadline = 0
        self.resources.close()

    def active(self):
        if self.service and self.clock() >= self.deadline:
            self.lock()
        return self.service is not None

    def touch(self):
        if self.active():
            self.deadline = self.clock() + IDLE_SECONDS

    def _call(self, action, **args):
        if not self.active():
            raise PermissionError("Locked")
        return self.service.execute(self.service.owner_uid, {"action": action, **args})

    def records(self):
        after = ""
        rows = []
        while True:
            page = self._call("list", after=after)
            for record in page:
                if record["kind"] in KINDS:
                    rows.append({k: record[k] for k in ("id", "namespace", "kind", "status", "version", "origin")})
            if len(page) < 20:
                return sorted(rows, key=lambda r: (r["namespace"], r["kind"], r["id"]))
            after = page[-1]["id"]

    def inspect(self, record_id):
        record = self._call("inspect", id=record_id)
        if record["kind"] not in KINDS:
            raise PermissionError("Unsupported editor record")
        return record

    def create(self, namespace, kind, content):
        if kind not in KINDS:
            raise ValueError("Unsupported editor record")
        return self._call("put", namespace=namespace, kind=kind, content=content)

    def save(self, record_id, content):
        self.inspect(record_id)
        return self._call("edit", id=record_id, content=content)

    def review(self, record_id, decision):
        record = self.inspect(record_id)
        if record["status"] == "revoked":
            raise ValueError("Immutable history")
        return self._call("review", id=record_id, decision=decision)
