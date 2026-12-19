"""Actual optional container integration probe. Disposable local Docker only.

Uses synthetic service credentials, two test volumes, no host bind mounts.
"""
import argparse
import json
import time
import uuid
from local_memory.container_backend import Backend, service_args
from local_memory.container_worker import OWNER_UID

FIXTURE = """
from pathlib import Path
from local_memory.vault import Vault
from local_memory.ipc import Server
from local_memory.service import Service
from local_memory.maintenance import vault_lock
p=Path('/vault/vault.db')
with vault_lock(p), Vault(p,'synthetic-only-container-test') as vault:
    with Server(Path('/run/local-memory/vault.sock'),Service(vault,61000)) as server:
        server.serve_forever()
"""

PROBE = """
import os,sys,socket
from pathlib import Path
from local_memory.ipc import request
assert os.getuid()==61001 and os.geteuid()==61001
status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
assert int(status['CapEff'].strip(),16)==0 and status['NoNewPrivs'].strip()=='1'
assert not Path('/vault/vault.db').exists()
assert not Path('/var/run/docker.sock').exists()
assert set(os.listdir('/sys/class/net'))=={'lo'}
with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as conn:
    conn.settimeout(.3)
    try: conn.connect(('192.0.2.1',9))
    except OSError: pass
    else: raise AssertionError('unexpected network route')
try: Path('/etc/probe').write_text('must fail')
except OSError: pass
else: raise AssertionError('root writable')
from local_memory.hermes_runtime import verify_boundary, prepare_profile, config_for
import sqlite3
verify_boundary()
profile=prepare_profile(Path('/work'),config_for('local-model',8000,[]))
with sqlite3.connect(profile/'state.db') as db:
    db.execute('create table messages(content text)')
    db.execute('insert into messages values (?)',('synthetic native session canary',))
(profile/'SOUL.md').write_text('synthetic native soul canary')
(profile/'logs').mkdir()
(profile/'logs'/'agent.log').write_text('synthetic native log canary')
Path('/var/tmp/task-canary').write_text('synthetic temp canary')
Path('/work/probe').write_text('ephemeral')
token=Path(os.environ['LOCAL_MEMORY_TOKEN_FILE']).read_text()
def read(id):
    return request(os.environ['LOCAL_MEMORY_SOCKET'],{'action':'read','token':token,'id':id},expected_uid=int(os.environ['LOCAL_MEMORY_OWNER_UID']))
assert read(sys.argv[1])['ok']
assert not read(sys.argv[2])['ok']
assert not read(sys.argv[3])['ok']
"""

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--image",required=True)
    parser.add_argument("--endpoint",default="unix:///var/run/docker.sock")
    args=parser.parse_args()
    workspace="lmprobe-"+uuid.uuid4().hex[:12]
    backend=Backend(args.endpoint,workspace,args.image)
    try:
        backend.prepare()
        launch=service_args(workspace,args.image,interactive=False)
        # Same service container restrictions; synthetic passphrase fixture only.
        backend.call(launch[:launch.index(args.image)+1]+["-I","-c",FIXTURE])
        for _ in range(60):
            try:
                backend.verify_service()
                backend.owner_request({"action":"list"})
                break
            except Exception:
                time.sleep(.5)
        else:
            raise RuntimeError("Probe service failed to start")
        def put(scope,kind):
            return backend.owner_request({"action":"put","namespace":scope,"kind":kind,
                                           "content":"synthetic canary"})["id"]
        ids=[put("alpha","fact"),put("beta","fact"),put("alpha","secret")]
        rc=backend.run(uid=61001,task="probe",scopes=["alpha"],actions=["read"],ttl=30,
                       command=["/usr/local/bin/python","-I","-c",PROBE,*ids])
        assert rc==0,f"Isolated probe failed (exit {rc})"
        receipts=[]
        delivery_code = """import os
from pathlib import Path
from local_memory.ipc import request
p=dict(action='deliver',token=Path(os.environ['LOCAL_MEMORY_TOKEN_FILE']).read_text(),content='synthetic output canary')
r=request(os.environ['LOCAL_MEMORY_SOCKET'],p,expected_uid=int(os.environ['LOCAL_MEMORY_OWNER_UID']))
assert r['ok'] and r['result']['status']=='delivered'
p=dict(action='read',token=p['token'],id=r['result']['id'])
assert not request(os.environ['LOCAL_MEMORY_SOCKET'],p,expected_uid=int(os.environ['LOCAL_MEMORY_OWNER_UID']))['ok']
"""
        rc=backend.run(uid=61001,task="delivery",scopes=["alpha"],actions=["read","deliver"],ttl=30,
                       result_namespace="outbox",on_result=receipts.append,
                       command=["/usr/local/bin/python","-I","-c",delivery_code])
        assert rc==0 and len(receipts)==1,"Result delivery failed"
        receipt=backend.owner_request({"action":"inspect","id":receipts[0]})
        assert receipt["status"]=="delivered" and receipt["content"]=="synthetic output canary"
        rc=backend.run(uid=61001,task="fresh-profile",scopes=["alpha"],actions=["read"],ttl=30,
                       command=["/usr/local/bin/python","-I","-c",
                           "from pathlib import Path; assert not Path('/work/profile-home').exists(); assert not Path('/var/tmp/task-canary').exists()"])
        assert rc==0,f"Native profile cleanup failed (exit {rc})"
        rc=backend.run(uid=61001,task="deadline",scopes=["alpha"],actions=["read"],ttl=3,
                       command=["/usr/local/bin/python","-I","-c","import time; time.sleep(60)"])
        assert rc==124,f"Watchdog failed (exit {rc})"
        assert not backend.call(["ps","-a","--filter",f"label=org.local-memory.workspace={workspace}",
                                 "--filter","label=org.local-memory.role=task","--format","{{.ID}}"]).stdout.strip()
        grant=backend.owner_request({"action":"grant","principal":61001,"task":"reuse",
                                     "scopes":["alpha"],"actions":["read"],"ttl":10})
        assert backend.owner_request({"action":"revoke_lease","target_token":grant["token"]})["revoked"]
        print("Container probe passed: scoped access, no vault mount, no external route, no capabilities, TTL and cleanup")
    finally:
        backend.call(["rm","-f",workspace+"-service",workspace+"-init"],check=False)
        # Only synthetic uniquely named test volumes are removed by this probe.
        for role in ("ipc","vault"):
            backend.call(["volume","rm",workspace+"-"+role],check=False)

if __name__=="__main__":
    main()
