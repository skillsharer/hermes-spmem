import json
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch

from local_memory import MemoryStore, PrivacyError
from local_memory.models import GGUFEmbedder, GGUFExtractor


class Extractor:
    def __init__(self):
        self.called = False

    def extract(self, user, assistant):
        self.called = True
        return ["Use bounded retries", "use bounded retries", "password: fake-secret", "one\ntwo"]


class Embedder:
    model_id = "synthetic-model-v1"

    def embed(self, text):
        return [1.0, 0.0] if "retry" in text or "backoff" in text else [0.0, 1.0]


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "memory.db"

    def test_explicit_approval_and_persistence(self):
        with MemoryStore(self.path) as store:
            with self.assertRaises(PermissionError):
                store.remember("Use bounded retries")
            self.assertEqual(store.list(), [])
            lesson = store.remember("Use bounded retries", approved=True)
            self.assertEqual(store.remember("  USE bounded retries ", approved=True), lesson)
        with MemoryStore(self.path) as store:
            self.assertEqual(store.list(), [lesson])
            self.assertEqual(store.search("bounded")[0].memory, lesson)
            self.assertEqual(store.search("galaxy"), [])

    def test_drafts_do_not_persist_and_screening_is_independent(self):
        extractor = Extractor()
        with MemoryStore(self.path) as store:
            drafts = store.propose("How do we retry?", "Use backoff with a limit SYNTHETIC_TURN_CANARY", extractor=extractor)
            self.assertTrue(extractor.called)
            self.assertEqual(drafts, ("Use bounded retries",))
            self.assertEqual(store.list(), [])
            store.remember(drafts[0], approved=True)
            with self.assertRaises(PrivacyError):
                store.remember("password: fake-secret", approved=True)
        data = self.path.read_bytes()
        self.assertNotIn(b"SYNTHETIC_TURN_CANARY", data)
        self.assertNotIn(b"fake-secret", data)

    def test_block_before_extractor(self):
        extractor = Extractor()
        with MemoryStore(":memory:") as store:
            for text in ["test@example.org", "Bearer abcdefgh1234", "password: fake", "my name is Alex",
                         "http://example.test", "my address is example", "/Users/test/project", "a\u200bb"]:
                with self.subTest(text=text):
                    with self.assertRaises(PrivacyError):
                        store.propose(text, "reply", extractor=extractor)
            self.assertFalse(extractor.called)

    def test_semantic_path_and_model_identity(self):
        with MemoryStore(self.path, embedder=Embedder()) as store:
            one = store.remember("Use retry limits", approved=True)
            store.remember("Use indexes", approved=True)
            self.assertEqual(store.search("backoff")[0].memory, one)
            self.assertEqual(len(store.search("backoff")), 1)
        with self.assertRaises(ValueError):
            MemoryStore(self.path)
        with MemoryStore(self.path, embedder=Embedder()) as store:
            self.assertEqual(store.search("backoff")[0].memory, one)

    def test_invalid_embedding_dimensions_and_values(self):
        encoder = Embedder()
        with MemoryStore(self.path, embedder=encoder) as store:
            store.remember("Use retry limits", approved=True)
            with patch.object(encoder, "embed", return_value=[1.0, 0.0, 1.0]):
                with self.assertRaises(ValueError):
                    store.remember("Use structured logging", approved=True)
                with self.assertRaises(ValueError):
                    store.search("retry")
            for bad in ([float("nan")], [0.0], [[1.0]], []):
                with patch.object(encoder, "embed", return_value=bad):
                    with self.assertRaises(ValueError):
                        store.remember("Test inputs", approved=True)
            self.assertEqual(len(store.list()), 1)

    def test_delete_and_clear(self):
        with MemoryStore(self.path) as store:
            first = store.remember("Use bounded retries", approved=True)
            store.remember("Test failure conditions", approved=True)
            self.assertTrue(store.forget(first.id))
            self.assertFalse(store.forget(first.id))
            self.assertEqual(store.search("retries"), [])
            self.assertEqual(store.clear(), 1)
        with MemoryStore(self.path) as store:
            self.assertEqual(store.list(), [])

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_private_permissions_and_symlinks(self):
        with MemoryStore(self.path):
            pass
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError):
            MemoryStore(self.path)
        self.path.chmod(0o600)
        link = self.path.with_name("link.db")
        link.symlink_to(self.path)
        with self.assertRaises(PermissionError):
            MemoryStore(link)

    def test_refuse_unrelated_database(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE unrelated (text TEXT)")
        self.path.chmod(0o600)
        with self.assertRaises(ValueError):
            MemoryStore(self.path)
        with sqlite3.connect(self.path) as db:
            self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE name='unrelated'").fetchone())

    def test_separate_databases(self):
        with MemoryStore(self.path) as a, MemoryStore(self.path.with_name("other.db")) as b:
            a.remember("Use bounded retries", approved=True)
            self.assertEqual(b.search("retries"), [])

    def test_offline_core(self):
        with patch.object(socket, "socket", side_effect=AssertionError("network prohibited")), \
             patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS prohibited")):
            with MemoryStore(self.path) as store:
                draft = store.propose("How to retry?", "Use backoff", extractor=Extractor())[0]
                remembered = store.remember(draft, approved=True)
                self.assertEqual(store.search("retries")[0].memory, remembered)
                self.assertTrue(store.forget(remembered.id))

    def test_synthetic_retrieval_benchmark(self):
        corpus = [("Bounded retries avoid cascading failure", "bounded failure"),
                  ("Database indexes improve lookup performance", "database lookup"),
                  ("Validate input schemas before processing", "input schemas"),
                  ("Batch inference requests to increase throughput", "batch throughput"),
                  ("Use version control for source changes", "version control")]
        with MemoryStore(self.path) as store:
            expected = [(store.remember(text, approved=True), query) for text, query in corpus]
            correct = sum(store.search(query, limit=1)[0].memory == lesson for lesson, query in expected)
            self.assertEqual(correct, len(expected))


class ModelTests(unittest.TestCase):
    def test_local_gguf_contract(self):
        class FakeLlama:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
            def create_chat_completion(self, **kwargs):
                return {"choices": [{"message": {"content": json.dumps({"lessons": ["Use bounded retries"]})}}]}
            def create_embedding(self, text):
                return {"data": [{"embedding": [1.0, 2.0]}]}
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "fake.gguf"
            path.write_bytes(b"GGUFsynthetic")
            with patch.dict("sys.modules", {"llama_cpp": types.SimpleNamespace(Llama=FakeLlama)}):
                with patch.object(socket, "socket", side_effect=AssertionError("network prohibited")):
                    extractor = GGUFExtractor(path)
                    embedder = GGUFEmbedder(path)
                    self.assertEqual(extractor.extract("retry?", "Use bounded retries"), ["Use bounded retries"])
                    self.assertEqual(embedder.embed("retry"), [1.0, 2.0])
                    self.assertTrue(embedder.model_id.startswith("gguf-sha256:"))
                    self.assertEqual(embedder._model.kwargs["model_path"], str(path.resolve()))
                    self.assertTrue(embedder._model.kwargs["embedding"])
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        GGUFExtractor(Path(root) / "missing.gguf")


if __name__ == "__main__":
    unittest.main()
