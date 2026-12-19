"""Standalone gateway plugin contract without importing the Desktop app."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

source = Path(__file__).resolve().parents[1] / "integrations/secure-memory-status/__init__.py"
spec = importlib.util.spec_from_file_location("status_plugin", source)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class PluginTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"LOCAL_MEMORY_DESKTOP_STATUS": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.raw = dict(state="ready", remaining_seconds=30, actions=["search", "read"],
                        token="private", scopes=["hidden"], path="/private")
        mock = patch.object(plugin, "_snapshot", return_value=self.raw)
        self.snapshot = mock.start()
        self.addCleanup(mock.stop)

    def test_only_status_registered_and_sanitized(self):
        handlers = {}
        class Context:
            def register_rpc(self, name, fn):
                handlers[name] = fn
        plugin.register(Context())
        self.assertEqual(list(handlers), ["status"])
        self.assertEqual(handlers["status"]({}, session_id=None),
                         {"state":"ready", "actions":["read", "search"], "remaining_seconds":30})

    def test_no_caller_selected_data_or_implicit_opt_in(self):
        for args in ({"profile":"other"}, {"action":"read"}, {"session_id":"x"}, None):
            self.assertEqual(plugin.status(args), {"state":"unavailable"})
        del os.environ["LOCAL_MEMORY_DESKTOP_STATUS"]
        self.assertEqual(plugin.status({}), {"state":"unavailable"})
        self.snapshot.assert_not_called()

    def test_malformed_snapshot_or_outage(self):
        for extra in (dict(actions=["read", "grant"]), dict(actions=[]), dict(state="expired"),
                      dict(remaining_seconds=True), dict(remaining_seconds=0), dict(remaining_seconds=3601)):
            self.snapshot.return_value = {**self.raw, **extra}
            self.assertEqual(plugin.status({}), {"state":"unavailable"})
        self.snapshot.side_effect = RuntimeError("sensitive exception")
        self.assertEqual(plugin.status({}), {"state":"unavailable"})
