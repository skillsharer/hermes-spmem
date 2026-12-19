"""Run against the patched pinned web_server_memory module, without a gateway."""
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

from hermes_cli import web_server_memory as backend


def main():
    raw = {"state":"ready", "actions":["search", "read"], "remaining_seconds":32,
           "password":"never", "scopes":["private"], "token":"hidden"}
    provider = SimpleNamespace(connection_status=lambda: dict(raw))
    safe = {"actions":["read","search"], "remaining_seconds":32}
    assert backend._secure_memory_snapshot(provider) == safe
    for changes in ({"state":"unavailable"}, {"actions":["grant"]}, {"actions":[]},
                    {"actions":["read", "arbitrary"]}, {"remaining_seconds":False},
                    {"remaining_seconds":0}, {"remaining_seconds":3601}):
        invalid = SimpleNamespace(connection_status=lambda: {**raw, **changes})
        assert backend._secure_memory_snapshot(invalid) is None
    def fail():
        raise ValueError("private")
    assert backend._secure_memory_snapshot(SimpleNamespace(connection_status=fail)) is None

    config = {"memory":{"provider":"secure_memory"}}
    modules = {"hermes_cli.config": SimpleNamespace(load_config=lambda: config),
               "plugins.memory": SimpleNamespace(
                   discover_memory_providers=lambda: [("secure_memory", "", True)],
                   parked_provider_notice=lambda name: None)}
    with patch.dict(sys.modules, modules), patch.dict(os.environ, {}), patch.multiple(
        backend, _load_memory_provider=lambda name: provider, _memory_provider_setup_info=lambda name: {},
        _memory_provider_is_configured=lambda *args: True, _normalize_memory_provider_schema=lambda *args: [],
        _normalize_memory_provider_name=lambda value: value
    ):
        def row():
            return backend._discover_memory_provider_statuses()[0]
        os.environ.pop("LOCAL_MEMORY_DESKTOP_STATUS", None)
        assert "secure_access" not in row()
        os.environ["LOCAL_MEMORY_DESKTOP_STATUS"] = "1"
        assert row()["secure_access"] == safe
        config["memory"]["provider"] = "other"
        assert "secure_access" not in row()
        config["memory"]["provider"] = "secure_memory"
        raw["state"] = "unavailable"
        assert row()["status"] == "unavailable" and "secure_access" not in row()
    print("Desktop snapshot checks passed.")


if __name__ == "__main__":
    main()
