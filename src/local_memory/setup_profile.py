"""Fixed policy for an explicitly selected local Hermes profile, never an RPC."""
import json
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from .hermes_check import validate_config
from .platform_security import privileged
from .task_client import TaskClient

POLICY = {
    "memory.memory_enabled": False,
    "memory.user_profile_enabled": False,
    "memory.prefetch_spill_enabled": False,
    "memory.nudge_interval": 0,
    "memory.provider": "secure_memory",
}


def changes(config):
    disabled = config.get("agent", {}).get("disabled_toolsets", [])
    if not isinstance(disabled, list) or not all(isinstance(v, str) for v in disabled):
        raise ValueError("Check disabled toolsets")
    if {"memory", "all", "*"} & set(disabled):
        raise ValueError("Refusing to lift tool restrictions")
    return {**POLICY, "agent.disabled_toolsets": list(dict.fromkeys([*disabled, "session_search"]))}


def local_model(config):
    model = config.get("model")
    if not isinstance(model, dict) or model.get("provider") != "custom" or config.get("fallback_providers"):
        raise ValueError("A local custom model without fallbacks is required")
    url = urlsplit(model.get("base_url", ""))
    if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port or url.username
            or url.password or url.query or url.fragment or url.path.rstrip("/") != "/v1"):
        raise ValueError("Use the local OpenAI-compatible endpoint")


def selected():
    from hermes_constants import get_hermes_home
    from hermes_cli.config import get_config_path, load_config
    from hermes_cli.config_backend import require_file_tooling
    require_file_tooling("secure memory setup")
    home = Path(os.environ["LOCAL_MEMORY_HERMES_HOME"])
    config = home / "config.yaml"
    if (privileged() or not home.is_absolute() or home.resolve() != home
            or not config.is_file() or config.is_symlink() or config.stat().st_nlink != 1
            or Path(os.environ["HERMES_HOME"]) != home
            or Path(get_hermes_home()).resolve() != home or Path(get_config_path()) != config):
        raise PermissionError("Unexpected profile")
    return config, load_config()


def apply():
    from hermes_cli.config_backend import write_config_keys
    from .hermes_connect import provider_class
    path, config = selected()
    local_model(config)
    provider_class()
    client = TaskClient.from_env()
    try:
        if client.home != path.parent or set(client.check()) != {"read", "search"}:
            raise PermissionError("Invalid grant")
        write_config_keys(path, changes(config))
    finally:
        client.close()


def verify():
    from .hermes_check import check
    from .hermes_provider import SecureMemoryProvider
    from plugins.memory import load_memory_provider
    path, config = selected()
    local_model(config)
    validate_config(config)
    from tools.memory_tool import get_builtin_memory_store_flags
    if get_builtin_memory_store_flags(config) != (False, False):
        raise PermissionError("Native memory stores still enabled")
    check()
    from hermes_cli.plugin_rpc import plugin_rpc_handler
    from hermes_cli.plugins import get_pre_tool_call_directive
    if not callable(plugin_rpc_handler("plugin.secure-memory-status.status")):
        raise RuntimeError("Enable the Secure memory plugin in this profile")
    for tool in ("memory", "session_search"):
        if get_pre_tool_call_directive(tool, {})[0] != "block":
            raise RuntimeError("Native memory guard unavailable")
    provider = load_memory_provider("secure_memory", register_skills=False)
    if type(provider) is not SecureMemoryProvider:
        raise RuntimeError("Unexpected provider")
    try:
        provider.initialize("setup-check", hermes_home=str(path.parent), agent_context="primary")
        names = {schema["name"] for schema in provider.get_tool_schemas()}
        if names != {"secure_memory_search", "secure_memory_read"}:
            raise RuntimeError("Expected read and search capability")
        response = provider.handle_tool_call(
            "secure_memory_search", {"query": secrets.token_hex(24), "limit": 1},
            hermes_home=str(path.parent), session_id="setup-check")
        if json.loads(response).get("ok") is not True:
            raise RuntimeError("Secure search failed")
    finally:
        provider.shutdown()
