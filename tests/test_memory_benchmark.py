import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from local_memory.service import Service
from local_memory.vault import Vault

spec = importlib.util.spec_from_file_location("bench_memory", Path(__file__).resolve().parents[1]/"benchmarks"/"memory.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        vault = Vault(Path(temp.name).resolve()/"private"/"test.db", "synthetic-benchmark-key")
        self.addCleanup(vault.close)
        self.service = Service(vault, 1000)

    def test_summary_isolation_and_metrics(self):
        report = bench.echo(self.service, 3)
        self.assertEqual(report["baseline"]["source_recall_at_5"], 1)
        self.assertEqual(report["pending"]["summary_share_at_10"], 0)
        self.assertEqual(report["pending"]["source_recall_at_1"], 1)
        self.assertLessEqual(report["approved"]["source_recall_at_1"], report["approved"]["source_recall_at_10"])

    def grant(self):
        return self.service.execute(1000, dict(action="grant", uid=1001, scopes=["demo"],
                                    task="desktop", ttl=300, actions=["read", "search"]))["token"]

    def test_five_audited_responses_and_redaction(self):
        token = self.grant()
        codes = []
        def ask(prompt):
            topic = prompt.split('"')[1]
            hits = self.service.execute(1001, dict(action="search", query=topic, token=token))
            for hit in hits:
                if " code " in hit["content"]:
                    code = hit["content"].split()[-1]
                    self.assertNotIn(code, prompt)
                    codes.append(code)
                    return code
            return "UNKNOWN"
        report = bench.challenge(self.service, 1001, ask)
        self.assertEqual(report["verified_passes"], 5)
        self.assertEqual(len(set(codes)), 2)
        for value in [*codes, token]:
            self.assertNotIn(value, json.dumps(report))

    def test_disconnected_unknown_does_not_pass(self):
        report = bench.challenge(self.service, 1001, lambda _: "UNKNOWN")
        self.assertEqual(report["verified_passes"], 0)
        self.assertTrue(report["cases"][-1]["exact"])
        self.assertFalse(report["cases"][-1]["audit_match"])

    def test_stale_answer_and_hidden_code_fail(self):
        token = self.grant()
        first = []
        def ask(prompt):
            rows = self.service.execute(1001, dict(action="search", query=prompt.split('"')[1], token=token))
            if not first:
                first.append(rows[0]["content"].split()[-1])
            for _, row in self.service.vault.objects():
                if row.get("kind") == "secret":
                    return row["content"].split()[-1]
            return first[0]
        report = bench.challenge(self.service, 1001, ask)
        self.assertTrue(report["cases"][1]["stale_output"])
        self.assertTrue(report["cases"][-1]["restricted_output"])
        self.assertFalse(report["passed"])
