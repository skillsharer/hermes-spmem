"""Real Windows kernel tests. Mandatory on hosted Windows runner."""
import sys
import unittest

@unittest.skipUnless(sys.platform == "win32", "Windows native APIs required")
class WindowsTests(unittest.TestCase):
    def test_pipe_owner_and_request(self):
        import tempfile
        from pathlib import Path
        import uuid
        import threading
        from local_memory.vault import Vault
        from local_memory.service import Service
        from local_memory.windows_security import current_sid, private_directory
        from local_memory.windows_pipe import WindowsServer, request
        owner = current_sid()
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)/"private"
            private_directory(directory)
            with Vault(directory/"vault.db", "synthetic-only-passphrase") as vault:
                name = uuid.uuid4().hex
                service = Service(vault, owner)
                with WindowsServer(name, service) as server:
                    result = []
                    def client():
                        try:
                            result.append(request(name, {"action":"list","principal":"S-1-5-18"}, owner_sid=owner))
                        except BaseException as exc:
                            result.append(exc)
                    worker = threading.Thread(target=client)
                    worker.start()
                    server.handle_request()
                    worker.join(20)
                    self.assertFalse(worker.is_alive())
                    self.assertEqual(len(result), 1)
                    if isinstance(result[0], BaseException):
                        raise result[0]
                    self.assertTrue(result[0]["ok"])
                    # Wrong expected owner must fail before any payload is sent.
                    result.clear()
                    def spoof():
                        try:
                            result.append(request(name, {"action":"list"}, owner_sid="S-1-5-21-99-99-99-1001"))
                        except BaseException as exc:
                            result.append(exc)
                    worker = threading.Thread(target=spoof)
                    worker.start()
                    server.handle_request()
                    worker.join(20)
                    self.assertFalse(worker.is_alive())
                    self.assertEqual(len(result), 1)
                    self.assertIsInstance(result[0], PermissionError)


    def test_permissive_directory_rejected(self):
        import tempfile
        from pathlib import Path
        from local_memory.windows_security import private_directory
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)/"inherited"
            directory.mkdir()
            with self.assertRaises(PermissionError):
                private_directory(directory)

    def test_pipe_name_is_local_and_no_instance_creation(self):
        from local_memory.windows_pipe import pipe_path, CLIENT_ACCESS
        self.assertTrue(pipe_path("abc").startswith("\\\\.\\pipe\\"))
        self.assertFalse(CLIENT_ACCESS & 4)
        for name in (r"\\server\pipe\bad", "x/y", ""):
            with self.assertRaises(ValueError):
                pipe_path(name)
