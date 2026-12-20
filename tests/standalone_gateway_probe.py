"""Run against the unmodified pinned Hermes plugin registry with simulated task IPC."""
import json
import os
from pathlib import Path
import secrets
import shutil
import tempfile
from unittest.mock import patch

from local_memory.hermes_connect import create_profile
from local_memory.service import Service
from local_memory.task_client import TaskClient
from local_memory.vault import Vault


def probe(root):
    home = create_profile(root, "synthetic", 8000)
    os.environ["HERMES_HOME"] = str(home)
    os.environ["LOCAL_MEMORY_HERMES_HOME"] = str(home)
    os.environ.pop("LOCAL_MEMORY_DESKTOP_STATUS", None)
    plugin = "secure-memory-status"
    source = Path(__file__).resolve().parents[1] / "integrations" / plugin
    from hermes_cli.plugins_install_scan import scan_plugin, should_allow_plugin_install
    result = scan_plugin(source, source="https://github.com/skillsharer/hermes-spmem.git")
    allowed, reason = should_allow_plugin_install(result)
    assert allowed is True and result.verdict == "safe" and not result.findings, reason
    # Scan exactly the repository tracked by Git, including CI and the administrator launcher.
    import subprocess
    repo = source.parents[1]
    checkout = root / "repository"
    checkout.mkdir()
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=repo).decode().split("\0")
    for relative in filter(None, tracked):
        origin = repo / relative
        assert origin.is_file() and not origin.is_symlink(), relative
        dest = checkout / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, dest)
    from local_memory import __version__
    import yaml
    manifest = yaml.safe_load((checkout / "plugin.yaml").read_text(encoding="utf-8"))
    assert manifest["version"] == __version__ and manifest["author"] == "skillsharer"
    for name in ("plugin.yaml", "__init__.py", "desktop/plugin.js"):
        assert (checkout / name).read_bytes() == (source / name).read_bytes()
    result = scan_plugin(checkout, source="https://github.com/skillsharer/hermes-spmem.git")
    allowed, reason = should_allow_plugin_install(result)
    print("Repository scan", result.verdict, len(result.findings), "findings")
    assert allowed is True and result.verdict == "safe", reason
    shutil.copytree(source, home / "plugins" / plugin, ignore=shutil.ignore_patterns("__pycache__"))
    config = home / "config.yaml"
    settings = json.loads(config.read_text(encoding="utf-8"))
    settings["plugins"] = {"enabled": [plugin]}
    config.write_text(json.dumps(settings), encoding="utf-8")

    from hermes_cli.plugin_rpc import plugin_rpc_handler
    from hermes_constants import set_hermes_home_override, reset_hermes_home_override
    from local_memory.hermes_provider import SecureMemoryProvider

    from plugins.memory import _is_memory_provider_dir
    for package in (checkout, source):
        assert not _is_memory_provider_dir(package), "Status plugin must not appear in the provider selector"
    handler = plugin_rpc_handler("plugin.secure-memory-status.status")
    assert callable(handler), "Plugin RPC was not discovered"
    with Vault(root / "private" / "test.db", secrets.token_urlsafe(32)) as vault:
        service = Service(vault, 1000)
        grant = service.execute(1000, dict(action="grant", uid=1001, scopes=["demo"],
                                           actions=["read"], task="desktop", ttl=120))

        def client():
            def request(payload):
                return {"ok": True, "result": service.execute(1001, payload)}
            return TaskClient(request, grant["token"], home)

        with patch.object(SecureMemoryProvider, "_new_client", side_effect=client):
            assert handler({}, session_id=None) == {"state":"unavailable"}
            os.environ["LOCAL_MEMORY_DESKTOP_STATUS"] = "1"
            snapshot = handler({}, session_id=None)
            assert snapshot["state"] == "ready" and snapshot["actions"] == ["read"]
            assert set(snapshot) == {"state", "actions", "remaining_seconds"}
            other = root / "other"
            other.mkdir()
            token = set_hermes_home_override(other)
            try:
                assert handler({}, session_id=None) == {"state":"unavailable"}
            finally:
                reset_hermes_home_override(token)
            service.execute(1000, {"action":"revoke_lease", "target_token":grant["token"]})
            assert handler({}, session_id=None) == {"state":"unavailable"}
    print("Standalone plugin registry, scoped status and revocation passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        probe(Path(tmp).resolve())
