"""Privileged integration check: run only in a disposable POSIX CI/VM.

Uses three real kernel UIDs, not claims in JSON. No user/account creation.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

OWNER, AGENT, OTHER = 62001, 62002, 62003
PASSWORD = "synthetic-only-integration-passphrase"
SERVER = """
import sys
from pathlib import Path
from local_memory.vault import Vault
from local_memory.ipc import Server
from local_memory.service import Service
import os
with Vault(Path(sys.argv[1]), sys.stdin.readline().rstrip()) as vault:
    with Server(Path(sys.argv[2]), Service(vault, os.getuid())) as server:
        server.serve_forever()
"""
CLIENT = """
import json,sys
from local_memory.ipc import request
from pathlib import Path
try:
    Path(sys.argv[2]).read_bytes()
    direct = True
except OSError:
    direct = False
print(json.dumps({"direct":direct,"response":request(sys.argv[1], json.load(sys.stdin), expected_uid=62001)}))
"""

EDITOR = """
import sys
from local_memory.owner import LiveOwnerSession, owner_transport
session = LiveOwnerSession(sys.argv[1], owner_transport(sys.argv[2]))
session.unlock(sys.stdin.readline().rstrip())
assert len(session.records()) == 2
assert session.inspect(sys.argv[3])["content"] == "allowed canary"
print(session.save(sys.argv[3], "edited canary")["id"])
session.lock()
"""

def main():
    if os.geteuid() != 0:
        raise SystemExit("Run in disposable CI as root")
    with tempfile.TemporaryDirectory(dir="/tmp") as temp:
        root = Path(temp)
        root.chmod(0o711)
        private, runtime = root / "private", root / "runtime"
        for path, mode in ((private, 0o700), (runtime, 0o711)):
            path.mkdir(mode=mode)
            os.chown(path, OWNER, OWNER)
        db, sock = private / "vault.db", runtime / "vault.sock"
        server = subprocess.Popen([sys.executable, "-c", SERVER, str(db), str(sock)],
                                  user=OWNER,group=OWNER,extra_groups=[],stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
        try:
            server.stdin.write(PASSWORD+"\n")
            server.stdin.close()
            for _ in range(100):
                if sock.exists():
                    break
                if server.poll() is not None:
                    raise RuntimeError("Service process failed")
                time.sleep(.05)
            else:
                raise RuntimeError("No socket")
            def call(uid, **payload):
                result = subprocess.run([sys.executable,"-c",CLIENT,str(sock),str(db)],
                                        user=uid,group=uid,extra_groups=[],input=json.dumps(payload),
                                        text=True,capture_output=True,check=True,timeout=10)
                data = json.loads(result.stdout)
                if uid != OWNER:
                    assert not data["direct"], "Vault directly readable"
                return data["response"]
            if sys.platform.startswith("linux"):
                from types import SimpleNamespace
                from local_memory.launcher import _owner_request
                identity = SimpleNamespace(pw_uid=OWNER, pw_gid=OWNER)
                grant = _owner_request(sock, identity, dict(action="grant", uid=AGENT, task="probe",
                                                            scopes=["alpha"], actions=["read"], ttl=60))
                assert _owner_request(sock, identity, dict(action="revoke_lease", target_token=grant["token"]))["revoked"]
            allowed = call(OWNER,action="put",namespace="alpha",kind="fact",content="allowed canary")["result"]["id"]
            denied = call(OWNER,action="put",namespace="beta",kind="fact",content="denied canary")["result"]["id"]
            secret = call(OWNER,action="put",namespace="alpha",kind="secret",content="secret canary")["result"]["id"]
            token = call(OWNER,action="grant",uid=AGENT,task="probe",scopes=["alpha"],actions=["read","search"],ttl=60)["result"]["token"]
            assert call(AGENT,action="read",id=allowed,token=token)["ok"]
            assert not call(AGENT,action="read",id=denied,token=token)["ok"]
            assert not call(AGENT,action="read",id=secret,token=token)["ok"]
            assert not call(OTHER,action="read",id=allowed,token=token)["ok"]
            assert not call(AGENT,action="list",uid=OWNER)["ok"]
            assert not call(OWNER,action="grant",uid=AGENT,task="concurrent",scopes=["beta"],actions=["read"],ttl=60)["ok"]
            for action in ("editor_info", "editor_list"):
                assert not call(AGENT,action=action,uid=OWNER)["ok"]
            updated = subprocess.run([sys.executable, "-c", EDITOR, str(db), str(sock), str(allowed)],
                                     user=OWNER, group=OWNER, extra_groups=[], input=PASSWORD+"\n",
                                     text=True, capture_output=True, check=True, timeout=20).stdout.strip()
            assert not call(AGENT,action="read",id=allowed,token=token)["ok"]
            assert call(AGENT,action="read",id=updated,token=token)["result"]["content"] == "edited canary"
            assert call(OWNER,action="revoke_lease",target_token=token)["ok"]
            assert not call(AGENT,action="read",id=updated,token=token)["ok"]
            assert not call(AGENT,action="read",id=allowed,token=token)["ok"]
            print("Real UID probe passed: direct file access, role spoofing, cross-scope, secret, token replay, concurrency and revocation")
        finally:
            server.terminate()
            server.wait(timeout=10)

if __name__ == "__main__":
    main()
