"""Consume the pinned Hermes stream-json protocol without forwarding diagnostics."""
from __future__ import annotations

import json
import io
import re
import threading
from contextlib import redirect_stdout

from .service import MAX_CONTENT

MAX_LINE = 512_000
MAX_STREAM = 8_000_000


class ResultStream(io.TextIOBase):
    """Bounded text sink; discard all non-terminal events immediately."""
    encoding = "utf-8"
    errors = "strict"

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._buffer = ""
        self._size = 0
        self._started = False
        self._terminal = None
        self._invalid = False

    def _line(self, line):
        event = json.loads(line)
        if not isinstance(event, dict) or self._terminal is not None:
            raise ValueError("Invalid terminal protocol order")
        kind = event.get("type")
        if not self._started:
            if kind != "system" or event.get("subtype") != "init":
                raise ValueError("Missing initialization")
            self._started = True
        elif kind == "result":
            self._terminal = (event.get("exit_code"), event.get("text"), bool(event.get("error")))
        elif kind not in {"text", "tool_use", "tool_result"}:
            raise ValueError("Unexpected event")

    def write(self, text):
        with self._lock:
            if self._invalid:
                return len(text)
            try:
                self._size += len(text)
                if self._size > MAX_STREAM:
                    raise ValueError("Stream too large")
                self._buffer += text
                while "\n" in self._buffer:
                    line, self._buffer = self._buffer.split("\n", 1)
                    if len(line) > MAX_LINE:
                        raise ValueError("Event too large")
                    self._line(line)
                if len(self._buffer) > MAX_LINE:
                    raise ValueError("Event too large")
            except (TypeError, ValueError):
                self._invalid = True
                self._buffer = ""
                self._terminal = None
            return len(text)

    def flush(self):
        pass

    def writable(self):
        return True

    def isatty(self):
        return False

    def fileno(self):
        # Actual OS descriptor is already pointed to /dev/null by the runtime.
        return 1

    def final(self, process_code):
        with self._lock:
            if self._invalid or self._buffer or not self._terminal or type(process_code) is not int or process_code != 0:
                raise ValueError("Incomplete or failed Hermes result")
            code, text, error = self._terminal
            if type(code) is not int or code != 0 or error or not isinstance(text, str) or not text.strip() or len(text) > MAX_CONTENT:
                raise ValueError("Invalid Hermes result")
            text.encode("utf-8")
            return text


def run_and_deliver(hermes_main, client, **kwargs):
    """No plaintext output to stdout; persist only a successful terminal reply."""
    sink = ResultStream()
    with redirect_stdout(sink):
        try:
            hermes_main(**kwargs, output_format="stream-json")
            code = 0
        except SystemExit as exc:
            code = 0 if exc.code is None else exc.code
    content = sink.final(code)
    # Terminal failure or a missing commit acknowledgement fails the wrapper.
    receipt = client.call("deliver", content=content)
    if (not isinstance(receipt, dict) or receipt.get("status") != "delivered"
            or not isinstance(receipt.get("id"), str) or not re.fullmatch(r"[a-f0-9]{32}", receipt["id"])):
        raise ValueError("Missing delivery acknowledgement")
    return receipt
