"""Profile-scoped Desktop status. No owner methods, memory tools or caller-selected routes."""
import os


def _snapshot():
    from hermes_cli.config import load_config
    from hermes_constants import get_hermes_home
    from pathlib import Path
    bound = os.environ.get("LOCAL_MEMORY_HERMES_HOME")
    if bound and Path(bound).resolve() != Path(get_hermes_home()).resolve():
        return {"state": "unavailable"}
    config = load_config()
    selected = config.get("memory", {}).get("provider")
    if selected != "secure_memory":
        return {"state": "wrong_provider"}
    try:
        from local_memory.hermes_check import desktop_snapshot
    except ImportError:
        return {"state": "missing_provider"}
    return desktop_snapshot(config)


def status(params, *, session_id=None, **kwargs):
    unavailable = {"state": "unavailable"}
    if params != {} or os.environ.get("LOCAL_MEMORY_DESKTOP_STATUS") != "1":
        return unavailable
    try:
        # The gateway sets the profile scope. The provider checks the effective
        # home, profile configuration, OS peer, lease and credential availability.
        data = _snapshot()
        if data.get("state") in {"wrong_provider", "missing_provider", "partial", "locked"}:
            return {"state": data["state"]}
        actions = data["actions"]
        ttl = data["remaining_seconds"]
        allowed = {"read", "search", "propose", "use_credential"}
        if (data["state"] != "ready" or type(ttl) is not int or not 1 <= ttl <= 3600
                or type(actions) is not list or not actions
                or any(type(a) is not str or a not in allowed for a in actions)):
            return unavailable
        return {"state": "ready", "actions": sorted(set(actions)), "remaining_seconds": ttl}
    except Exception:
        return unavailable


def guard_native(tool_name=None, **kwargs):
    if os.environ.get("LOCAL_MEMORY_STRICT") == "1" and tool_name in {"memory", "session_search"}:
        return {"action": "block", "message": "Native memory access is disabled for this protected launch."}


def register(ctx):
    ctx.register_rpc("status", status)
    if hasattr(ctx, "register_hook"):
        ctx.register_hook("pre_tool_call", guard_native)
