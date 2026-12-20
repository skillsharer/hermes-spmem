"""One Linux owner exchange over private stdin/stdout pipes. No identity changes."""
import json
import os
from pathlib import Path
import sys


def exchange(uid, gid, path, stream):
    if (uid <= 0 or gid <= 0 or os.getresuid() != (uid,) * 3
            or os.getresgid() != (gid,) * 3 or os.getgroups()):
        raise PermissionError("Unexpected owner identity")
    from .ipc import MAX_REQUEST, request
    raw = stream.read(MAX_REQUEST + 1)
    if len(raw) > MAX_REQUEST:
        raise ValueError("Oversized request")
    payload = json.loads(raw)
    if payload.get("action") not in {"grant", "revoke_lease"}:
        raise PermissionError("Only lease operations allowed")
    return request(path, payload, expected_uid=uid)


if __name__ == "__main__":
    try:
        answer = exchange(int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]), sys.stdin.buffer)
        sys.stdout.write(json.dumps(answer))
    except Exception:
        sys.exit(1)
