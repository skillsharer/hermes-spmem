"""Authenticated local-only task transport; never expose tokens to model tools."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

from .service import namespace, valid_principal


class TaskUnavailable(RuntimeError):
    pass


def profile_path(value):
    if not value or not Path(value).is_absolute():
        raise ValueError("An explicit absolute task profile is required")
    return Path(value).resolve()


def _token_file(env):
    value = env.get("LOCAL_MEMORY_TOKEN_FILE")
    if not value and env.get("CREDENTIALS_DIRECTORY"):
        value = str(Path(env["CREDENTIALS_DIRECTORY"]) / "memory-token")
    if not value or not Path(value).is_absolute():
        raise ValueError("An absolute task credential path is required")
    path = Path(value)
    if os.name == "nt":
        from .windows_security import private_file
        private_file(path)
        with path.open("rb") as stream:
            raw = stream.read(80)
    else:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.getuid())
                    or info.st_mode & 0o077):
                raise PermissionError("Unsafe credential file")
            raw = stream.read(80)
    token = raw.rstrip(b"\r\n").decode("ascii")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("Invalid task credential")
    return token


class TaskClient:
    def __init__(self, transport, token, home, write_namespace=None, capture=False):
        self._transport, self._token = transport, token
        self.bound_profile = False
        self.home, self.write_namespace, self.capture = home, write_namespace, capture

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        home = profile_path(env.get("LOCAL_MEMORY_HERMES_HOME"))
        scope = env.get("LOCAL_MEMORY_WRITE_NAMESPACE")
        if scope:
            scope = namespace(scope)
        capture = env.get("LOCAL_MEMORY_CAPTURE_TURNS", "0")
        if capture not in ("0", "1") or (capture == "1" and not scope):
            raise ValueError("Invalid capture configuration")
        if os.name == "nt":
            from .windows_pipe import request, pipe_path
            from .windows_security import canonical_sid, current_sid
            if env.get("LOCAL_MEMORY_SOCKET"):
                raise ValueError("Unexpected POSIX endpoint")
            endpoint = env["LOCAL_MEMORY_PIPE"]
            pipe_path(endpoint)
            owner = canonical_sid(env["LOCAL_MEMORY_OWNER_SID"])
            if owner == current_sid():
                raise ValueError("Separate service identity required")
            def transport(payload):
                return request(endpoint, payload, owner_sid=owner)
        else:
            from .ipc import request
            if env.get("LOCAL_MEMORY_PIPE"):
                raise ValueError("Unexpected Windows endpoint")
            endpoint = Path(env["LOCAL_MEMORY_SOCKET"])
            owner = int(env["LOCAL_MEMORY_OWNER_UID"])
            if not endpoint.is_absolute() or not valid_principal(owner) or owner == os.getuid():
                raise ValueError("Invalid separate service identity or endpoint")
            def transport(payload):
                return request(endpoint, payload, expected_uid=owner)
        client = cls(transport, _token_file(env), home, scope, capture == "1")
        client.bound_profile = True
        return client

    def call(self, action, **args):
        if not self._token or action not in {"lease_status", "release_lease", "search", "read", "propose", "deliver", "use_credential"} or {"action", "token"} & args.keys():
            raise TaskUnavailable("Secure memory unavailable")
        try:
            response = self._transport({"action": action, **args, "token": self._token})
            if response.get("ok") is not True:
                raise ValueError("Denied")
            return response["result"]
        except Exception:
            raise TaskUnavailable("Secure memory request denied or unavailable") from None

    def permissions(self):
        grant = self.call("lease_status")
        actions, scopes = set(grant["actions"]), set(grant["scopes"])
        if grant.get("credential_available") is not True:
            actions.discard("use_credential")
        if self.write_namespace and (self.write_namespace not in scopes or "propose" not in actions):
            raise TaskUnavailable("Configured proposal scope not granted")
        return actions, grant.get("remaining_seconds")

    def check(self):
        return self.permissions()[0]

    def close(self):
        self._token = None
