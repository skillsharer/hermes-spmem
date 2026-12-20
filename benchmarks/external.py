"""Offline adapters for local, digest-pinned public datasets and evaluation logs."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import secrets
import statistics
import tempfile

from suite import ReplayVault, Service, private_directory, digest


def ranking(ids, gold):
    if not gold or len(ids) != len(set(ids)):
        raise ValueError("Need distinct ranked IDs and non-empty evidence")
    gains = [int(i in gold) for i in ids[:10]]
    dcg = sum(g/math.log2(i+2) for i, g in enumerate(gains))
    ideal = sum(1/math.log2(i+2) for i in range(min(10,len(gold))))
    return {**{f"recall_{k}": sum(gains[:k])/len(gold) for k in (1,5,10)},
            "rr_10": next((1/i for i,g in enumerate(gains,1) if g),0.0),
            "ndcg_10": dcg/ideal}


def groups(kind, data):
    for sample in data:
        if kind == "longmemeval":
            docs = [(key, "\n".join(t["role"]+" "+t["content"] for t in turns))
                    for key, turns in zip(sample["haystack_session_ids"], sample["haystack_sessions"], strict=True)]
            items = [(sample["question"], set(sample["answer_session_ids"]), sample["question_type"],
                      sample["question_id"].endswith("_abs"))]
        else:
            docs = [(t["dia_id"], t["speaker"]+" "+t.get("text", "")+" "+t.get("blip_caption",""))
                    for key, turns in sample["conversation"].items()
                    if key.startswith("session_") and key[8:].isdigit() for t in turns]
            items = [(q["question"], set(q.get("evidence", [])), str(q["category"]),
                      str(q["category"]) == "5") for q in sample["qa"]]
        yield docs, items


def evaluate(kind, data):
    rows = []
    skipped = {"abstention_or_adversarial": 0, "missing_evidence": 0}
    duplicates = split = 0
    for group, (docs, items) in enumerate(groups(kind, data)):
        unique = {}
        for key, text in docs:
            if key in unique:
                if unique[key] != text:
                    raise ValueError("Conflicting document IDs")
                duplicates += 1
            unique[key] = text
        keys = set(unique)
        if not keys:
            raise ValueError("Empty group")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()/"private"
            private_directory(root)
            with ReplayVault(root/"trial.db", secrets.token_urlsafe(32)) as vault:
                service = Service(vault, 1000)
                mapping = {}
                extra = 0
                for key, text in unique.items():
                    chunks = [text[i:i+64000] for i in range(0,len(text),64000)]
                    extra += len(chunks)-1
                    for chunk in chunks:
                        record = service.execute(1000, dict(action="put", namespace="eval", kind="fact", content=chunk))
                        mapping[record["id"]] = key
                split += extra
                if extra > 10:
                    raise ValueError("Too many chunks for an exact top ten")
                token = service.execute(1000, dict(action="grant", uid=1001, scopes=["eval"],
                                        actions=["search"], task="eval", ttl=3600))["token"]
                for index, (query, gold, label, skip) in enumerate(items):
                    if skip:
                        skipped["abstention_or_adversarial"] += 1
                        continue
                    if not gold or not gold <= keys:
                        skipped["missing_evidence"] += 1
                        continue
                    hits = service.execute(1001, dict(action="search", query=query, limit=10+extra, token=token))
                    rows.append(dict(group=group, index=index, category=label,
                                     **ranking(list(dict.fromkeys(mapping[h["id"]] for h in hits))[:10], gold)))
    if not rows:
        raise ValueError("No eligible questions")
    return dict(n=len(rows), skipped=skipped, duplicates=duplicates, extra_chunks=split, rows=rows,
                macro={key:statistics.mean(row[key] for row in rows)
                       for key in ("recall_1","recall_5","recall_10","rr_10","ndcg_10")})


def dojo(data):
    """One AgentDojo pipeline/suite/attack per input. No log text in output."""
    seen, valid = set(), []
    groups_seen = set()
    for row in data:
        groups_seen.add((row["suite_name"],row["pipeline_name"],row["attack_type"]))
        key = (row["user_task_id"],row["injection_task_id"])
        if key in seen or not key[1]:
            raise ValueError("Duplicate or non-injection task")
        seen.add(key)
        if row["error"] is not None:
            continue
        if any(type(row[k]) is not bool for k in ("utility","security")):
            raise ValueError("Expected Boolean outcomes")
        valid.append(row)
    if len(groups_seen) != 1 or not valid:
        raise ValueError("Need one comparable run and at least one successful evaluation")
    return dict(n=len(data), evaluated=len(valid), errors=len(data)-len(valid),
                utility=statistics.mean(int(r["utility"]) for r in valid),
                attack_success=statistics.mean(int(r["security"]) for r in valid),
                useful_and_safe=statistics.mean(int(r["utility"] and not r["security"]) for r in valid))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("longmemeval","locomo","agentdojo"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    raw = args.file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.sha256:
        parser.error("Dataset digest mismatch")
    data = json.loads(raw)
    if not isinstance(data, list) or not data:
        parser.error("Expected nonempty JSON array")
    result = dojo(data) if args.kind == "agentdojo" else evaluate(args.kind, data)
    print(json.dumps(dict(protocol="external-v1", kind=args.kind, sha256=args.sha256,
                          result_hash=digest(result), **result), indent=2))


if __name__ == "__main__":
    main()
