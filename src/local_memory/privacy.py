"""Best-effort screening. This is not a DLP or anonymization guarantee."""
import re
import unicodedata

MAX_LESSON = 512
MAX_TURN = 12000

_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:sk-[\w-]{12,}|gh[pousr]_[\w]{12,}|AKIA[A-Z0-9]{16})\b|"
    r"\b(?:api[ _-]?key|token|password|secret|seed phrase|private[ _-]?key|jelszó)\s*[:=]\s*\S+|"
    r"\bBearer\s+[A-Za-z0-9._~+/-]{8,}|"
    r"\b[\w.%+-]+@[\w.-]+\.[A-Za-z]{2,}\b|"
    r"https?://|\b(?:\d{1,3}\.){3}\d{1,3}\b|"
    r"(?:\+\d[\d ()-]{7,}\d)|"
    r"\b(?:\d[ -]?){12,19}\b|"
    r"(?:^|\s)(?:/Users/|/home/|[A-Za-z]:\\)|"
    r"\b(?:my name is|i live at|my address is|my phone number is|my salary is|nevem|lakcímem)\b",
    re.IGNORECASE,
)


class PrivacyError(ValueError):
    """A rejected value; exception messages must never include its content."""


def screen(text: str, *, limit: int) -> str:
    if not isinstance(text, str) or not text.strip() or len(text) > limit:
        raise PrivacyError("Invalid or oversized memory input")
    text = unicodedata.normalize("NFKC", text)
    if len(text) > limit or any(unicodedata.category(c) in {"Cf", "Cc"} and c not in "\n\r\t" for c in text):
        raise PrivacyError("Unsupported characters in memory input")
    if _BLOCK.search(text):
        raise PrivacyError("Potential private information detected")
    return text


def lesson_text(text: str) -> str:
    text = screen(text, limit=MAX_LESSON)
    if "\n" in text or "\r" in text:
        raise PrivacyError("A lesson must be one concise line")
    return " ".join(text.split())
