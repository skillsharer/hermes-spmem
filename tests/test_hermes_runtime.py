"""Profile/asset lifecycle tests; kernel isolation tested separately by container_probe."""
import json
import os
import sys
import types
from argparse import Namespace
from unittest.mock import Mock
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local_memory.hermes_runtime import (mount_table, validate_mounts, config_for,
    prepare_profile, task_env, materialize, parse_skills, owner_record, run)
from local_memory.hermes_check import validate_config
from local_memory.task_client import TaskClient
from local_memory.vault import Vault
from local_memory.service import Service
from local_memory.platform_security import private_directory

MOUNTS = """1 0 0:1 / / ro,relatime - overlay overlay rw
2 1 0:2 / /work rw,nosuid,nodev,noexec - tmpfs tmpfs rw
3 1 0:3 / /tmp rw,nosuid,nodev,noexec - tmpfs tmpfs rw
4 1 0:4 / /var/tmp rw,nosuid,nodev,noexec - tmpfs tmpfs rw
5 1 0:5 / /run/local-memory ro - ext4 /dev/x rw
6 1 0:6 / /etc/hosts rw - ext4 /dev/x rw
"""

class MountTests(unittest.TestCase):
    def test_mount_contract(self):
        validate_mounts(mount_table(MOUNTS))
        for bad in (MOUNTS.replace("/ / ro,", "/ / rw,"),
                    MOUNTS.replace("/work rw,nosuid,nodev,noexec - tmpfs", "/work rw,nosuid,nodev,noexec - ext4"),
                    MOUNTS.replace("/tmp rw,nosuid,nodev,noexec", "/tmp rw,nosuid,nodev"),
                    MOUNTS + "7 2 0:7 / /work/hidden rw - tmpfs tmpfs rw\n",
                    MOUNTS + "7 1 0:7 / /disk rw - ext4 /dev/x rw\n",
                    MOUNTS + "7 1 0:7 / /work rw,nosuid,nodev,noexec - tmpfs tmpfs rw\n"):
            with self.subTest(bad=bad), self.assertRaises(PermissionError):
                validate_mounts(mount_table(bad))

    def test_escaped_mount(self):
        table = mount_table(MOUNTS + r"7 2 0:7 / /work/a\040b rw - tmpfs tmpfs rw" + "\n")
        self.assertIn("/work/a b", table)
        with self.assertRaises(PermissionError):
            validate_mounts(table)

    def test_guard_runs_before_profile_creation(self):
        with patch("local_memory.hermes_runtime.verify_boundary", side_effect=PermissionError), \
             patch("local_memory.hermes_runtime.prepare_profile") as create:
            with self.assertRaises(PermissionError):
                run(None)
            create.assert_not_called()


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        private_directory(self.root/"vault")
        self.vault = Vault(self.root/"vault"/"vault.db", "synthetic-only-runtime-passphrase")
        self.addCleanup(self.vault.close)
        self.service = Service(self.vault, 1000)
        self.token = self.owner("grant", uid=1001, task="runtime", scopes=["alpha"], actions=["read", "propose"], ttl=60)["token"]
        self.profile = prepare_profile(self.root, config_for("local-model", 8000, ["demo"]))
        self.client = TaskClient(self.transport, self.token, self.profile)

    def owner(self, action, **args):
        return self.service.execute(1000, {"action": action, **args})

    def put(self, kind, content, scope="alpha"):
        return self.owner("put", namespace=scope, kind=kind, content=content)["id"]

    def transport(self, request):
        try:
            return {"ok": True, "result": self.service.execute(1001, request)}
        except (ValueError, PermissionError):
            return {"ok": False}

    def test_profile_is_fresh_and_config_minimal(self):
        cfg = json.loads((self.profile/"config.yaml").read_text())
        validate_config(cfg)
        self.assertEqual(cfg["toolsets"], ["memory"])
        self.assertFalse(cfg["telemetry"]["shared_metrics"]["send"])
        self.assertFalse(cfg["skills"]["inline_shell"])
        self.assertEqual(cfg["model"]["base_url"], "http://127.0.0.1:8000/v1")
        with self.assertRaises(FileExistsError):
            prepare_profile(self.root, cfg)
        with self.assertRaises(ValueError):
            config_for("http://bad model", 8000, [])

    def test_env_no_ambient_secrets_or_overrides(self):
        env = task_env({"API_KEY":"secret", "HERMES_HOME":"/old", "HTTP_PROXY":"https://external",
                        "LOCAL_MEMORY_SOCKET":"/sock", "LOCAL_MEMORY_OWNER_UID":"1000",
                        "LOCAL_MEMORY_TOKEN_FILE":"/token", "PYTHONPATH":"/evil"}, self.profile)
        self.assertEqual(env["HERMES_HOME"], str(self.profile))
        self.assertEqual(env["LOCAL_MEMORY_TOKEN_FILE"], "/token")
        for key in ("API_KEY", "HTTP_PROXY", "PYTHONPATH", "LOCAL_MEMORY_WRITE_NAMESPACE"):
            self.assertNotIn(key, env)
        self.assertEqual(env["LOCAL_MEMORY_CAPTURE_TURNS"], "0")
        with self.assertRaises(ValueError):
            task_env({}, self.profile, capture=True)

    def test_owner_authored_exact_assets_and_prompt(self):
        prompt = self.put("fact", "private prompt")
        soul = self.put("document", "private soul\n")
        skill = self.put("skill", "---\nname: demo\n---\nprivate skill\n")
        text = materialize(self.client, self.profile, prompt_id=prompt, soul_id=soul, skills={"demo":skill})
        self.assertEqual(text, "private prompt")
        self.assertEqual((self.profile/"SOUL.md").read_text(), "private soul\n")
        self.assertEqual((self.profile/"skills/demo/SKILL.md").read_text(), "---\nname: demo\n---\nprivate skill\n")
        for file in self.root.joinpath("vault").iterdir():
            if file.is_file():
                for canary in (b"private prompt", b"private soul", b"private skill"):
                    self.assertNotIn(canary, file.read_bytes())

    def test_secret_cross_scope_revoked_or_wrong_kind_denied(self):
        prompt = self.put("fact", "prompt")
        secret = self.put("secret", "secret")
        other = self.put("document", "other", "beta")
        old = self.put("document", "old")
        replacement = self.owner("edit", id=old, content="new")["id"]
        fact = self.put("fact", "not soul")
        for bad in (secret, other, old, fact):
            with self.assertRaises((PermissionError, RuntimeError)):
                materialize(self.client, self.profile, prompt_id=prompt, soul_id=bad)
            self.assertFalse((self.profile/"SOUL.md").exists())
        self.assertEqual(owner_record(self.client,replacement,{"document"},instruction=True),"new")

    def test_agent_proposal_cannot_be_native_instructions_even_if_activated(self):
        proposal = self.client.call("propose", namespace="alpha", kind="skill", content="agent authored")["id"]
        self.owner("review", id=proposal, decision="activate")
        with self.assertRaises(PermissionError):
            owner_record(self.client, proposal, {"skill"}, instruction=True)

    def test_traversal_and_duplicate_skill_names(self):
        id_ = "a"*32
        for bad in (["../x="+id_], ["x="+id_, "x="+id_], ["x=bad"], ["X="+id_]):
            with self.assertRaises(ValueError):
                parse_skills(bad)
        self.assertEqual(parse_skills(["x="+id_]), {"x":id_})

    def test_in_process_launch_handoff(self):
        # Use a second work directory so startup must create a new home.
        work = self.root / "launch"
        work.mkdir()
        prompt = self.put("fact", "private query canary")
        args = Namespace(skill=[], model="local-model", port=8000, write_namespace=None,
                         capture_turn=False, prompt_id=prompt, soul_id=None)
        fake = types.ModuleType("cli")
        fake.main = Mock()
        preflight = Mock()
        with patch("local_memory.hermes_runtime.WORK", work), \
             patch("local_memory.hermes_runtime.verify_boundary"), \
             patch("local_memory.hermes_runtime.os.umask"), \
             patch("local_memory.hermes_runtime.os.chdir"), \
             patch("local_memory.hermes_runtime.os.dup2"), \
             patch.object(TaskClient, "from_env", return_value=self.client), \
             patch("local_memory.hermes_check.check", preflight), \
             patch.dict(sys.modules, {"cli":fake}), patch.dict(os.environ, {"API_KEY":"ambient"}, clear=True):
            self.assertEqual(run(args), 0)
            self.assertNotIn("API_KEY", os.environ)
            self.assertNotIn("private query canary", str(os.environ))
            self.assertNotIn("private query canary", str(sys.argv))
        preflight.assert_called_once_with()
        self.assertEqual(fake.main.call_args.kwargs["query"], "private query canary")
        self.assertEqual(fake.main.call_args.kwargs["toolsets"], "memory")
        self.assertEqual(fake.main.call_args.kwargs["base_url"], "http://127.0.0.1:8000/v1")
        self.assertTrue(fake.main.call_args.kwargs["oneshot"])

    def test_delivery_runtime_handoff(self):
        work = self.root / "deliver-launch"
        work.mkdir()
        prompt = self.put("fact", "private query")
        self.owner("revoke_lease",target_token=self.token)
        grant = self.owner("grant",uid=1001,task="result",scopes=["alpha"],
                           actions=["read","deliver"],result_namespace="outbox",ttl=60)
        args = Namespace(skill=[],model="local-model",port=8000,write_namespace=None,
                         capture_turn=False,prompt_id=prompt,soul_id=None,deliver_result=True)
        fake = types.ModuleType("cli")
        def driver(**kwargs):
            self.assertEqual(kwargs["output_format"],"stream-json")
            print(json.dumps({"type":"system","subtype":"init"}))
            print(json.dumps({"type":"result","exit_code":0,"text":"private final"}))
            raise SystemExit(0)
        fake.main = driver
        def client_factory():
            return TaskClient(self.transport,grant["token"],work/"profile-home"/".hermes")
        with patch("local_memory.hermes_runtime.WORK",work), \
             patch("local_memory.hermes_runtime.verify_boundary"), \
             patch("local_memory.hermes_runtime.os.umask"), \
             patch("local_memory.hermes_runtime.os.chdir"), \
             patch("local_memory.hermes_runtime.os.dup2"), \
             patch.object(TaskClient,"from_env",side_effect=client_factory), \
             patch("local_memory.hermes_check.check"), \
             patch.dict(sys.modules,{"cli":fake}), patch.dict(os.environ,{},clear=True):
            self.assertEqual(run(args),0)
        record=self.owner("inspect",id=grant["result_id"])
        self.assertEqual(record["content"],"private final")
        self.assertEqual(record["status"],"delivered")
