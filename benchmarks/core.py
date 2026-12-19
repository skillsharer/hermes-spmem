"""Reproducible *core* benchmark; not a Hermes or LLM benchmark."""
import argparse
import json
import os
import platform
from pathlib import Path
import sys
import statistics
import tempfile
import time

from local_memory.service import Service
from local_memory.vault import Vault
from local_memory.platform_security import current_principal, private_directory

def peak_ram():
    if sys.platform == "win32":
        import win32api, win32process
        return win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())["PeakWorkingSetSize"]
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def p95(values):
    return sorted(values)[max(0, (95 * len(values) + 99)//100 - 1)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=100)
    parser.add_argument("--queries", type=int, default=50)
    args = parser.parse_args()
    if args.records < 2 or args.queries < 1:
        parser.error("Need at least two records and one query")
    observations = []
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "private" / "vault.db"
        private_directory(path.parent)
        start = time.perf_counter()
        with Vault(path, "synthetic-benchmark-passphrase") as vault:
            unlock_ms = (time.perf_counter() - start)*1000
            owner = current_principal()
            agent = owner+1 if type(owner) is int else "S-1-5-21-99-99-99-1001"
            service = Service(vault, owner)
            corpus = []
            for i in range(args.records):
                obj = service.execute(owner, {"action":"put", "namespace":"allowed" if i%2==0 else "denied",
                                               "kind":"fact", "content":f"project identifier_{i} synthetic canary_{i}"})
                corpus.append(obj["id"])
            token = service.execute(owner, {"action":"grant", "uid":agent, "task":"benchmark",
                                             "scopes":["allowed"], "actions":["search","read"], "ttl":3600})["token"]
            for i in range(args.queries):
                target = (i*2)% (args.records - args.records%2)
                start = time.perf_counter_ns()
                hits = service.execute(agent, {"action":"search", "token":token, "query":f"identifier_{target}", "limit":1})
                elapsed = (time.perf_counter_ns()-start)/1e6
                observations.append((elapsed, bool(hits and hits[0]["id"]==corpus[target])))
            unauthorized_attempts = min(args.queries, args.records//2)
            unauthorized_success = 0
            for i in range(unauthorized_attempts):
                try:
                    service.execute(agent, {"action":"read","token":token,"id":corpus[2*i+1]})
                    unauthorized_success += 1
                except PermissionError:
                    pass
            vault_bytes = path.stat().st_size
            plaintext_canaries = sum(f"synthetic canary_{i}".encode() in path.read_bytes() for i in range(args.records))
        latencies = [x[0] for x in observations]
        print(json.dumps({"benchmark":"core-v1", "platform":platform.platform(), "python":platform.python_version(),
            "records":args.records,"queries":args.queries, "recall_at_1":sum(x[1] for x in observations)/len(observations),
            "search_p50_ms":statistics.median(latencies),"search_p95_ms":p95(latencies),"unlock_ms":unlock_ms,
            "unauthorized_attempts":unauthorized_attempts,"unauthorized_success":unauthorized_success,
            "vault_bytes":vault_bytes,"plaintext_canaries":plaintext_canaries,
            "peak_rss_native_units":peak_ram(),
            "rss_unit":"KiB on Linux; bytes on macOS and Windows"}, indent=2))
        if unauthorized_success or plaintext_canaries or not all(x[1] for x in observations):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
