"""Conservative heuristic screen, not a complete PII or DLP detector."""
import re

_BLOCK = re.compile(
    r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|"
    r"\b(?:sk-[a-zA-Z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16})\b|"
    r"\b(?:api[_ -]?key|token|password|secret|seed phrase|private[_ -]?key)\s*[:=]\s*\S+|"
    r"\bBearer\s+[A-Za-z0-9._~+/-]{8,}|"
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|"
    r"(?:https?://)[^\s/@:]+:[^\s/@]+@",
    re.IGNORECASE,
)


def acceptable(text: str, max_chars: int) -> bool:
    return (isinstance(text, str) and 0 < len(text.strip()) <= max_chars
            and len(text) <= max_chars and not _BLOCK.search(text))
