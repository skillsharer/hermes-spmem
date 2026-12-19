"""Authenticated local POSIX peer identity. Do not trust caller-supplied UID."""
import ctypes
import os
import socket
import struct
import sys


def peer_uid(connection: socket.socket) -> int:
    if sys.platform.startswith("linux") and hasattr(socket, "SO_PEERCRED"):
        _, uid, _ = struct.unpack("iII", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return uid
    if sys.platform == "darwin":
        # Darwin uid_t/gid_t are unsigned 32-bit values; getpeereid obtains
        # effective credentials from the connected local socket via libc.
        getpeereid = ctypes.CDLL(None, use_errno=True).getpeereid
        getpeereid.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]
        getpeereid.restype = ctypes.c_int
        uid, gid = ctypes.c_uint32(), ctypes.c_uint32()
        if getpeereid(connection.fileno(), ctypes.byref(uid), ctypes.byref(gid)) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        return uid.value
    raise RuntimeError("No authenticated local transport for this platform")


def supported():
    return sys.platform == "darwin" or (sys.platform.startswith("linux") and hasattr(socket, "SO_PEERCRED"))
