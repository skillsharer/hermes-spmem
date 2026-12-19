"""Pinned Hermes Desktop backend contract. Synthetic task transport, no GUI."""
import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch

from local_memory.hermes_connect import create_profile
from local_memory.service import Service
from local_memory.task_client import TaskClient
from local_memory.vault import Vault


def probe(root):
    home = create_profile(root, "synthetic", 8000)
    os.environ["HERMES_HOME"] = str(home)
    from hermes_cli.web_server_memory import _discover_memory_provider_statuses
    from hermes_constants import set_hermes_home_override, reset_hermes_home_override
    from local_memory.hermes_provider import SecureMemoryProvider

    def expect(state):
        rows = [r for r in _discover_memory_provider_statuses() if r["name"] == "secure_memory"]
        if len(rows) != 1 or rows[0]["status"] != state:
            raise RuntimeError(f"Expected Desktop status {state}")

    with Vault(root / "private" / "test.db", secrets.token_urlsafe(32)) as vault:
        service = Service(vault, 1000)
        grant = service.execute(1000, dict(action="grant", uid=1001, scopes=["demo"],
                                           actions=["read"], task="desktop", ttl=120))

        def client():
            def request(payload):
                return {"ok": True, "result": service.execute(1001, payload)}
            return TaskClient(request, grant["token"], home)

        with patch.object(SecureMemoryProvider, "_new_client", side_effect=client):
            expect("ready")
            other = root / "other"
            other.mkdir()
            token = set_hermes_home_override(other)
            try:
                expect("unavailable")
            finally:
                reset_hermes_home_override(token)
            expect("ready")
            service.execute(1000, {"action":"revoke_lease", "target_token":grant["token"]})
            expect("unavailable")
    print("Desktop backend recognized active, mismatched and revoked profiles.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        probe(Path(tmp).resolve())
