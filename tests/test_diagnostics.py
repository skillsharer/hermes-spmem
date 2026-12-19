import io
import json
import sqlite3
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, patch

from local_memory import ipc


class DiagnosticTests(unittest.TestCase):
    def request(self, error, verbose):
        handler = object.__new__(ipc.Handler)
        handler.connection = Mock()
        handler.rfile = io.BytesIO(b'{"token":"private-token","content":"private-text"}\n')
        handler.wfile = io.BytesIO()
        handler.server = Mock(verbose=verbose)
        handler.server.service.execute.side_effect = error
        output = io.StringIO()
        with patch.object(ipc, "peer_uid", return_value=1001), redirect_stderr(output):
            handler.handle()
        return json.loads(handler.wfile.getvalue()), output.getvalue()

    def test_sqlite_details_are_operator_only(self):
        for verbose in (False, True):
            response, logs = self.request(sqlite3.ProgrammingError("private-path"), verbose)
            self.assertEqual(response, {"ok":False, "error":"service failure"})
            if verbose:
                self.assertRegex(logs, r"^local-memory \[sqlite-programming\] ipc.py:\d+\n$")
            else:
                self.assertEqual(logs, "")

    def test_denial_never_formats_exception(self):
        class SensitiveError(PermissionError):
            def __str__(self):
                raise AssertionError("Never stringify request errors")
        response, logs = self.request(SensitiveError("private-key"), True)
        self.assertEqual(response, {"ok":False, "error":"request denied or invalid"})
        self.assertRegex(logs, r"^local-memory \[permission\] ipc.py:\d+\n$")

    def test_socketserver_fallback_is_redacted(self):
        output = io.StringIO()
        with redirect_stderr(output):
            try:
                raise RuntimeError("sensitive exception")
            except RuntimeError:
                ipc.Server.handle_error(Mock(verbose=True), None, "private-client")
        self.assertEqual(output.getvalue(), "local-memory [runtime] outside service\n")

    def test_startup_error_omits_path_and_password(self):
        args = ["local-memory", "serve", "--db", "private-db", "--verbose"]
        args.extend(["--pipe", "trial"] if ipc.sys.platform == "win32" else ["--socket", "/private-socket"])
        output = io.StringIO()
        with patch("sys.argv", args), patch.object(ipc, "privileged", return_value=False), \
                patch.object(ipc, "prompt_password", return_value="private-password"), \
                patch.object(ipc, "vault_lock", side_effect=PermissionError("private-db")), redirect_stderr(output):
            self.assertEqual(ipc.main(), 1)
        self.assertIn("[permission] ipc.py:", output.getvalue())
        self.assertNotIn("private", output.getvalue())
