import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

# Tests without Hermes use a minimal ABC double. A real upstream ABC can be
# placed on PYTHONPATH to exercise the exact production import contract.
try:
    import agent.memory_provider
except ModuleNotFoundError:
    from abc import ABC, abstractmethod
    class MemoryProvider(ABC):
        @property
        @abstractmethod
        def name(self): ...
        @abstractmethod
        def initialize(self, session_id, **kwargs): ...
        @abstractmethod
        def is_available(self): ...
        @abstractmethod
        def get_tool_schemas(self): ...
    agent = types.ModuleType("agent")
    agent.__path__ = []
    module = types.ModuleType("agent.memory_provider")
    module.MemoryProvider = MemoryProvider
    sys.modules["agent"] = agent
    sys.modules["agent.memory_provider"] = module

from hermes_spmem.config import Settings, loopback_url
from hermes_spmem.privacy import acceptable
from hermes_spmem.provider import SPMemProvider
from hermes_spmem.bridge import BackendError, invoke

# A synthetic upstream module runs in a real subprocess. It asserts the
# arguments expected by SP-Mem, returns deliberately mixed-scope results.
FAKE_BACKEND = '''
class Connection:
    def close(self): pass
class DB:
    connection = Connection()
class Memory:
    db = DB()
    @classmethod
    def from_config(cls, config):
        assert config["history_db_path"] == ":memory:"
        assert "graph_store" not in config
        assert config["llm"]["config"]["api_key"] == "local-placeholder"
        assert "generalizable" in config["custom_fact_extraction_prompt"]
        return cls()
    def add(self, messages, *, user_id, infer):
        assert infer is True and len(messages) == 2 and len(user_id) == 32
    def search(self, query, *, user_id, limit, rerank):
        assert not rerank
        return {"results": [{"memory": "Use bounded retries", "user_id": user_id,
            "metadata": {"raw_value": "PRIVATE_CANARY"}},
            {"memory": "OTHER_PROFILE", "user_id": "other"},
            {"memory": "UNSCOPED"}]}
'''


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.source = self.home / "upstream"
        mod = self.source / "spmem_memory"
        mod.mkdir(parents=True)
        (mod / "__init__.py").write_text(FAKE_BACKEND)
        self.cfg = {"enabled": True, "python": sys.executable, "source": str(self.source),
                    "chat_url": "http://127.0.0.1:11434/v1", "chat_model": "test-chat",
                    "embedding_url": "http://127.0.0.1:11434/v1", "embedding_model": "test-embed",
                    "embedding_dims": 8, "qdrant_url": "http://127.0.0.1:6333"}
        self.write_config()

    def write_config(self):
        (self.home / "spmem.json").write_text(json.dumps(self.cfg))

    def provider(self, **kw):
        p = SPMemProvider()
        p.initialize("session", **({"hermes_home": str(self.home), "platform": "cli"} | kw))
        self.addCleanup(p.shutdown)
        return p

    def test_exact_provider_contract(self):
        p = self.provider()
        self.assertEqual(p.name, "spmem")
        self.assertEqual(p.get_tool_schemas(), [])
        self.assertIsNotNone(p.settings)

    def test_scope_and_recall_subprocess(self):
        p = self.provider()
        second = self.provider()
        self.assertEqual(p.scope, second.scope)
        other = self.home / "other"
        other.mkdir()
        (other / "spmem.json").write_text(json.dumps(self.cfg))
        self.assertNotEqual(p.scope, self.provider(hermes_home=str(other)).scope)
        result = p.prefetch("retry behavior")
        self.assertIn("Use bounded retries", result)
        for forbidden in ("PRIVATE_CANARY", "OTHER_PROFILE", "UNSCOPED"):
            self.assertNotIn(forbidden, result)
        invoke(p.settings, "add", p.scope, [{"role": "user", "content": "Retry?"},
                                             {"role": "assistant", "content": "Use backoff"}])

    def test_reject_remote_configs(self):
        for url in ("https://example.com:443/v1", "http://localhost:80", "http://127.0.0.1:80@evil.test:80", "http://127.0.0.1:80/x?secret=x"):
            with self.assertRaises(ValueError):
                loopback_url(url)
        self.cfg["chat_url"] = "https://example.com:443/v1"
        self.write_config()
        self.assertIsNone(self.provider().settings)

    def test_explicit_opt_in_and_non_cli(self):
        self.assertIsNone(self.provider(platform="telegram").settings)
        self.assertIsNone(self.provider(agent_context="subagent").settings)
        self.cfg["enabled"] = False
        self.write_config()
        self.assertIsNone(self.provider().settings)

    def test_screen_known_credentials(self):
        for value in ("password: secret-canary", "Bearer abcdefgh1234", "test@example.org", "sk-abcdef1234567890", "-----BEGIN PRIVATE KEY-----"):
            self.assertFalse(acceptable(value, 500))
        self.assertTrue(acceptable("Use exponential backoff", 500))
        p = self.provider()
        with patch("hermes_spmem.provider.invoke") as mock:
            self.assertEqual(p.prefetch("token: secret-canary"), "")
            p.sync_turn("password: secret-canary", "OK")
            mock.assert_not_called()
            self.assertTrue(p._queue.empty())

    def test_nonblocking_write_and_no_history_forwarded(self):
        p = self.provider()
        called = threading.Event()
        with patch("hermes_spmem.provider.invoke", side_effect=lambda *a: called.set()) as mock:
            p.sync_turn("How to retry?", "Use backoff", messages=[{"role": "tool", "content": "RAW_HISTORY"}])
            self.assertTrue(called.wait(3))
            self.assertNotIn("RAW_HISTORY", str(mock.call_args))
            self.assertEqual(mock.call_args.args[1], "add")

    def test_error_no_recall(self):
        p = self.provider()
        with patch("hermes_spmem.provider.invoke", side_effect=BackendError("SYNTHETIC_SECRET")):
            with self.assertLogs("hermes_spmem.provider", "WARNING") as logs:
                self.assertEqual(p.prefetch("retry"), "")
            self.assertNotIn("SYNTHETIC_SECRET", str(logs.output))
        with patch("hermes_spmem.provider.invoke", return_value=["password: test", "valid lesson"]):
            self.assertIn("valid lesson", p.prefetch("retry"))
            self.assertNotIn("password", p.prefetch("retry"))


if __name__ == "__main__":
    unittest.main()
