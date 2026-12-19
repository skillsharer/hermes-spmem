"""Owner-only durable result delivery and terminal protocol tests."""
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from local_memory.hermes_result import ResultStream, run_and_deliver
from local_memory.service import Service
from local_memory.task_client import TaskClient
from local_memory.vault import Vault
from local_memory.platform_security import private_directory

CANARY = "synthetic private final reply\nUnicode: árvíztűrő 🔐"


def events(text=CANARY, code=0):
    return [{"type":"system","subtype":"init"},
            {"type":"tool_result","output":"synthetic discarded tool canary"},
            {"type":"text","text":"discarded delta"},
            {"type":"result","exit_code":code,"text":text}]


def emit(records, code=0):
    def driver(**kwargs):
        assert kwargs["output_format"] == "stream-json"
        for record in records:
            print(json.dumps(record))
        raise SystemExit(code)
    return driver


class ResultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        private_directory(self.root/"vault")
        self.vault = Vault(self.root/"vault"/"vault.db", "synthetic-result-passphrase")
        self.addCleanup(self.vault.close)
        self.clock = 10
        self.service = Service(self.vault, 1000, clock=lambda:self.clock)

    def owner(self, action, **args):
        return self.service.execute(1000, {"action":action, **args})

    def grant(self, uid=1001, actions=None, **kwargs):
        policy = {"uid":uid,"task":"synthetic","scopes":["alpha"],"actions":actions or ["read","search","propose","deliver"],"ttl":20,**kwargs}
        return self.owner("grant", **policy)

    def client(self, grant, uid=1001):
        def transport(req):
            try:
                return {"ok":True,"result":self.service.execute(uid, req)}
            except (ValueError, PermissionError):
                return {"ok":False}
        return TaskClient(transport, grant["token"], self.root)

    def test_delivery_exact_encrypted_and_owner_only(self):
        grant = self.grant(result_namespace="outbox")
        client = self.client(grant)
        id_ = grant["result_id"]
        pending = self.owner("inspect", id=id_)
        self.assertEqual(pending["status"],"pending")
        self.assertEqual(client.call("lease_status")["result_id"], id_)
        self.assertNotIn("outbox", client.call("lease_status")["scopes"])
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(run_and_deliver(emit(events()), client), {"id":id_,"status":"delivered"})
        self.assertEqual(stdout.getvalue(),"")
        receipt = self.owner("inspect",id=id_)
        self.assertEqual(receipt["content"],CANARY)
        self.assertEqual(receipt["namespace"],"outbox")
        self.assertEqual(receipt["authority"],"evidence")
        self.assertEqual(client.call("search",query="synthetic"),[])
        with self.assertRaises(RuntimeError):
            client.call("read",id=id_)
        for file in (self.root/"vault").iterdir():
            if file.is_file():
                self.assertNotIn(CANARY.encode(),file.read_bytes())
        for action,args in [("review",{"decision":"activate"}),("edit",{"content":"other"})]:
            with self.assertRaises(PermissionError):
                self.owner(action,id=id_,**args)
        # Exact acknowledgement retry permitted; changed content cannot overwrite.
        self.assertEqual(client.call("deliver",content=CANARY)["id"],id_)
        with self.assertRaises(RuntimeError):
            client.call("deliver",content="changed")
        self.assertEqual(self.owner("inspect",id=id_)["content"],CANARY)

    def test_invalid_grants_and_no_forged_result(self):
        for actions,kwargs in [(["deliver"],{}), (["read"],{"result_namespace":"outbox"}),
                                (["deliver"],{"result_namespace":"../bad"})]:
            with self.assertRaises(ValueError):
                self.grant(actions=actions,**kwargs)
        ordinary = self.client(self.grant(actions=["read","propose"]))
        for action,args in [("deliver",{"content":CANARY}),("propose",{"kind":"result","content":CANARY,"namespace":"alpha"})]:
            with self.assertRaises(RuntimeError):
                ordinary.call(action,**args)
        with self.assertRaises(ValueError):
            self.owner("put",kind="result",namespace="alpha",content=CANARY)

    def test_scope_and_peer_and_expiry(self):
        grant = self.grant(result_namespace="alpha")
        client = self.client(grant)
        for args in ({"namespace":"beta"},{"id":"a"*32},{"task":"forged"}):
            with self.assertRaises(RuntimeError):
                client.call("deliver",content=CANARY,**args)
        with self.assertRaises(RuntimeError):
            self.client(grant,1002).call("deliver",content=CANARY)
        self.clock += 20
        with self.assertRaises(RuntimeError):
            client.call("deliver",content=CANARY)
        self.assertEqual(self.owner("inspect",id=grant["result_id"])["status"],"pending")

    def test_restart_revocation_and_slot_identity(self):
        g1 = self.grant(result_namespace="alpha")
        c1 = self.client(g1)
        self.owner("revoke_lease",target_token=g1["token"])
        g2 = self.grant(result_namespace="alpha")
        c2 = self.client(g2)
        with self.assertRaises(RuntimeError):
            c1.call("deliver",content=CANARY)
        c2.call("deliver",content=CANARY)
        self.service = Service(self.vault,1000,clock=lambda:self.clock)
        self.assertEqual(self.owner("inspect",id=g1["result_id"])["status"],"pending")
        self.assertEqual(self.owner("inspect",id=g2["result_id"])["content"],CANARY)
        with self.assertRaises(RuntimeError):
            c2.call("deliver",content=CANARY)

    def test_failed_or_partial_driver_never_commits(self):
        client = self.client(self.grant(result_namespace="outbox"))
        for records,code in [(events(code=1),0),(events(),1),(events()[:-1],0),
                             (events()+[events()[-1]],0),(events(text=""),0),
                             (events(text="x"*64001),0),
                             (events()[:-1]+[{"type":"result","exit_code":0,"error":"fail","text":CANARY}],0)]:
            with self.subTest(code=code,length=len(records)),self.assertRaises(ValueError):
                run_and_deliver(emit(records,code),client)
        self.assertEqual(self.owner("inspect",id=client.call("lease_status")["result_id"])["status"],"pending")

    def test_ack_loss_fails_instead_of_claiming_success(self):
        client = Mock()
        client.call.side_effect = RuntimeError("no acknowledgement")
        with self.assertRaises(RuntimeError):
            run_and_deliver(emit(events()),client)

    def test_bounded_and_fragmented_stream(self):
        sink = ResultStream()
        text = "".join(json.dumps(x)+"\n" for x in events())
        for char in text:
            sink.write(char)
        self.assertEqual(sink.final(0),CANARY)
        for bad in (text+"noise\n",text[:-1], "x"*512001, text+"\n"):
            sink = ResultStream()
            sink.write(bad)
            with self.assertRaises(ValueError):
                sink.final(0)
        with patch("local_memory.hermes_result.MAX_STREAM",10):
            sink = ResultStream()
            sink.write(text)
            with self.assertRaises(ValueError):
                sink.final(0)

    def test_real_upstream_stream_emitter(self):
        try:
            from hermes_cli.stream_json import StreamJsonEmitter
        except ImportError:
            self.skipTest("Pinned upstream source not present")
        client = self.client(self.grant(result_namespace="outbox"))
        def driver(**kwargs):
            emitter = StreamJsonEmitter(model="synthetic",session_id="demo")
            emitter.on_text_delta("discarded")
            emitter.on_tool_progress("tool.completed",tool_name="secure_memory_read",result="discarded tool")
            raise SystemExit(emitter.emit_result({"final_response":CANARY},session_id="demo"))
        with redirect_stderr(io.StringIO()):
            receipt = run_and_deliver(driver,client)
        self.assertEqual(self.owner("inspect",id=receipt["id"])["content"],CANARY)
