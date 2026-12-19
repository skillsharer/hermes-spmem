"""POSIX local IPC. No HTTP, DNS or TCP."""
import json
import errno
import os
from pathlib import Path
import socket
import socketserver
import stat
import getpass
import argparse
import sys
import warnings

from .diagnostics import report
from .service import Service
from .peer import peer_uid, supported
from .vault import Vault
from .maintenance import backup, restore, import_document, vault_lock
from .platform_security import current_principal, privileged, private_directory

MAX_REQUEST = 512_000
MAX_RESPONSE = 16_000_000


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        try:
            uid = peer_uid(self.connection)
            line = self.rfile.readline(MAX_REQUEST + 1)
            if len(line) > MAX_REQUEST or not line.endswith(b"\n"):
                raise ValueError("Invalid request")
            result = self.server.service.execute(uid, json.loads(line))
            response = {"ok": True, "result": result}
        except (ValueError, PermissionError, OSError) as exc:
            report(self.server.verbose, exc)
            response = {"ok": False, "error": "request denied or invalid"}
        except Exception as exc:
            report(self.server.verbose, exc)
            response = {"ok": False, "error": "service failure"}
        try:
            self.wfile.write(json.dumps(response, ensure_ascii=False).encode() + b"\n")
        except OSError:
            pass


class Server(getattr(socketserver, "UnixStreamServer", socketserver.BaseServer)):
    def __init__(self, path: Path, service: Service, *, recover_stale=False, verbose=False):
        self.verbose = verbose
        if not supported():
            raise RuntimeError("Authenticated POSIX peer credentials required")
        self.path = Path(path).absolute()
        info = self.path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("Socket directory must be owned and not group/world writable")
        self.service = service
        if recover_stale and os.path.lexists(self.path):
            # Only the trusted owner with the vault lock held may opt in.
            original = self.path.lstat()
            if not stat.S_ISSOCK(original.st_mode) or original.st_uid != os.getuid():
                raise PermissionError("Existing path is not an owned socket")
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                probe.settimeout(1)
                try:
                    probe.connect(str(self.path))
                except OSError as exc:
                    if exc.errno != errno.ECONNREFUSED:
                        raise
                else:
                    raise RuntimeError("Socket is active")
            current = self.path.lstat()
            if (current.st_dev,current.st_ino) != (original.st_dev,original.st_ino):
                raise PermissionError("Socket changed")
            self.path.unlink()
        super().__init__(str(self.path), Handler)
        try:
            # Access is authorized by kernel UID + capability, not socket mode.
            self.path.chmod(0o666)
        except Exception:
            self.server_close()
            raise

    def handle_error(self, request, client_address):
        # The socketserver default prints raw tracebacks, including exception text.
        report(self.verbose, sys.exc_info()[1])

    def server_close(self):
        super().server_close()
        # Never unlink an existing socket if bind failed.
        if getattr(self, "_bound", False):
            self.path.unlink(missing_ok=True)

    def server_bind(self):
        super().server_bind()
        self._bound = True


def request(path, payload, *, expected_uid=None):
    if not supported():
        raise RuntimeError("POSIX local transport unavailable")
    data = json.dumps(payload, ensure_ascii=False).encode() + b"\n"
    if len(data) > MAX_REQUEST:
        raise ValueError("Request too large")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(10)
        conn.connect(str(path))
        if expected_uid is not None and (type(expected_uid) is not int or peer_uid(conn) != expected_uid):
            raise PermissionError("Unexpected local service identity")
        conn.sendall(data)
        with conn.makefile("rb") as stream:
            response = stream.readline(MAX_RESPONSE + 1)
    if len(response) > MAX_RESPONSE or not response.endswith(b"\n"):
        raise ValueError("Invalid response")
    return json.loads(response)


def prompt_password(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def main():
    parser = argparse.ArgumentParser(description="Experimental local secure memory")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--verbose", action="store_true",
                       help="Print redacted error categories and internal line numbers to service stderr")
    serve.add_argument("--db", type=Path, required=True)
    serve.add_argument("--socket", type=Path)
    serve.add_argument("--pipe")
    serve.add_argument("--allow-sid", action="append", default=[])
    serve.add_argument("--recover-stale-socket", action="store_true")
    serve.add_argument("--enable-credential-use", action="store_true", help="Opt in to fixed authenticated HTTPS operations")
    call = sub.add_parser("call")
    call.add_argument("--socket", type=Path)
    call.add_argument("--pipe")
    call.add_argument("--owner-sid")
    call.add_argument("--owner-uid", type=int)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--directory", type=Path, required=True)
    sub.add_parser("identity")
    for name in ("verify", "rotate", "import"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--db", type=Path, required=True)
        if name == "import":
            cmd.add_argument("--file", type=Path, required=True)
            cmd.add_argument("--namespace", required=True)
            cmd.add_argument("--kind", required=True)
    for name in ("backup", "restore"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--source", type=Path, required=True)
        cmd.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "identity":
        print(json.dumps({"principal": current_principal()}))
        return 0
    if args.command in {"serve", "call"}:
        if sys.platform == "win32":
            if not args.pipe or args.socket or (args.command == "serve" and args.recover_stale_socket) or (args.command == "call" and (not args.owner_sid or args.owner_uid is not None)):
                parser.error("Windows requires --pipe and call requires --owner-sid")
        elif not args.socket or args.pipe or (args.command == "serve" and args.allow_sid) or (args.command == "call" and args.owner_sid):
            parser.error("POSIX requires --socket; Windows pipe options are unsupported")
    if args.command == "call":
        try:
            payload = json.loads(sys.stdin.buffer.read(MAX_REQUEST + 1))
            if sys.platform == "win32":
                from .windows_pipe import request as pipe_request
                answer = pipe_request(args.pipe, payload, owner_sid=args.owner_sid)
            else:
                answer = request(args.socket, payload, expected_uid=args.owner_uid)
            print(json.dumps(answer, ensure_ascii=False))
            return 0 if answer["ok"] else 1
        except Exception:
            print("Local request failed", file=sys.stderr)
            return 1
    try:
        if privileged():
            raise PermissionError("Use a dedicated non-administrator identity")
        if args.command == "prepare":
            private_directory(args.directory)
            print(json.dumps({"ok": True}))
            return 0
        password = prompt_password("Vault passphrase: ")
        if args.command in {"backup", "restore"}:
            operation = backup if args.command == "backup" else restore
            result = operation(args.source, args.destination, password)
            print(json.dumps({"ok": True, **result}))
        else:
            with vault_lock(args.db), Vault(args.db, password, existing=args.command != "serve") as vault:
                del password
                if args.command == "serve":
                    from .credential_use import https_status
                    service = Service(vault, current_principal(),
                                      credential_transport=https_status if args.enable_credential_use else None)
                    if sys.platform == "win32":
                        from .windows_pipe import WindowsServer
                        server = WindowsServer(args.pipe, service, allowed_sids=args.allow_sid, verbose=args.verbose)
                    else:
                        server = Server(args.socket, service, recover_stale=args.recover_stale_socket, verbose=args.verbose)
                    with server:
                        server.serve_forever()
                elif args.command == "verify":
                    print(json.dumps({"ok": True, **vault.verify()}))
                elif args.command == "rotate":
                    new_password = prompt_password("New passphrase: ")
                    if new_password != prompt_password("Confirm new passphrase: "):
                        raise ValueError("Passphrases do not match")
                    vault.rotate(new_password)
                    del new_password
                    print(json.dumps({"ok": True, **vault.verify()}))
                else:
                    id_ = import_document(vault, args.file, args.namespace, args.kind)
                    print(json.dumps({"ok": True, "id": id_, "status": "proposed"}))
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        report(args.command == "serve" and args.verbose, exc)
        print("Vault operation failed (no existing destination overwritten)", file=sys.stderr)
        return 1
    return 0
