import tempfile
from pathlib import Path
import unittest

from local_memory.vault import Vault
from local_memory.service import Service
from local_memory.platform_security import private_directory

class PrincipalTests(unittest.TestCase):
    def test_sid_bound_lease_and_owner_spoofing(self):
        owner = "S-1-5-21-1-2-3-1000"
        agent = "S-1-5-21-1-2-3-1001"
        other = "S-1-5-21-1-2-3-1002"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"private"/"vault.db"
            private_directory(path.parent)
            with Vault(path, "synthetic-only-passphrase") as vault:
                service = Service(vault, owner)
                saved = service.execute(owner, {"action":"put","namespace":"alpha","kind":"fact","content":"synthetic fact"})
                token = service.execute(owner, {"action":"grant","principal":agent,"task":"test","scopes":["alpha"],"actions":["read"]})["token"]
                self.assertEqual(service.execute(agent, {"action":"read","id":saved["id"],"token":token})["content"], "synthetic fact")
                for caller in (other, 1000):
                    with self.assertRaises(PermissionError):
                        service.execute(caller, {"action":"read","id":saved["id"],"token":token,"principal":agent})
                with self.assertRaises(PermissionError):
                    service.execute(agent, {"action":"list","principal":owner})
                for invalid in (1001, "S-1-5-18", "S-1-5-01"):
                    with self.assertRaises(ValueError):
                        service.execute(owner, {"action":"grant","principal":invalid,"task":"test","scopes":["alpha"],"actions":["read"]})
                service.execute(owner, {"action":"revoke_lease","target_token":token})
                with self.assertRaises(PermissionError):
                    service.execute(agent, {"action":"read","id":saved["id"],"token":token})
