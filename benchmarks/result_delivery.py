"""Measure encrypted result commit + audit, no IPC/LLM or stock-Hermes comparison."""
import argparse
import json
from pathlib import Path
import statistics
import tempfile
import time

from local_memory.service import Service
from local_memory.vault import Vault
from local_memory.platform_security import current_principal, private_directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.tasks <= 1000:
        parser.error("Choose 1–1000 synthetic tasks")
    times = []
    with tempfile.TemporaryDirectory() as root:
        path = Path(root)/"private"/"vault.db"
        private_directory(path.parent)
        with Vault(path,"synthetic-only-benchmark-passphrase") as vault:
            owner = current_principal()
            agent = owner+1 if type(owner) is int else "S-1-5-21-99-99-99-1001"
            service = Service(vault,owner)
            records = []
            for i in range(args.tasks):
                grant = service.execute(owner,{"action":"grant","principal":agent,"task":"synthetic",
                    "scopes":["input"],"actions":["deliver"],"result_namespace":"output","ttl":60})
                text = f"synthetic-output-canary-{i:06d}:" + "x"*10000
                start = time.perf_counter_ns()
                receipt = service.execute(agent,{"action":"deliver","token":grant["token"],"content":text})
                times.append((time.perf_counter_ns()-start)/1e6)
                assert receipt["id"] == grant["result_id"]
                assert service.execute(owner,{"action":"inspect","id":receipt["id"]})["content"] == text
                records.append(receipt["id"])
                service.execute(owner,{"action":"revoke_lease","target_token":grant["token"]})
            raw = path.read_bytes()
            assert b"synthetic-output-canary-" not in raw
            print(json.dumps({"tasks":len(records),"verified":len(records),"payload_chars_each":len(text),
                  "p50_ms":statistics.median(times),"p95_ms":sorted(times)[(95*len(times)+99)//100-1],
                  "vault_bytes":len(raw),"plaintext_canaries_found":0},indent=2))


if __name__ == "__main__":
    main()
