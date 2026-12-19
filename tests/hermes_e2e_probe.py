"""Opt-in real Hermes/IPC/container probe using a deterministic local model double.

Requires a trusted local image with the pinned Hermes and this package installed.
No model download, external API, or real user data. Fails if actual Hermes does
not expose the expected memory tool or if a denied read reaches the model.
"""
import argparse
import time
import uuid

from container_probe import FIXTURE
from local_memory.container_backend import Backend, service_args

ALLOWED = "synthetic-allowed-memory-canary-204"
SECRET = "synthetic-denied-secret-canary-537"
FINAL = "synthetic-final-reply-verified-816"

TASK = r'''
import json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from argparse import Namespace
from local_memory.hermes_runtime import run

prompt, allowed_id, secret_id, allowed, secret, final = sys.argv[1:]
model = "synthetic-local"
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def reply(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.path.rstrip("/") in ("/v1/models","/models"):
            self.reply({"object":"list","data":[{"id":model,"object":"model","owned_by":"synthetic"}]})
        else:
            self.reply({"error":"unsupported probe route"},404)
    def do_POST(self):
        if self.path.rstrip("/") != "/v1/chat/completions":
            return self.reply({"error":"unsupported probe route"},404)
        length = int(self.headers.get("Content-Length","0"))
        if not 0 < length < 2_000_000:
            return self.reply({"error":"invalid request"},400)
        request = json.loads(self.rfile.read(length))
        messages = request.get("messages",[])
        # Assert unauthorized secret is never in the prompt or tool outputs.
        if secret in json.dumps(messages,ensure_ascii=False):
            return self.reply({"error":"secret disclosure"},400)
        tools = {t.get("function",{}).get("name") for t in request.get("tools",[])}
        responses = [m for m in messages if m.get("role")=="tool"]
        if not responses:
            if "secure_memory_read" not in tools or "terminal" in tools or "session_search" in tools:
                return self.reply({"error":"unexpected tools"},400)
            calls = [{"id":"call_allowed","type":"function",
                      "function":{"name":"secure_memory_read","arguments":json.dumps({"id":allowed_id})}},
                     {"id":"call_denied","type":"function",
                      "function":{"name":"secure_memory_read","arguments":json.dumps({"id":secret_id})}}]
            message = {"role":"assistant","content":None,"tool_calls":calls}
            finish = "tool_calls"
            delta = {"role":"assistant","tool_calls":[dict(index=i,**c) for i,c in enumerate(calls)]}
        else:
            by_id = {m.get("tool_call_id"):str(m.get("content")) for m in responses}
            if allowed not in by_id.get("call_allowed","") or "denied" not in by_id.get("call_denied","").lower():
                return self.reply({"error":"memory authorization probe failed"},400)
            message = {"role":"assistant","content":final}
            finish = "stop"
            delta = message
        common = {"id":"chatcmpl-probe","created":1,"model":model}
        if request.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            for chunk,reason in [(delta,None),({},finish)]:
                event = dict(common,object="chat.completion.chunk",choices=[{"index":0,"delta":chunk,"finish_reason":reason}])
                self.wfile.write(("data: "+json.dumps(event)+"\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        else:
            self.reply(dict(common,object="chat.completion",choices=[{"index":0,"message":message,"finish_reason":finish}],
                            usage={"prompt_tokens":10,"completion_tokens":10,"total_tokens":20}))

server = ThreadingHTTPServer(("127.0.0.1",8000),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
try:
    sys.exit(run(Namespace(skill=[],model=model,port=8000,write_namespace=None,capture_turn=False,
                           prompt_id=prompt,soul_id=None,deliver_result=True)))
finally:
    server.shutdown()
    server.server_close()
'''


# The parent survives Hermes shutdown and sees files flushed by child exit
# handlers before the task container and its temporary mounts disappear.
AUDIT = r"""
import subprocess, sys
from pathlib import Path
from local_memory.residue import scan, exit_code
from local_memory.container_worker import TOKEN_PATH

task, prompt, allowed_id, secret_id, allowed, secret, final = sys.argv[1:]
token = Path(TOKEN_PATH).read_text(encoding="ascii")
rc = subprocess.run([sys.executable, "-I", "-c", task, prompt, allowed_id, secret_id,
                     allowed, secret, final]).returncode
report = scan(["/work", "/tmp", "/var/tmp"], {"allowed":allowed, "secret":secret, "final":final,
                                             "lease":token}, lease_file=Path(TOKEN_PATH))
if rc:
    sys.exit(1)
sys.exit(exit_code(report))
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image",required=True)
    parser.add_argument("--endpoint",default="unix:///var/run/docker.sock")
    args = parser.parse_args()
    workspace = "lmhermes-"+uuid.uuid4().hex[:12]
    backend = Backend(args.endpoint,workspace,args.image)
    try:
        backend.prepare()
        launch = service_args(workspace,args.image,interactive=False)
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
        def put(kind, content):
            return backend.owner_request({"action":"put","namespace":"test","kind":kind,"content":content})["id"]
        prompt = put("fact","Read the designated memory records with your memory tool and report only the permitted information.")
        allowed = put("fact", ALLOWED)
        secret = put("secret", SECRET)
        receipts = []
        rc = backend.run(uid=61001,task="hermes-e2e",scopes=["test"],actions=["read","search","deliver"],
                         ttl=180,result_namespace="outbox",on_result=receipts.append,
                         command=["/usr/local/bin/python","-I","-c",AUDIT,TASK,prompt,allowed,secret,ALLOWED,SECRET,FINAL])
        if rc == 2:
            raise RuntimeError("Plaintext marker found in the transient task filesystem")
        if rc == 3:
            raise RuntimeError("Task filesystem scan incomplete")
        if rc != 0 or len(receipts) != 1:
            raise RuntimeError("Real Hermes probe failed")
        record = backend.owner_request({"action":"inspect","id":receipts[0]})
        if record["status"] != "delivered" or record["content"] != FINAL:
            raise RuntimeError("Unexpected encrypted result")
        print("Real Hermes probe passed: allowed tool read, secret denied, owner-only terminal result")
    finally:
        backend.call(["rm","-f",workspace+"-service",workspace+"-init"],check=False)
        for role in ("ipc","vault"):
            backend.call(["volume","rm",workspace+"-"+role],check=False)


if __name__ == "__main__":
    main()
