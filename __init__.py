"""Profile-scoped Desktop status. No owner methods, memory tools or caller-selected routes."""
import os


def _snapshot():
    from local_memory.hermes_provider import SecureMemoryProvider
    from plugins.memory import load_memory_provider

    provider = load_memory_provider("secure_memory", register_skills=False)
    if type(provider) is SecureMemoryProvider:
        return provider.connection_status()


def status(params, *, session_id=None, **kwargs):
    unavailable = {"state": "unavailable"}
    if params != {} or os.environ.get("LOCAL_MEMORY_DESKTOP_STATUS") != "1":
        return unavailable
    try:
        # The gateway sets the profile scope. The provider checks the effective
        # home, profile configuration, OS peer, lease and credential availability.
        data = _snapshot()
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


def register(ctx):
    ctx.register_rpc("status", status)
