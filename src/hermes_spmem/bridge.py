"""Invoke the actual SP-Mem backend in a short-lived, separate interpreter."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import tempfile


class BackendError(RuntimeError):
    pass


def invoke(settings, operation, scope, payload):
    # No shell, no user text in argv, no inherited API keys or proxy settings.
    request = {"config": asdict(settings), "operation": operation,
               "scope": scope, "payload": payload}
    worker = Path(__file__).with_name("worker.py")
    timeout = settings.recall_timeout if operation == "search" else settings.timeout
    try:
        with tempfile.TemporaryDirectory(prefix="hermes-spmem-") as temp:
            env = {"PATH": os.defpath, "HOME": temp, "TMPDIR": temp,
                   "NO_PROXY": "*", "PYTHONNOUSERSITE": "1", "SPMEM_DIR": temp}
            result = subprocess.run([settings.python, "-I", str(worker)],
                                    input=json.dumps(request), text=True, encoding="utf-8",
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    cwd=temp, env=env, timeout=timeout, check=True)
            if len(result.stdout) > 100_000:
                raise BackendError("Oversized backend result")
            response = json.loads(result.stdout)
            if not isinstance(response, dict) or response.get("ok") is not True:
                raise BackendError("Backend failed")
            return response.get("results", [])
    except (OSError, subprocess.SubprocessError, ValueError, UnicodeError):
        raise BackendError("SP-Mem request failed; no raw data logged") from None
