"""Linux local IPC. No HTTP, DNS or TCP."""
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import struct
import getpass
import argparse
import sys

from .service import Service
from .vault import Vault

MAX_REQUEST = 512_000
MAX_RESPONSE = 16_000_000


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        try:
            _, uid, _ = struct.unpack("3i", self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            line = self.rfile.readline(MAX_REQUEST + 1)
            if len(line) > MAX_REQUEST or not line.endswith(b"\n"):
                raise ValueError("Invalid request")
            result = self.server.service.execute(uid, json.loads(line))
            response = {"ok": True, "result": result}
        except (ValueError, PermissionError, OSError):
            response = {"ok": False, "error": "request denied or invalid"}
        except Exception:
            # Never log input, exception details, or ciphertext keys.
            response = {"ok": False, "error": "service failure"}
        try:
            self.wfile.write(json.dumps(response, ensure_ascii=False).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.UnixStreamServer):
    def __init__(self, path: Path, service: Service):
        if not sys.platform.startswith("linux") or not hasattr(socket, "SO_PEERCRED"):
            raise RuntimeError("Linux peer credentials required")
        self.path = Path(path).absolute()
        info = self.path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("Socket directory must be owned and not group/world writable")
        self.service = service
        super().__init__(str(self.path), Handler)
        try:
            # Access is authorized by kernel UID + capability, not socket mode.
            self.path.chmod(0o666)
        except Exception:
            self.server_close()
            raise

    def server_close(self):
        super().server_close()
        # Never unlink an existing socket if bind failed.
        if getattr(self, "_bound", False):
            self.path.unlink(missing_ok=True)

    def server_bind(self):
        super().server_bind()
        self._bound = True


def request(path, payload):
    data = json.dumps(payload, ensure_ascii=False).encode() + b"\n"
    if len(data) > MAX_REQUEST:
        raise ValueError("Request too large")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(10)
        conn.connect(str(path))
        conn.sendall(data)
        with conn.makefile("rb") as stream:
            response = stream.readline(MAX_RESPONSE + 1)
    if len(response) > MAX_RESPONSE or not response.endswith(b"\n"):
        raise ValueError("Invalid response")
    return json.loads(response)


def main():
    parser = argparse.ArgumentParser(description="Experimental local secure memory")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--db", type=Path, required=True)
    serve.add_argument("--socket", type=Path, required=True)
    call = sub.add_parser("call")
    call.add_argument("--socket", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "call":
        try:
            payload = json.loads(sys.stdin.buffer.read(MAX_REQUEST + 1))
            answer = request(args.socket, payload)
            print(json.dumps(answer, ensure_ascii=False))
            return 0 if answer["ok"] else 1
        except Exception:
            print("Local request failed", file=sys.stderr)
            return 1
    try:
        if os.getuid() == 0:
            raise PermissionError("Never run as root")
        password = getpass.getpass("Vault passphrase: ")
        with Vault(args.db, password) as vault:
            del password
            with Server(args.socket, Service(vault, os.getuid())) as server:
                server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("Vault/service initialization failed", file=sys.stderr)
        return 1
    return 0
