import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local_memory import setup_flow as flow


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.python = self.root / "python"
        self.python.touch()
        self.owner = str(flow.current_principal())
        self.target = "S-1-5-21-99" if os.name == "nt" else str(os.getuid()+1)

    def test_denies_owner_and_privileged(self):
        with self.assertRaises(PermissionError):
            flow.other_account(self.owner)
        with patch.object(flow, "privileged", return_value=True):
            with self.assertRaises(PermissionError):
                flow.other_account(self.target)
            with self.assertRaises(PermissionError):
                flow.install(self.python, self.root / "provider.whl")

    @unittest.skipIf(os.name == "nt", "POSIX server fixture")
    def test_new_reopen_and_never_replace(self):
        path = self.root / "private" / "vault.db"
        def session(create):
            return flow.owner_session(path, "a synthetic password", create, self.target, "demo")
        with patch.object(flow, "Server") as server:
            with self.assertRaises(FileNotFoundError), session(False):
                self.fail()
            with session(True) as (_, endpoint, token):
                service = server.call_args.args[1]
                status = service.execute(int(self.target), dict(action="lease_status", token=token))
                self.assertEqual(set(status["actions"]), {"search", "read"})
                self.assertEqual(status["scopes"], ["demo"])
                self.assertLessEqual(status["remaining_seconds"], 300)
            self.assertFalse(Path(endpoint).parent.exists())
            with self.assertRaises(FileExistsError), session(True):
                self.fail()
            with session(False) as (_, _, new):
                self.assertNotEqual(new, token)
                with self.assertRaises(PermissionError):
                    server.call_args.args[1].execute(int(self.target), dict(action="lease_status", token=token))

    @patch.object(flow.subprocess, "run")
    def test_install_local_only(self, run):
        wheel = self.root / "local.whl"
        wheel.touch()
        run.return_value.returncode = 0
        flow.install(self.python, wheel)
        calls = [c.args[0] for c in run.call_args_list]
        self.assertIn("sys.base_prefix", calls[0][-1])
        self.assertIn("--no-index", calls[2])
        self.assertEqual(calls[2][-1], str(wheel))
        self.assertIn("provider_class", calls[-1][-1])

    @patch.object(flow, "_run")
    @patch.object(flow.TaskClient, "from_env")
    def test_disposable_check(self, client, run):
        token = "z"*43
        client.return_value.check.return_value = {"search", "read"}
        with patch.object(flow, "assets", return_value=Path(__file__).resolve().parents[1]/"integrations"):
            with flow.checked_profile(self.python, self.target, "endpoint", token, "demo", "8000", True) as env:
                home = Path(env["HERMES_HOME"])
                self.assertTrue((home/"plugins/secure-memory-status/desktop/plugin.js").is_file())
                self.assertNotIn(token, repr(run.call_args))
                self.assertEqual(Path(env["LOCAL_MEMORY_TOKEN_FILE"]).read_text(), token)
                self.assertNotIn(token, (home/"config.yaml").read_text())
        self.assertFalse(home.parent.exists())
        client.return_value.close.assert_called_once()

    @patch.object(flow, "_run")
    @patch.object(flow.TaskClient, "from_env")
    def test_excess_permissions_stop_before_hermes(self, client, run):
        client.return_value.check.return_value = {"search", "read", "deliver"}
        with self.assertRaises(PermissionError), flow.checked_profile(
                self.python, self.target, "endpoint", "z"*43, "demo", 8000):
            self.fail()
        run.assert_not_called()
        self.assertFalse(Path(client.call_args.args[0]["LOCAL_MEMORY_TOKEN_FILE"]).exists())

    @patch.object(flow, "_run")
    @patch.object(flow.TaskClient, "from_env")
    def test_existing_profile_requires_explicit_apply_then_fresh_verification(self, client, run):
        config = self.root / "config.yaml"
        config.write_text("{}")
        client.return_value.check.return_value = {"search", "read"}
        args = (self.python, self.target, "endpoint", "z"*43, "", "", True, config)
        with flow.checked_profile(*args) as env:
            self.assertEqual(env["HERMES_HOME"], str(config.parent))
            self.assertEqual(env["LOCAL_MEMORY_STRICT"], "1")
            self.assertNotEqual(Path(env["LOCAL_MEMORY_TOKEN_FILE"]).parent, config.parent)
        self.assertEqual(run.call_count, 1)
        self.assertIn("verify()", run.call_args.args[-1])
        run.reset_mock()
        with flow.checked_profile(*args, configure=True):
            pass
        self.assertEqual(run.call_count, 2)
        self.assertIn("apply()", run.call_args_list[0].args[-1])
        self.assertIn("verify()", run.call_args_list[1].args[-1])
        run.side_effect = RuntimeError("unavailable")
        with self.assertRaises(RuntimeError), flow.checked_profile(*args):
            self.fail("Launched without verification")
        self.assertFalse(Path(run.call_args.kwargs["env"]["LOCAL_MEMORY_TOKEN_FILE"]).exists())

    def test_no_remote_or_relaxed_policy(self):
        from local_memory.setup_profile import changes, local_model
        from local_memory.hermes_runtime import config_for
        config = config_for("test", 8000, [])
        local_model(config)
        config["memory"]["provider"] = "secure-memory-status"
        policy = changes(config)
        self.assertEqual(policy["memory.provider"], "secure_memory")
        self.assertIn("terminal", policy["agent.disabled_toolsets"])
        self.assertIs(policy["memory.memory_enabled"], False)
        self.assertIs(policy["memory.user_profile_enabled"], False)
        config["agent"]["disabled_toolsets"].append("memory")
        with self.assertRaises(ValueError):
            changes(config)
        for url in ("https://example.org/v1", "http://127.0.0.1:8000@evil.invalid/v1"):
            config["model"]["base_url"] = url
            with self.assertRaises(ValueError):
                local_model(config)

    def test_offline_import_is_inactive_and_keeps_source(self):
        from local_memory.owner import OwnerSession
        db = self.root/"private"/"vault.db"
        phrase = "synthetic-only-password"
        with flow.Vault(db, phrase):
            pass
        owner = OwnerSession(db)
        self.addCleanup(owner.lock)
        owner.unlock(phrase)
        for name in ("MEMORY.md", "USER.md"):
            path = self.root/name
            path.write_text("synthetic-canary", encoding="utf-8")
            key = owner.import_memory(path,"demo")
            record = owner.inspect(key)
            self.assertEqual((record["status"],record["origin"]),("proposed","import"))
            self.assertEqual(record["content"],path.read_text())
            self.assertNotIn(b"synthetic-canary",db.read_bytes())
        with self.assertRaises(ValueError):
            owner.import_memory(self.root/"unrelated", "demo")
        owner.lock()
        with self.assertRaises(PermissionError):
            owner.import_memory(path, "demo")
