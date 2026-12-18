"""Profile-scoped configuration; reject remote endpoints and unsafe defaults."""
from dataclasses import dataclass
import ipaddress
import json
from pathlib import Path
from urllib.parse import urlsplit


def loopback_url(value: str) -> str:
    url = urlsplit(value)
    if (url.scheme not in {"http", "https"} or not url.hostname or
            url.username or url.password or url.query or url.fragment):
        raise ValueError("Expected a loopback HTTP(S) URL")
    try:
        if not ipaddress.ip_address(url.hostname).is_loopback:
            raise ValueError
    except ValueError:
        raise ValueError("Use a literal loopback IP, not a remote host or hostname") from None
    if not url.port:
        raise ValueError("Explicit endpoint port required")
    return value.rstrip("/")


@dataclass(frozen=True)
class Settings:
    python: str
    source: str
    chat_url: str
    chat_model: str
    embedding_url: str
    embedding_model: str
    embedding_dims: int
    qdrant_url: str
    recall_limit: int = 5
    timeout: int = 60
    recall_timeout: int = 8
    max_chars: int = 12000

    @classmethod
    def load(cls, home: Path):
        data = json.loads((home / "spmem.json").read_text(encoding="utf-8"))
        if data.pop("enabled", False) is not True:
            raise ValueError("SP-Mem must be explicitly enabled")
        cfg = cls(**data)
        for path in (cfg.python, cfg.source):
            if not Path(path).is_absolute():
                raise ValueError("Absolute backend paths required")
        if not Path(cfg.python).is_file() or not (Path(cfg.source) / "spmem_memory" / "__init__.py").is_file():
            raise ValueError("SP-Mem Python interpreter/source not found")
        for url in (cfg.chat_url, cfg.embedding_url, cfg.qdrant_url):
            loopback_url(url)
        for value, maximum in ((cfg.embedding_dims, 16384), (cfg.recall_limit, 20),
                               (cfg.timeout, 300), (cfg.recall_timeout, 60), (cfg.max_chars, 64000)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError("Invalid numeric setting")
        if not cfg.chat_model.strip() or not cfg.embedding_model.strip():
            raise ValueError("Explicit local model names required")
        return cfg
