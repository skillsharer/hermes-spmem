"""Synthetic provider/service contract tests, independent of OS transport."""
import sys
import types
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import json
import os

# In the lightweight core test suite only, supply the minimum interface.
# The separate pinned-upstream probe imports the genuine abstract base class.
try:
    from agent.memory_provider import MemoryProvider
except ImportError:
    from abc import ABC, abstractmethod
    from collections import namedtuple
    module = types.ModuleType("agent.memory_provider")
    class MemoryProvider(ABC):
        @property
        @abstractmethod
        def name(self): ...
        @abstractmethod
        def is_available(self): ...
        @abstractmethod
        def initialize(self, session_id, **kwargs): ...
        @abstractmethod
        def get_tool_schemas(self): ...
    module.MemoryProvider = MemoryProvider
    module.RecallStatus = namedtuple("RecallStatus", "provider_label count")
    sys.modules["agent.memory_provider"] = module

from local_memory.hermes_provider import SecureMemoryProvider
from local_memory.hermes_check import validate_config
from local_memory.task_client import TaskClient, TaskUnavailable, _token_file
from local_memory.service import Service
from local_memory.vault import Vault
from local_memory.platform_security import private_directory


class ProviderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        private_directory(self.home / "vault")
        vault = Vault(self.home / "vault" / "data.db", "synthetic-only-passphrase")
        self.addCleanup(vault.close)
        self.clock = 10
        self.service = Service(vault, 1000, clock=lambda: self.clock)
        self.token = self.owner("grant", uid=1001, task="demo", scopes=["alpha"], actions=["read", "search", "propose"], ttl=20)["token"]
        self.visible = self.put("alpha", "skill", "matching useful skill")
        self.secret = self.put("alpha", "secret", "matching secret canary")
        self.hidden = self.put("beta", "fact", "matching hidden canary")
        self.client = TaskClient(self.transport, self.token, self.home, "alpha")
        self.provider = SecureMemoryProvider()
        self.addCleanup(self.provider.shutdown)

    def owner(self, action, **args):
        return self.service.execute(1000, {"action": action, **args})

    def put(self, scope, kind, content):
        return self.owner("put", namespace=scope, kind=kind, content=content)["id"]

    def transport(self, request):
        try:
            return {"ok": True, "result": self.service.execute(1001, request)}
        except (ValueError, PermissionError):
            return {"ok": False}

    def start(self, **kwargs):
        options = {"hermes_home": str(self.home), "agent_context": "primary", **kwargs}
        with patch.object(TaskClient, "from_env", return_value=self.client):
            self.provider.initialize("session", **options)

    def tool(self, name, args, **kwargs):
        return json.loads(self.provider.handle_tool_call("secure_memory_" + name, args,
            **{"hermes_home": str(self.home), **kwargs}))

    def test_scoped_recall_and_tools(self):
        # Hermes registers dispatch names before initialize().
        self.assertEqual(len(self.provider.get_tool_schemas()), 4)
        self.assertFalse(self.tool("read", {"id": self.visible})["ok"])
        self.start()
        self.assertEqual(len(self.provider.get_tool_schemas()), 3)
        output = self.provider.prefetch("matching", session_id="session")
        self.assertIn("useful skill", output)
        self.assertNotIn("canary", output)
        self.assertEqual(self.provider.recall_status().count, 1)
        self.assertTrue(self.tool("read", {"id": self.visible})["ok"])
        for id_ in (self.secret, self.hidden):
            self.assertFalse(self.tool("read", {"id": id_})["ok"])
        self.assertFalse(self.tool("search", {"query": "matching", "namespace": "beta"})["ok"])
        self.assertFalse(self.tool("read", {"id": self.visible}, hermes_home=str(self.home/"other"))["ok"])
        self.assertNotIn(self.token, output)

    def test_proposal_review_and_default_no_capture(self):
        self.start()
        result = self.tool("propose", {"kind": "fact", "content": "novel proposal"})
        id_ = result["result"]["id"]
        self.assertFalse(self.tool("read", {"id": id_})["ok"])
        self.owner("review", id=id_, decision="activate")
        self.assertTrue(self.tool("read", {"id": id_})["ok"])
        self.assertFalse(self.tool("propose", {"kind": "fact", "content": "bad", "namespace": "beta"})["ok"])
        self.assertFalse(self.tool("propose", {"kind": "secret", "content": "bad"})["ok"])
        self.provider.sync_turn("turn", "response", session_id="session")
        items = [r for _, r in self.service.vault.objects() if r["type"] == "record"]
        self.assertEqual(len(items), 4)

    def test_capture_is_inactive_evidence_without_message_list(self):
        self.client.capture = True
        self.start()
        self.provider.sync_turn("turn", "response", session_id="session", messages=[{"content": "RAW CANARY"}])
        evidence = [r for _, r in self.service.vault.objects() if r.get("kind") == "evidence"]
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["status"], "proposed")
        self.assertNotIn("RAW CANARY", evidence[0]["content"])

    def test_read_only_schema_and_no_rebinding(self):
        self.owner("revoke_lease", target_token=self.token)
        self.client._token = self.owner("grant", uid=1001, task="demo", scopes=["alpha"], actions=["read"], ttl=20)["token"]
        self.client.write_namespace = None
        self.start()
        self.assertEqual([s["name"] for s in self.provider.get_tool_schemas()], ["secure_memory_read"])
        self.assertFalse(self.tool("search", {"query": "matching"})["ok"])
        self.start()
        self.assertEqual(self.provider.get_tool_schemas(), [])

    def test_revoked_and_expired_lease(self):
        self.start()
        self.clock += 20
        self.assertEqual(self.provider.prefetch("matching", session_id="session"), "")
        self.assertIsNone(self.provider.recall_status())
        self.assertFalse(self.tool("read", {"id": self.visible})["ok"])
        with self.assertRaises(TaskUnavailable):
            self.client.check()

    def test_outage_and_session_switch(self):
        self.start()
        self.assertEqual(self.provider.prefetch("matching", session_id="different"), "")
        with patch.object(self.client, "_transport", side_effect=OSError("sensitive exception")):
            self.assertEqual(self.provider.prefetch("matching", session_id="session"), "")
            self.assertNotIn("sensitive exception", str(self.tool("read", {"id": self.visible})))
        self.provider.on_session_switch("new")
        self.assertEqual(self.provider.get_tool_schemas(), [])
        self.assertFalse(self.tool("read", {"id": self.visible})["ok"])

    def test_wrong_profile_and_resumed(self):
        self.start(hermes_home=str(self.home/"other"))
        self.assertEqual(self.provider.get_tool_schemas(), [])
        self.assertIsNone(self.provider.recall_status())

    def test_revocation_and_unauthenticated_status(self):
        self.assertEqual(self.client.check(), {"read", "search", "propose"})
        for uid, token in [(1002, self.token), (1001, "wrong")]:
            with self.assertRaises(PermissionError):
                self.service.execute(uid, {"action": "lease_status", "token": token})
        self.owner("revoke_lease", target_token=self.token)
        with self.assertRaises(TaskUnavailable):
            self.client.check()

    @unittest.skipIf(os.name == "nt", "POSIX token permissions")
    def test_token_file_permissions(self):
        path = self.home/"token"
        path.write_text(self.token)
        path.chmod(0o600)
        env = {"LOCAL_MEMORY_TOKEN_FILE": str(path)}
        self.assertEqual(_token_file(env), self.token)
        path.chmod(0o644)
        with self.assertRaises(PermissionError):
            _token_file(env)
        path.chmod(0o600)
        symlink = self.home/"link"
        symlink.symlink_to(path)
        with self.assertRaises(OSError):
            _token_file({"LOCAL_MEMORY_TOKEN_FILE": str(symlink)})

    def test_explicit_config_required(self):
        cfg = {"memory": {"provider": "secure_memory", "memory_enabled": False,
                          "user_profile_enabled": False, "prefetch_spill_enabled": False},
               "agent": {"disabled_toolsets": ["session_search"]}}
        validate_config(cfg)
        cfg["memory"]["memory_enabled"] = True
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_explicit_credential_tool(self):
        from unittest.mock import Mock
        self.service.credential_transport = Mock(return_value="accepted")
        self.owner("revoke_lease",target_token=self.token)
        secret = self.put("private","secret","synthetic_token")
        op = self.owner("register_credential_operation", namespace="private", secret_id=secret,
                        url="https://example.invalid/status")["id"]
        self.client._token = self.owner("grant",uid=1001,task="check",scopes=["alpha"],
            actions=["use_credential"],credential_operation_id=op)["token"]
        self.client.write_namespace = None
        self.start()
        self.assertEqual([x["name"] for x in self.provider.get_tool_schemas()],["secure_memory_use_credential"])
        self.assertFalse(self.tool("use_credential", {"url":"https://other.invalid/"})["ok"])
        self.assertEqual(self.tool("use_credential",{}),{"ok":True,"result":{"status":"accepted"}})
        self.assertFalse(self.tool("use_credential",{})["ok"])
        self.service.credential_transport.assert_called_once()

class DesktopTests(unittest.TestCase):
    setUp = ProviderTests.setUp
    owner = ProviderTests.owner
    transport = ProviderTests.transport
    put = ProviderTests.put
    start = ProviderTests.start

    def status(self, home=None, native=False):
        from local_memory.hermes_runtime import config_for
        config = config_for("test", 8000, [])
        config["memory"]["memory_enabled"] = native
        modules = {"hermes_constants": types.SimpleNamespace(get_hermes_home=lambda: home or self.home),
                   "hermes_cli.config": types.SimpleNamespace(load_config=lambda: config)}
        with patch.dict(sys.modules, modules), patch.object(self.provider, "_new_client",
                side_effect=lambda: TaskClient(self.transport, self.token, self.home)):
            return self.provider.connection_status()

    def test_scoped_discovery(self):
        self.assertEqual(self.status(), {"state":"ready", "actions":["read","search"], "remaining_seconds":20})
        self.assertEqual(self.status(self.home / "other")["state"], "unavailable")
        self.assertEqual(self.status(native=True)["state"], "unavailable")
        self.assertEqual(self.status()["state"], "ready")
        self.clock += 20
        self.assertEqual(self.status(), {"state":"unavailable", "actions":[], "remaining_seconds":0})

    def test_profile_change_releases_even_copied_lease(self):
        self.start()
        self.client.bound_profile = True
        with patch.dict(sys.modules, {"hermes_constants": types.SimpleNamespace(
                get_hermes_home=lambda: self.home / "other")}):
            self.assertEqual(self.provider.prefetch("matching", session_id="session"), "")
        self.assertEqual(self.status()["state"], "unavailable")
        self.assertNotIn(self.token, self.service.leases)

    def test_release_is_identity_bound(self):
        req = {"action":"release_lease","token":self.token}
        with self.assertRaises(PermissionError):
            self.service.execute(1002, req)
        with self.assertRaises(ValueError):
            self.service.execute(1001, dict(req, target_token=self.token))
        self.start()
        self.provider.on_session_switch("new")
        with self.assertRaises(PermissionError):
            self.service.execute(1001, dict(req, action="lease_status"))

    def test_expired_schemas_disappear(self):
        self.start()
        self.clock += 21
        self.assertEqual(self.provider.get_tool_schemas(), [])

    def test_release_outage_closes_locally(self):
        self.start()
        with patch.object(self.client, "_transport", side_effect=OSError("private")):
            self.provider.on_session_switch("new")
        self.assertEqual(self.provider.get_tool_schemas(), [])
        self.assertIn(self.token, self.service.leases)
        self.clock += 20
        self.assertEqual(self.status()["state"], "unavailable")

    def test_last_fraction_of_lease(self):
        self.clock += 19.5
        self.assertEqual(self.status()["remaining_seconds"], 1)
        self.clock += 0.5
        self.assertEqual(self.status()["state"], "unavailable")
