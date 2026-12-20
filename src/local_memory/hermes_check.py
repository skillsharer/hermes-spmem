"""Operator-run preflight, not a Hermes sandbox or a runtime guarantee."""
from __future__ import annotations

import os
import sys
import json

from .task_client import profile_path


def validate_config(config):
    memory = config.get("memory", {})
    if (memory.get("provider") != "secure_memory"
            or any(memory.get(key) is not False for key in
                   ("memory_enabled", "user_profile_enabled", "prefetch_spill_enabled"))):
        raise ValueError("Select secure_memory and explicitly disable both native memory stores and recall spill")
    disabled = config.get("agent", {}).get("disabled_toolsets", [])
    if not isinstance(disabled, list) or "session_search" not in disabled or {"memory", "all", "*"} & set(disabled):
        raise ValueError("Disable session_search but leave memory toolset available")


def check():
    import hermes_yaml as yaml  # use Hermes’s own parser
    from local_memory.hermes_provider import SecureMemoryProvider
    from plugins.memory import load_memory_provider
    from hermes_constants import get_hermes_home
    home = profile_path(os.environ.get("LOCAL_MEMORY_HERMES_HOME"))
    if profile_path(os.environ.get("HERMES_HOME")) != home or profile_path(get_hermes_home()) != home:
        raise ValueError("Hermes profile mismatch")
    with (home / "config.yaml").open(encoding="utf-8") as stream:
        validate_config(yaml.safe_load(stream))
    provider = load_memory_provider("secure_memory", register_skills=False)
    if type(provider) is not SecureMemoryProvider:
        raise ValueError("Native provider failed to load")
    status = provider.connection_status()
    if status["state"] != "ready":
        raise ValueError("No active grant")
    return status


def main():
    if sys.argv[1:] == ["--json"]:
        try:
            status = check()
        except Exception:
            status = {"state": "unavailable", "actions": [], "remaining_seconds": 0}
        print(json.dumps(status))
        return 0 if status["state"] == "ready" else 1
    try:
        check()
    except Exception:
        print("Secure memory preflight failed. Check profile, installed provider and live task lease.", file=sys.stderr)
        return 1
    print("Secure memory preflight passed. This does not verify Hermes runtime isolation.")
    return 0


def desktop_snapshot(config):
    """Diagnose the active gateway without publishing records or identity details."""
    from hermes_constants import get_hermes_home
    from pathlib import Path
    try:
        from local_memory.hermes_provider import SecureMemoryProvider
        from local_memory.task_client import TaskClient
        from plugins.memory import load_memory_provider
    except ImportError:
        return {"state": "missing_provider"}
    bound = os.environ.get("LOCAL_MEMORY_HERMES_HOME")
    if not bound:
        return {"state": "locked"}
    if Path(bound).resolve() != Path(get_hermes_home()).resolve():
        return {"state": "unavailable"}
    try:
        validate_config(config)
    except ValueError:
        client = TaskClient.from_env()
        try:
            if client.check():
                return {"state": "partial"}
        finally:
            client.close()
        return {"state": "unavailable"}
    provider = load_memory_provider("secure_memory", register_skills=False)
    if type(provider) is not SecureMemoryProvider:
        return {"state": "missing_provider"}
    result = provider.connection_status()
    if result["state"] != "ready" and os.environ.get("LOCAL_MEMORY_STRICT") == "1":
        return {"state": "locked"}
    return result
