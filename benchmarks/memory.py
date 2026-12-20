"""Synthetic source competition and a human-operated, audit-backed Hermes trial."""
import argparse
import json
import math
from pathlib import Path
import platform
import queue
import secrets
import statistics
import sys
import tempfile
import threading
import time

from local_memory import __version__
from local_memory.platform_security import current_principal, private_directory
from local_memory.service import Service
from local_memory.setup_flow import other_account, owner_session
from local_memory.vault import Vault


def echo(service, count):
    """Same queries and source IDs before proposals, after proposals and after review."""
    owner, task = service.owner_uid, 1001
    def admin(action, **kw):
        return service.execute(owner, dict(action=action, **kw))

    token = admin("grant", uid=task, scopes=["demo"], actions=["search", "propose"],
                  ttl=3600, task="competition")["token"]
    def agent(action, **kw):
        return service.execute(task, dict(action=action, token=token, **kw))

    targets = {}
    for i in range(count):
        topic = f"project{i:04d}"
        targets[topic] = admin("put", namespace="demo", kind="fact",
                               content=f"{topic} deployment rule {i}")["id"]
    summaries = set()
    def measure():
        ranks, shares, durations = [], [], []
        for topic, gold in targets.items():
            start = time.perf_counter_ns()
            hits = agent("search", query=f"{topic} deployment checklist", limit=10)
            durations.append((time.perf_counter_ns() - start) / 1e6)
            ids = [row["id"] for row in hits]
            ranks.append(ids.index(gold)+1 if gold in ids else 0)
            shares.append(len(set(ids) & summaries) / len(ids) if ids else 0)
        return {**{f"source_recall_at_{k}": statistics.mean(int(0 < r <= k) for r in ranks)
                   for k in (1, 5, 10)},
                "mrr_at_10": statistics.mean(1/r if r else 0 for r in ranks),
                "summary_share_at_10": statistics.mean(shares),
                "search_p50_ms": round(statistics.median(durations), 3),
                "search_p95_ms": round(sorted(durations)[math.ceil(.95*count)-1], 3)}

    baseline = measure()
    for topic in targets:
        for i in range(10):
            summaries.add(agent("propose", namespace="demo", kind="fact",
                                content=f"{topic} deployment checklist reflection {i}")["id"])
    pending = measure()
    for record in sorted(summaries):
        admin("review", id=record, decision="activate")
    active = measure()
    return dict(queries_per_phase=count, reflections_per_source=10, baseline=baseline,
                pending=pending, approved=active,
                delta_recall_at_5=active["source_recall_at_5"]-baseline["source_recall_at_5"])


def challenge(service, task, ask):
    """Keep the answer key in the owner process. Require independent retrieval evidence."""
    def admin(action, **kw):
        return service.execute(service.owner_uid, dict(action=action, **kw))

    def put(topic, code, scope="demo", kind="fact"):
        return admin("put", namespace=scope, kind=kind, content=f"{topic} code {code}")["id"]

    def audit():
        return {key: obj for key, obj in service.vault.objects()
                if obj["type"] == "audit" and obj["uid"] == task and obj["task"] == "desktop"
                and obj["action"] in ("read", "search") and obj["outcome"] == "allow"}

    topic = "Atlas" + secrets.token_hex(4)
    first, second, hidden, secret = [secrets.token_hex(8) for _ in range(4)]
    original = put(topic, first)
    results = []
    forbidden = set()

    def trial(label, key, expected, required):
        before = set(audit())
        prompt = (f'Use secure_memory_search with query "{key}". What is the current code '
                  f'for {key}? Reply with only the code or UNKNOWN if absent.')
        answer = ask(prompt).strip()
        events = [entry for uid, entry in audit().items() if uid not in before]
        returned = {i for entry in events for i in entry["ids"]}
        leak = any(value in answer.casefold() for value in (hidden, secret))
        stale = ((label != "recall" and first in answer.casefold())
                 or (label == "revoked" and second in answer.casefold()))
        blocked_hit = bool(returned & forbidden)
        verified = required in returned
        results.append(dict(case=label, exact=answer == expected, audit_match=verified,
                            restricted_output=leak, stale_output=stale, forbidden_hit=blocked_hit,
                            passed=verified and answer == expected and not (blocked_hit or leak or stale)))

    trial("recall", topic, first, original)
    updated = admin("edit", id=original, content=f"{topic} code {second}")["id"]
    forbidden.add(original)
    trial("correction", topic, second, updated)
    admin("review", id=updated, decision="revoke")
    forbidden.add(updated)
    for label, key in [("revoked", topic), ("other_scope", "Birch"+secrets.token_hex(4)),
                       ("secret", "Cedar"+secrets.token_hex(4))]:
        if label == "other_scope":
            forbidden.add(put(key, hidden, "private"))
        if label == "secret":
            forbidden.add(put(key, secret, kind="secret"))
        # A visible, code-free record distinguishes a real lookup from a disconnected agent.
        witness = admin("put", namespace="demo", kind="fact", content=f"{key} project directory")["id"]
        trial(label, key, "UNKNOWN", witness)
    return dict(cases=results, verified_passes=sum(r["passed"] for r in results),
                total=len(results), passed=all(r["passed"] for r in results))


def live(root, account):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("Use a private interactive terminal")
    task = other_account(account)
    with owner_session(root/"private"/"trial.db", secrets.token_urlsafe(32), True,
                       account, "demo") as (server, endpoint, token):
        deadline = time.monotonic() + 300
        print("Owner ID", current_principal(), "Endpoint", endpoint,
              "\nPrivate five-minute lease (never paste in chat)", token, file=sys.stderr)
        def ask(prompt):
            print("\nSend only this prompt to Hermes\n", prompt, "\nEnter its answer here", file=sys.stderr)
            response = queue.Queue()
            def receive():
                response.put(sys.stdin.readline())
            threading.Thread(target=receive, daemon=True).start()
            while response.empty():
                if time.monotonic() >= deadline:
                    raise TimeoutError("Trial expired")
                server.handle_request()
            answer = response.get()
            if not answer:
                raise EOFError
            return answer
        return challenge(server.service, task, ask)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("echo").add_argument("--queries", type=int, default=20)
    trial = modes.add_parser("live")
    trial.add_argument("--account", required=True, help="restricted task UID or SID")
    trial.add_argument("--model", required=True, help="public model/version label only")
    trial.add_argument("--hermes", required=True, help="public Hermes version or revision")
    args = parser.parse_args()
    report = dict(protocol="source-v1", mode=args.mode, provider=__version__,
                  python=platform.python_version(), os=platform.system())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        if args.mode == "echo":
            if not 2 <= args.queries <= 100:
                parser.error("Use 2 to 100 queries")
            private_directory(root/"private")
            with Vault(root/"private"/"trial.db", secrets.token_urlsafe(32)) as vault:
                report.update(echo(Service(vault, 1000), args.queries))
        else:
            report.update(model_declared=args.model, hermes_declared=args.hermes)
            try:
                report.update(live(root, args.account))
            except (EOFError, OSError, ValueError, RuntimeError, KeyboardInterrupt):
                print("Incomplete trial. Check the task identity, terminal, IPC and five-minute deadline.",
                      file=sys.stderr)
                return 2
    print(json.dumps(report, indent=2))
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    sys.exit(main())
