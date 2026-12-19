"""Disposable Windows CI/VM only: real standard-user token and NTFS/pipe checks.

Creates two temporary local accounts using Win32 API, deletes in finally.
Client threads impersonate real OS logon tokens. This tests the kernel identity
boundary, not a fully isolated child process or a native Windows task launcher.
"""
import os
from pathlib import Path
import secrets
import tempfile
import threading
import uuid

import win32api
import win32con
import win32net
import win32security

from local_memory.vault import Vault
from local_memory.service import Service
from local_memory.windows_pipe import WindowsServer, request
from local_memory.windows_security import current_sid, sid_string, private_directory

def main():
    owner = current_sid()
    users, tokens, sids = [], [], []
    try:
        for i in range(2):
            name = "lm" + uuid.uuid4().hex[:12]
            password = "Aa1!" + secrets.token_urlsafe(24)
            win32net.NetUserAdd(None, 1, {
                "name": name, "password": password, "priv": 1,
                "flags": 0x0201, "comment": "Disposable secure memory CI identity",
            })
            users.append(name)
            token = win32security.LogonUser(name, ".", password,
                win32con.LOGON32_LOGON_INTERACTIVE, win32con.LOGON32_PROVIDER_DEFAULT)
            tokens.append(token)
            sids.append(sid_string(win32security.GetTokenInformation(token, win32security.TokenUser)[0]))
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "private"
            private_directory(directory)
            path = directory / "vault.db"
            with Vault(path, "synthetic-only-passphrase") as vault:
                service = Service(vault, owner)
                def put(scope, kind):
                    return service.execute(owner, {"action":"put","namespace":scope,
                        "kind":kind,"content":"synthetic canary"})["id"]
                allowed, denied, secret = put("alpha","fact"), put("beta","fact"), put("alpha","secret")
                lease = service.execute(owner, {"action":"grant","principal":sids[0],
                    "task":"probe","scopes":["alpha"],"actions":["read"],"ttl":120})["token"]
                name = uuid.uuid4().hex
                with WindowsServer(name, service, allowed_sids=sids) as server:
                    def call(index, payload):
                        results = []
                        def client():
                            try:
                                win32security.ImpersonateLoggedOnUser(tokens[index])
                                try:
                                    path.read_bytes()
                                except OSError:
                                    pass
                                else:
                                    raise AssertionError("Standard user can read vault file")
                                results.append(request(name, payload, owner_sid=owner))
                            except BaseException as exc:
                                results.append(exc)
                            finally:
                                win32security.RevertToSelf()
                        worker = threading.Thread(target=client)
                        worker.start()
                        server.handle_request()
                        worker.join(20)
                        assert not worker.is_alive() and len(results) == 1
                        if isinstance(results[0], BaseException):
                            raise results[0]
                        return results[0]
                    read = lambda id_: {"action":"read","id":id_,"token":lease}
                    assert call(0, read(allowed))["ok"]
                    assert not call(0, read(denied))["ok"]
                    assert not call(0, read(secret))["ok"]
                    assert not call(1, read(allowed))["ok"]
                    for action in ("list", "editor_info", "editor_list"):
                        assert not call(0, {"action":action,"principal":owner})["ok"]
                    service.execute(owner, {"action":"revoke_lease","target_token":lease})
                    assert not call(0, read(allowed))["ok"]
        print("Windows real-token probe passed: NTFS ACL, scope, secret denial, SID replay, spoofing and revocation")
    finally:
        for token in tokens:
            token.Close()
        for name in users:
            win32net.NetUserDel(None, name)

if __name__ == "__main__":
    main()
