"""Owner sessions for offline and running local vaults."""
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
    live = False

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

    def import_memory(self, path, scope):
        from .maintenance import import_document
        import stat
        if self.live or not self.active():
            raise PermissionError("Unlock the offline editor first")
        path = Path(path)
        if (path.name not in {"MEMORY.md", "USER.md"} or not path.is_absolute()
                or not stat.S_ISREG(path.lstat().st_mode) or path.resolve() != path):
            raise ValueError("Choose a trusted regular memory file")
        return import_document(self.service.vault, path, scope, "fact")

    def records(self):
        after = ""
        rows = []
        while True:
            page = self._call("editor_list", after=after)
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

    def review(self, record_id, decision, expected_status=None):
        record = self.inspect(record_id)
        if expected_status is not None and expected_status != record["status"]:
            raise ValueError("Record changed")
        if record["status"] == "revoked":
            raise ValueError("Immutable history")
        return self._call("review", id=record_id, decision=decision, expected_status=record["status"])


def owner_transport(endpoint):
    """Authenticate the server as the current owner before sending requests."""
    import os
    principal = current_principal()
    if os.name == "nt":
        from .windows_pipe import request, pipe_path
        pipe_path(endpoint)
        return lambda payload: request(endpoint, payload, owner_sid=principal)
    from .ipc import request
    if not Path(endpoint).is_absolute():
        raise ValueError("Use an absolute socket path")
    return lambda payload: request(endpoint, payload, expected_uid=principal)


class LiveOwnerSession(OwnerSession):
    """Owner OS identity grants access. The passphrase gates this UI only."""
    live = True

    def __init__(self, path, transport, clock=time.monotonic):
        super().__init__(path, clock)
        self.transport = transport
        self.instance = None

    def _request(self, **payload):
        response = self.transport(payload)
        if response.get("ok") is not True:
            raise PermissionError("Service unavailable or request denied")
        return response["result"]

    def unlock(self, password):
        self.lock()
        if privileged():
            raise PermissionError("Use the non-admin vault owner account")
        info = self._request(action="editor_info")
        if not info.get("instance") or not self.path.samefile(info["path"]):
            raise PermissionError("Different vault")
        Vault.verify_password(self.path, password)
        self._request(action="editor_info", editor_instance=info["instance"])
        self.instance = info["instance"]
        self.deadline = self.clock() + IDLE_SECONDS

    def lock(self):
        self.instance = None
        super().lock()

    def active(self):
        if self.instance and self.clock() >= self.deadline:
            self.lock()
        return self.instance is not None

    def _call(self, action, **args):
        if not self.active():
            raise PermissionError("Locked")
        try:
            return self._request(action=action, editor_instance=self.instance, **args)
        except Exception:
            self.lock()
            raise
