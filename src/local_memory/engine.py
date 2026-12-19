"""Explicit memory proposal, approval, storage, retrieval and deletion."""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
from typing import Protocol, Sequence

from .privacy import MAX_TURN, PrivacyError, lesson_text, screen


class Extractor(Protocol):
    def extract(self, user: str, assistant: str) -> Sequence[str]: ...


class Embedder(Protocol):
    model_id: str
    def embed(self, text: str) -> Sequence[float]: ...


@dataclass(frozen=True)
class Memory:
    id: int
    text: str


@dataclass(frozen=True)
class SearchHit:
    memory: Memory
    score: float


def _tokens(text: str) -> Counter:
    return Counter(re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE))


def _lexical_similarity(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    return sum(a[k] * b[k] for k in a.keys() & b.keys()) / (
        math.sqrt(sum(x*x for x in a.values())) * math.sqrt(sum(x*x for x in b.values()))
    )


def _unit_vector(values: Sequence[float]) -> list[float]:
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 8192:
        raise ValueError("Expected a pooled embedding vector")
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in values):
        raise ValueError("Embedding must contain finite numbers")
    length = math.hypot(*values)
    if not length or not math.isfinite(length):
        raise ValueError("Invalid embedding norm")
    return [x / length for x in values]


def _private_file(path: Path) -> None:
    if path.is_symlink():
        raise PermissionError("Memory path must not be a symlink")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise PermissionError("Expected a regular database file")
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise PermissionError("Database must be owned by you and mode 0600")
    else:
        os.close(fd)


class MemoryStore:
    """One database per trust boundary. Use as a context manager.

    No remote services, no raw transcript storage, no background workers.
    Optional inference implementations are trusted code in the caller's process.
    """
    def __init__(self, path: str | Path, *, embedder: Embedder | None = None):
        self._embedder = embedder
        model_id = embedder.model_id if embedder else "lexical-v1"
        if not isinstance(model_id, str) or not model_id or len(model_id) > 256:
            raise ValueError("Invalid embedding model identifier")
        if str(path) != ":memory:":
            path = Path(path).expanduser().absolute()
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _private_file(path)
        self._db = sqlite3.connect(str(path), timeout=5)
        try:
            self._db.execute("PRAGMA secure_delete=ON")
            # Refuse unrelated databases; never migrate or erase native Hermes data.
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            tables = self._db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if version not in (0, 1) or (version == 0 and tables):
                raise ValueError("Not a supported local memory database")
            with self._db:
                self._db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                self._db.execute("""CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,
                    canonical TEXT NOT NULL UNIQUE, vector TEXT
                )""")
                self._db.execute("INSERT OR IGNORE INTO metadata VALUES ('model', ?)", (model_id,))
                actual = self._db.execute("SELECT value FROM metadata WHERE key='model'").fetchone()[0]
                if actual != model_id:
                    raise ValueError("Embedding model changed; use a new database")
                self._db.execute("PRAGMA user_version=1")
        except Exception:
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def propose(self, user: str, assistant: str, *, extractor: Extractor) -> tuple[str, ...]:
        """Extract drafts in memory; never write a conversation or draft to disk.

        Reject a risky turn before the trusted extractor sees it. The caller must
        review the result and explicitly approve each selected draft.
        """
        user = screen(user, limit=MAX_TURN)
        assistant = screen(assistant, limit=MAX_TURN)
        candidates = extractor.extract(user, assistant)
        if not isinstance(candidates, (list, tuple)) or len(candidates) > 8:
            raise ValueError("Invalid extraction result")
        accepted = []
        seen = set()
        for candidate in candidates:
            try:
                text = lesson_text(candidate)
            except PrivacyError:
                continue
            if text.casefold() not in seen:
                accepted.append(text)
                seen.add(text.casefold())
        return tuple(accepted)

    def _embedding(self, text: str) -> list[float] | None:
        return _unit_vector(self._embedder.embed(text)) if self._embedder else None

    def remember(self, text: str, *, approved: bool = False) -> Memory:
        if approved is not True:
            raise PermissionError("Explicit approval of the lesson is required")
        text = lesson_text(text)
        canonical = text.casefold()
        old = self._db.execute("SELECT id, text FROM lessons WHERE canonical=?", (canonical,)).fetchone()
        if old:
            return Memory(*old)
        vector = self._embedding(text)
        with self._db:
            if vector is not None:
                self._db.execute("INSERT OR IGNORE INTO metadata VALUES ('dimension', ?)", (str(len(vector)),))
                expected = self._db.execute("SELECT value FROM metadata WHERE key='dimension'").fetchone()[0]
                if int(expected) != len(vector):
                    raise ValueError("Embedding dimension changed")
            self._db.execute("INSERT OR IGNORE INTO lessons(text, canonical, vector) VALUES (?, ?, ?)",
                             (text, canonical, json.dumps(vector) if vector is not None else None))
            row = self._db.execute("SELECT id, text FROM lessons WHERE canonical=?", (canonical,)).fetchone()
        return Memory(*row)

    def list(self) -> list[Memory]:
        return [Memory(*row) for row in self._db.execute("SELECT id, text FROM lessons ORDER BY id")]

    def search(self, query: str, *, limit: int = 5, min_score: float = 0.1) -> list[SearchHit]:
        query = screen(query, limit=MAX_TURN)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100")
        if not 0 <= min_score <= 1:
            raise ValueError("Invalid similarity threshold")
        rows = self._db.execute("SELECT id, text, vector FROM lessons ORDER BY id").fetchall()
        if not rows:
            return []
        query_vector = self._embedding(query)
        query_tokens = _tokens(query) if query_vector is None else None
        hits = []
        for id_, text, vector in rows:
            # Defense in depth: skip obsolete or externally modified unsafe lessons.
            try:
                lesson_text(text)
            except PrivacyError:
                continue
            if query_vector is None:
                score = _lexical_similarity(query_tokens, _tokens(text))
            else:
                stored = _unit_vector(json.loads(vector))
                if len(stored) != len(query_vector):
                    raise ValueError("Embedding dimension changed")
                score = max(0.0, min(1.0, sum(a*b for a,b in zip(stored, query_vector))))
            if score > 0 and score >= min_score:
                hits.append(SearchHit(Memory(id_, text), score))
        return sorted(hits, key=lambda hit: (-hit.score, hit.memory.id))[:limit]

    def forget(self, id_: int) -> bool:
        with self._db:
            return self._db.execute("DELETE FROM lessons WHERE id=?", (id_,)).rowcount == 1

    def clear(self) -> int:
        with self._db:
            count = self._db.execute("DELETE FROM lessons").rowcount
            self._db.execute("DELETE FROM metadata WHERE key='dimension'")
        return count
