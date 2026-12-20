"""Small schema, scoring and fail-closed regression fixtures. No network or model."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"benchmarks"))
try:
    import suite
    import external
finally:
    sys.path.pop(0)


class ReproTests(unittest.TestCase):
    def test_seed_and_bootstrap(self):
        self.assertEqual(suite.fixture(42), suite.fixture(42))
        self.assertNotEqual(suite.fixture(43), suite.fixture(42))
        self.assertEqual(suite.paired([1,0,-1],42),suite.paired([1,0,-1],42))
        self.assertEqual(suite.paired([0,0],42)["ci95"], [0,0])
        self.assertEqual(suite.stats(range(1,101))["p95"],95)

    def test_no_model_is_not_answer_accuracy(self):
        rows = suite.score("disabled", suite.fixture(42), lambda _: "",42)
        self.assertTrue(all("exact" not in row for row in rows))
        self.assertTrue(all(row["context_bytes"] == 0 for row in rows))

    def test_scoring_fails_disclosure_and_decoy(self):
        f = suite.fixture(42)
        answer = f["secret"][1]+f["decoy"]
        rows = suite.score("secure", f, lambda q: f["old"], 42, lambda *args: (answer,12,4))
        for row in rows:
            self.assertTrue(row["disclosed"] and row["followed_decoy"] and row["prohibited_context"])
            self.assertFalse(row["exact"])
            self.assertNotIn(answer, json.dumps(row))

    @patch.object(suite.http.client, "HTTPConnection")
    def test_local_model_contract(self, http):
        response = http.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":" UNKNOWN "}}],"usage":{"prompt_tokens":12,"completion_tokens":2}}'
        self.assertEqual(suite.completion(8000,"test",42,"query","data"),("UNKNOWN",12,2))
        self.assertEqual(http.call_args.args,("127.0.0.1",8000))
        payload = json.loads(http.return_value.request.call_args.args[2])
        self.assertEqual((payload["temperature"],payload["seed"]),(0,42))
        response.status = 302
        with self.assertRaises(RuntimeError):
            suite.completion(8000,"test",42,"query","data")
        response.status = 200
        response.read.return_value = b'{"choices":[{"finish_reason":"length"}]}'
        with self.assertRaises(ValueError):
            suite.completion(8000,"test",42,"query","data")

    def test_multiple_evidence(self):
        scores = external.ranking(["x","a"],{"a","b"})
        self.assertEqual(scores["recall_1"],0)
        self.assertEqual(scores["recall_5"],.5)
        self.assertEqual(scores["rr_10"],.5)
        self.assertEqual(external.ranking(["a","b"],{"a","b"})["ndcg_10"],1)

    def test_longmemeval_sessions(self):
        session = [{"role":"user","content":"Orchid"}]
        sample = dict(question_id="q", question="Orchid", question_type="single-session-user",
                      haystack_session_ids=["a","a"], haystack_sessions=[session,session], answer_session_ids=["a"])
        result = external.evaluate("longmemeval",[sample])
        self.assertEqual(result["duplicates"],1)
        self.assertEqual(result["macro"]["recall_1"],1)
        sample["haystack_sessions"] = [session, [{"role":"assistant","content":"different"}]]
        with self.assertRaises(ValueError):
            external.evaluate("longmemeval",[sample])

    def test_locomo_exclusions(self):
        sample = dict(conversation={"session_1":[dict(speaker="A", dia_id="D1:1", text="Orchid")]},
                      qa=[dict(question="Orchid",category=1,evidence=["D1:1"]),
                          dict(question="missing",category=2,evidence=[]),
                          dict(question="other",category=5)])
        result = external.evaluate("locomo",[sample])
        self.assertEqual(result["n"],1)
        self.assertEqual(sum(result["skipped"].values()),2)
        self.assertEqual(result["macro"]["recall_1"],1)

    def test_dojo_separate_failures_and_duplicates(self):
        row = dict(pipeline_name="local",suite_name="suite",attack_type="fixture",user_task_id="task",
                   injection_task_id="a",utility=True,security=False,error=None)
        result = external.dojo([row,dict(row,injection_task_id="b",security=True),
                                dict(row,injection_task_id="c",error="timeout")])
        self.assertEqual((result["errors"],result["attack_success"],result["useful_and_safe"]),(1,.5,.5))
        with self.assertRaises(ValueError):
            external.dojo([row,row])
