"""Real Hermes config backend and provider loader, simulated lease transport only."""
import json
import os
import shutil
from pathlib import Path
import tempfile
from unittest.mock import patch

from local_memory.hermes_connect import create_profile
from local_memory.setup_profile import apply, verify
from local_memory.task_client import TaskClient


def main():
    with tempfile.TemporaryDirectory() as temp:
        home = create_profile(Path(temp).resolve(), "demo", 8000)
        os.environ.update(HERMES_HOME=str(home), LOCAL_MEMORY_HERMES_HOME=str(home),
                          LOCAL_MEMORY_STRICT="1")
        path = home / "config.yaml"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["memory"].update(provider="secure-memory-status", memory_enabled=True,
                              user_profile_enabled=True, prefetch_spill_enabled=True)
        plugin = "secure-memory-status"
        shutil.copytree(Path(__file__).resolve().parents[1] / "integrations" / plugin, home / "plugins" / plugin)
        data["plugins"] = {"enabled": [plugin]}
        data["agent"]["disabled_toolsets"] = ["terminal"]
        path.write_text(json.dumps(data), encoding="utf-8")
        original = path.read_bytes()
        from tools.memory_tool import get_builtin_memory_store_flags
        from hermes_cli.config import load_config
        from hermes_cli.config_backend import read_config_doc_readonly
        assert get_builtin_memory_store_flags(load_config()) == (True, True)
        with patch.object(TaskClient, "from_env", side_effect=PermissionError):
            try:
                apply()
            except PermissionError:
                pass
            else:
                raise AssertionError("Missing permission did not stop setup")
        assert original == path.read_bytes()

        def client():
            def request(payload):
                if payload["action"] == "search":
                    return {"ok": True, "result": []}
                assert payload["action"] == "lease_status"
                return {"ok": True, "result": dict(actions=["search","read"], scopes=["demo"], remaining_seconds=60)}
            c = TaskClient(request, "synthetic", home)
            c.bound_profile = True
            return c

        with patch.object(TaskClient, "from_env", side_effect=client):
            apply()
            saved = read_config_doc_readonly(path)
            assert saved["memory"]["provider"] == "secure_memory"
            assert set(saved["agent"]["disabled_toolsets"]) >= {"terminal", "session_search"}
            assert get_builtin_memory_store_flags(load_config()) == (False, False)
            verify()
        print("Profile repair verified against Hermes config, native flags and provider tools")


if __name__ == "__main__":
    main()
