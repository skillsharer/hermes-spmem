"""Opt-in diagnostics for the operator. Never format exception or request text."""
import sqlite3
import sys

from cryptography.exceptions import InvalidTag


_CATEGORIES = (
    (sqlite3.ProgrammingError, "sqlite-programming"),
    (sqlite3.OperationalError, "sqlite-operation"),
    (sqlite3.Error, "sqlite"),
    (InvalidTag, "authentication"),
    (PermissionError, "permission"),
    (TimeoutError, "timeout"),
    (OSError, "io"),
    (ValueError, "validation"),
    (RuntimeError, "runtime"),
)
_MODULES = frozenset({"ipc", "windows_pipe", "service", "vault", "platform_security",
                      "windows_security", "maintenance", "peer", "credential_use"})


def report(enabled, error):
    if not enabled:
        return
    try:
        category = next((name for cls, name in _CATEGORIES if isinstance(error, cls)), "unexpected")
        frames = []
        tb = error.__traceback__
        while tb:
            module = tb.tb_frame.f_globals.get("__name__", "").removeprefix("local_memory.")
            if module in _MODULES:
                frames.append(f"{module}.py:{tb.tb_lineno}")
            tb = tb.tb_next
        location = " > ".join(frames[-8:]) or "outside service"
        print(f"local-memory [{category}] {location}", file=sys.stderr, flush=True)
    except Exception:
        # A failed log sink must never alter responses or trigger raw traceback output.
        pass
