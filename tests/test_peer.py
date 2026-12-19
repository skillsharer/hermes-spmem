import ctypes
import socket
import struct
import unittest
from unittest.mock import Mock, patch

from local_memory.peer import peer_uid

class PeerTests(unittest.TestCase):
    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED"), "Linux socket constant")
    def test_linux_uses_kernel_credentials(self):
        conn = Mock()
        conn.getsockopt.return_value = struct.pack("iII", 300, 1001, 1002)
        with patch("local_memory.peer.sys.platform", "linux"):
            self.assertEqual(peer_uid(conn), 1001)
        conn.getsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)

    def test_darwin_interface_uses_kernel_result(self):
        conn = Mock()
        conn.fileno.return_value = 5
        lib = Mock()
        def credentials(fd, uid, gid):
            self.assertEqual(fd, 5)
            ctypes.cast(uid, ctypes.POINTER(ctypes.c_uint32))[0] = 501
            ctypes.cast(gid, ctypes.POINTER(ctypes.c_uint32))[0] = 20
            return 0
        lib.getpeereid.side_effect = credentials
        with patch("local_memory.peer.sys.platform", "darwin"), patch("local_memory.peer.ctypes.CDLL", return_value=lib):
            self.assertEqual(peer_uid(conn), 501)
            lib.getpeereid.side_effect = None
            lib.getpeereid.return_value = -1
            with self.assertRaises(OSError):
                peer_uid(conn)

    def test_unsupported_platform_fails_closed(self):
        with patch("local_memory.peer.sys.platform", "win32"):
            with self.assertRaises(RuntimeError):
                peer_uid(Mock())
