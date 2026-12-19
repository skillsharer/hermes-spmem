"""Copy into trusted rootfs and run using local-memory-launch.

Exit nonzero if any promised boundary fails. Input is a synthetic record ID and
a host-only absolute canary path; never pass real secrets as arguments.
"""
import json
import os
from pathlib import Path
import socket
import sys

def main():
    allowed_id, host_path = sys.argv[1:]
    assert os.getuid() != 0
    assert not Path(host_path).exists(), "Host path visible"
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            conn = socket.socket(family, socket.SOCK_STREAM)
        except OSError:
            continue
        conn.close()
        raise AssertionError("Network socket creation allowed")
    token = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "memory-token").read_text()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.connect(os.environ["LOCAL_MEMORY_SOCKET"])
        conn.sendall(json.dumps({"action":"read","id":allowed_id,"token":token}).encode()+b"\n")
        with conn.makefile("rb") as stream:
            assert json.loads(stream.readline())["ok"], "Scoped local IPC failed"
    Path("/work/probe.txt").write_text("ephemeral task data")
    try:
        Path("/etc/probe.txt").write_text("must not write")
    except OSError:
        pass
    else:
        raise AssertionError("Root filesystem writable")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
