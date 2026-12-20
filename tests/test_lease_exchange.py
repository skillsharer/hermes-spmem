import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from local_memory import launcher, lease_exchange


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux administrator launcher")
class ExchangeTests(unittest.TestCase):
    def test_isolated_child_and_private_input(self):
        owner = SimpleNamespace(pw_uid=1002, pw_gid=1003)
        payload = dict(action="revoke_lease", target_token="private-test-token")
        with patch.object(launcher.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b'{"ok":true,"result":{"revoked":true}}'
            self.assertTrue(launcher._owner_request("/run/test.sock", owner, payload)["revoked"])
            cmd = run.call_args.args[0]
            options = run.call_args.kwargs
            self.assertIn("-I", cmd)
            self.assertEqual((options["user"], options["group"], options["extra_groups"]), (1002, 1003, []))
            self.assertTrue(options["close_fds"])
            self.assertEqual(json.loads(options["input"]), payload)
            self.assertNotIn(payload["target_token"], str((cmd, options["env"])))
            run.return_value.returncode = 1
            with self.assertRaises(RuntimeError):
                launcher._owner_request("/run/test.sock", owner, payload)

    def test_identity_checked_before_read_and_peer_pinned(self):
        stream = io.BytesIO(b'{"action":"grant"}')
        with patch.object(lease_exchange.os, "getresuid", return_value=(42,42,0)) as uid, \
             patch.object(lease_exchange.os, "getresgid", return_value=(43,)*3), \
             patch.object(lease_exchange.os, "getgroups", return_value=[1]) as groups, \
             patch("local_memory.ipc.request") as request:
            with self.assertRaises(PermissionError):
                lease_exchange.exchange(42,43,"sock",stream)
            uid.return_value = (42,)*3
            with self.assertRaises(PermissionError):
                lease_exchange.exchange(42,43,"sock",stream)
            self.assertEqual(stream.tell(), 0)
            groups.return_value = []
            with self.assertRaises(PermissionError):
                lease_exchange.exchange(42,43,"sock",io.BytesIO(b'{"action":"list"}'))
            request.assert_not_called()
            lease_exchange.exchange(42,43,"sock",stream)
            request.assert_called_once_with("sock", {"action":"grant"}, expected_uid=42)
