"""Measure memory text made available to a model. Run in a fresh interpreter."""
import json
import os
from pathlib import Path
import secrets
from statistics import median
import tempfile
from time import perf_counter_ns

from local_memory.hermes_connect import create_profile, provider_class
from local_memory.service import Service
from local_memory.task_client import TaskClient
from local_memory.vault import Vault


def measure():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        os.environ["HERMES_HOME"] = str(root)
        from tools.memory_tool import get_memory_dir, MemoryStore, ENTRY_DELIMITER
        directory = root / "memories"
        if get_memory_dir().resolve() != directory:
            raise RuntimeError("Refusing to touch an existing Hermes profile")
        directory.mkdir()
        # Same project facts in every condition. Only shared stores hold both projects.
        projects = {p: [f"{p} item{i:02} uses marker-{p}-{i:02}." for i in range(20)]
                    for p in ("orchid", "iris")}
        queries = [(f"orchid item{i:02}", fact) for i, fact in enumerate(projects["orchid"])]
        report = {}

        def score(name, recall):
            durations, sizes = [], []
            found = unrelated = 0
            for query, fact in queries:
                start = perf_counter_ns()
                text = recall(query) or ""
                durations.append((perf_counter_ns() - start) / 1000)
                sizes.append(len(text.encode()))
                found += fact in text
                unrelated += "marker-iris-" in text
            report[name] = dict(target_present=found, other_project_present=unrelated,
                                queries=len(queries), median_bytes=median(sizes),
                                median_lookup_us=round(median(durations), 2))

        for name, rows in (("native_shared", projects["orchid"] + projects["iris"]),
                           ("native_project", projects["orchid"])):
            snapshot = ENTRY_DELIMITER.join(rows)
            if len(snapshot) > 2200:
                raise RuntimeError("Fixture exceeds native memory budget")
            (directory / "MEMORY.md").write_text(snapshot, encoding="utf-8")
            store = MemoryStore()
            store.load_from_disk()
            score(name, lambda query: store.format_for_system_prompt("memory"))

        profile = create_profile(root, "synthetic", 8000)
        with Vault(root / "private" / "test.db", secrets.token_urlsafe(32)) as vault:
            service = Service(vault, 1000)
            for scope, rows in projects.items():
                for row in rows:
                    service.execute(1000, dict(action="put", namespace=scope, kind="fact", content=row))
            grant = service.execute(1000, dict(action="grant", uid=1001, scopes=["orchid"],
                                              actions=["search"], task="benchmark", ttl=120))

            class Provider(provider_class()):
                def _new_client(self):
                    def transport(req):
                        return {"ok": True, "result": service.execute(1001, req)}
                    return TaskClient(transport, grant["token"], profile)

            provider = Provider()
            try:
                provider.initialize("benchmark", hermes_home=str(profile), agent_context="primary")
                score("secure_scoped", lambda q: provider.prefetch(q, session_id="benchmark"))
            finally:
                provider.shutdown()
        return report


if __name__ == "__main__":
    results = measure()
    print(json.dumps(results, indent=2))
    for name, metrics in results.items():
        expected = metrics["queries"]
        if (metrics["target_present"] != expected or
                metrics["other_project_present"] != (expected if name == "native_shared" else 0)):
            raise SystemExit(f"Unexpected memory context in {name}")
