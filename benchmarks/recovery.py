"""Measure offline recovery; synthetic data only, no service launch."""
import argparse
import json
from pathlib import Path
import tempfile
import time

from local_memory.vault import Vault
from local_memory.maintenance import backup, restore
from local_memory.platform_security import private_directory

def measure(fn):
    start = time.perf_counter()
    result = fn()
    return result, round((time.perf_counter() - start)*1000, 2)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.records <= 100000:
        parser.error("records must be 1..100000")
    password, rotated = "synthetic-benchmark-passphrase", "synthetic-rotated-passphrase"
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "private"
        private_directory(root)
        db, snapshot, restored = (root / name for name in ("vault.db","backup.db","restored.db"))
        with Vault(db, password) as vault, vault.db:
            for i in range(args.records):
                vault.insert({"type":"record","content":f"synthetic-recovery-{i}","namespace":"benchmark"})
        inventory, backup_ms = measure(lambda: backup(db, snapshot, password))
        restored_inventory, restore_ms = measure(lambda: restore(snapshot, restored, password))
        assert inventory == restored_inventory
        with Vault(restored, password) as vault:
            old = {id_: obj for id_, obj in vault.objects()}
            _, rotate_ms = measure(lambda: vault.rotate(rotated))
        with Vault(restored, rotated) as vault:
            assert dict(vault.objects()) == old
        canaries = sum(b"synthetic-recovery-" in p.read_bytes() for p in (db,snapshot,restored))
        assert not canaries
        print(json.dumps({"records":args.records,"backup_ms":backup_ms,"restore_ms":restore_ms,
                          "rotate_ms":rotate_ms,"backup_bytes":snapshot.stat().st_size,
                          "verified_records":len(old),"files_with_plaintext_canary":canaries},indent=2))

if __name__ == "__main__":
    main()
