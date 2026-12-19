from argparse import Namespace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from local_memory.hermes_connect import connect, create_profile


class ConnectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.args = Namespace(model="local-model",port=8080,pipe="demo",owner_sid="S-1-5-21-99",
                              socket=Path("/run/local-memory/vault.sock"),owner_uid=1701,
                              token_file=None,check_only=False)

    def test_existing_profile_never_overwritten(self):
        profile = create_profile(self.root,"test",8000)
        config = profile/"config.yaml"
        before = config.read_bytes()
        with self.assertRaises(FileExistsError):
            create_profile(self.root,"other",9000)
        self.assertEqual(config.read_bytes(),before)
        self.assertEqual(json.loads(before)["memory"]["provider"],"secure_memory")

    def test_live_check_then_chat(self):
        token = "z"*43
        client = Mock()
        client.check.return_value = {"search"}
        with patch("local_memory.hermes_connect.privileged",return_value=False), \
             patch("local_memory.hermes_connect.prompt_password",return_value=token), \
             patch("local_memory.hermes_connect.TaskClient.from_env",return_value=client), \
             patch.dict(os.environ,{"OPENAI_API_KEY":"ambient","HERMES_HOME":"wrong"}), \
             patch("local_memory.hermes_connect.subprocess.run",return_value=Mock(returncode=0)) as run:
            self.assertEqual(connect(self.root,self.args),0)
        self.assertEqual(run.call_count,2)
        self.assertIn("check()",run.call_args_list[0].args[0][-1])
        self.assertEqual(run.call_args.args[0][-3:],["chat","--toolsets","memory"])
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["HERMES_HOME"],str(self.root/"hermes"))
        self.assertNotIn("OPENAI_API_KEY",env)
        self.assertNotIn(token,str(run.call_args_list))
        self.assertEqual(Path(env["LOCAL_MEMORY_TOKEN_FILE"]).read_text(),token)
        client.close.assert_called_once()

    def test_preflight_failure_stops_launch(self):
        client = Mock()
        client.check.return_value = {"read"}
        self.args.token_file = self.root/"lease"
        with patch("local_memory.hermes_connect.privileged",return_value=False), \
             patch("local_memory.hermes_connect.TaskClient.from_env",return_value=client), \
             patch("local_memory.hermes_connect.subprocess.run",return_value=Mock(returncode=1)) as run:
            with self.assertRaises(RuntimeError):
                connect(self.root,self.args)
        run.assert_called_once()
