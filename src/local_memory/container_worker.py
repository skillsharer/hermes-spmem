"""Entrypoints inside a trusted Linux container image. Not exposed to agents."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import time

OWNER_UID = 61000
SOCKET = "/run/local-memory/vault.sock"
TOKEN_PATH = "/work/memory-token"


def valid_task_uid(uid):
    return type(uid) is int and 61001 <= uid <= 65000


def read_token(deadline=None):
    if deadline is None:
        deadline = time.monotonic() + 5
    raw = bytearray()
    while len(raw) < 256 and not raw.endswith(b"\n"):
        remaining = max(0, deadline - time.monotonic())
        if not select.select([0], [], [], remaining)[0]:
            raise TimeoutError("Task credential timeout")
        chunk = os.read(0, 256-len(raw))
        if not chunk:
            break
        raw.extend(chunk)
    if not re.fullmatch(rb"[A-Za-z0-9_-]{43}\n", raw):
        raise ValueError("Invalid task credential")
    return bytes(raw)


def task_environment():
    return {"PATH":"/usr/local/bin:/usr/bin:/bin", "HOME":"/work", "TMPDIR":"/tmp",
            "LANG":"C.UTF-8", "LOCAL_MEMORY_SOCKET":SOCKET,
            "LOCAL_MEMORY_OWNER_UID":str(OWNER_UID), "LOCAL_MEMORY_TOKEN_FILE":TOKEN_PATH}


def bootstrap(uid, command):
    """The child runs as a non-root identity before receiving its lease."""
    if os.getuid() != uid or os.geteuid() != uid or not valid_task_uid(uid):
        raise PermissionError("Unexpected task identity")
    # Assert privilege drop; no setuid, capabilities or privilege gain.
    status = Path("/proc/self/status").read_text()
    fields = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
    if fields.get("NoNewPrivs", "").strip() != "1" or any(
        int(fields[key].strip(), 16) for key in ("CapEff", "CapPrm", "CapAmb")
    ):
        raise PermissionError("Task has excessive privileges")
    token = read_token()
    fd = os.open(TOKEN_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(token.rstrip(b"\n"))
    del token
    # Close stdin, no owner pipe or credential material available in arguments.
    fd = os.open("/dev/null", os.O_RDONLY)
    os.dup2(fd, 0)
    os.close(fd)
    os.chdir("/work")
    os.execve(command[0], command, task_environment())


def watchdog(uid, ttl, command):
    """Trusted PID 1; expiration survives host CLI termination.

    Root is confined to this container with only SETUID/SETGID. Agent
    is a different UID with zero capabilities and cannot stop this watchdog.
    PID namespace teardown on PID 1 exit kills all descendants.
    """
    if os.getpid() != 1 or os.getuid() != 0 or not valid_task_uid(uid):
        raise PermissionError("Container watchdog requires private PID namespace")
    if type(ttl) is not int or not 1 <= ttl <= 3600 or not command or not command[0].startswith("/"):
        raise ValueError("Invalid task")
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda signum, frame: os._exit(128+signum))
    deadline = time.monotonic() + ttl
    token = read_token(deadline)
    with subprocess.Popen([sys.executable, "-I", "-m", "local_memory.container_worker", "bootstrap",
                            str(uid), *command], stdin=subprocess.PIPE, user=uid, group=uid,
                          extra_groups=[], env=task_environment(), cwd="/work",
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        try:
            child.communicate(input=token, timeout=max(.01, deadline-time.monotonic()))
            return child.returncode
        except subprocess.TimeoutExpired:
            # PID 1 exit terminates the entire PID namespace, even detached descendants.
            os._exit(124)


def main():
    args = sys.argv[1:]
    try:
        if args == ["call"]:
            from .ipc import request
            if os.getuid() != OWNER_UID:
                raise PermissionError("Owner request requires owner identity")
            payload = json.loads(sys.stdin.buffer.read(512001))
            print(json.dumps(request(SOCKET, payload, expected_uid=OWNER_UID)))
            return 0
        if args == ["serve"]:
            from .ipc import main as service_main
            sys.argv = ["local-memory", "serve", "--db", "/vault/vault.db", "--socket", SOCKET, "--recover-stale-socket"]
            return service_main()
        if len(args) >= 4 and args[0] == "watchdog":
            return watchdog(int(args[1]), int(args[2]), args[3:])
        if len(args) >= 3 and args[0] == "bootstrap":
            return bootstrap(int(args[1]), args[2:])
        raise ValueError("Invalid worker command")
    except (Exception, KeyboardInterrupt):
        print("Container worker failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
