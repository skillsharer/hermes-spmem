"""Authenticated local-only Windows named-pipe transport. No TCP fallback."""
from __future__ import annotations

import json
import os
import re
import struct
import time

import pywintypes
import win32api
import win32con
import win32event
import win32file
import win32pipe
import win32security
import winerror

from .diagnostics import report
from .windows_security import canonical_sid, current_sid, security_attributes, sid_string, closing_handle

MAX_REQUEST = 512_000
MAX_RESPONSE = 16_000_000
# FILE_READ_DATA | FILE_WRITE_DATA | READ_CONTROL | SYNCHRONIZE.
# Do NOT grant GENERIC_WRITE / FILE_CREATE_PIPE_INSTANCE to task principals.
CLIENT_ACCESS = 0x00120003
FIRST_INSTANCE = 0x00080000
REJECT_REMOTE = 0x00000008
SQOS_IDENTIFICATION = 0x00110000  # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION


def pipe_path(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", name):
        raise ValueError("Invalid local pipe name")
    return "\\\\.\\pipe\\local-memory-" + name


def _overlapped():
    ov = pywintypes.OVERLAPPED()
    ov.hEvent = win32event.CreateEvent(None, True, False, None)
    return ov


def _finish(handle, ov, deadline):
    remaining = max(0, int((deadline - time.monotonic()) * 1000))
    if win32event.WaitForSingleObject(ov.hEvent, remaining) != win32event.WAIT_OBJECT_0:
        # Cancel and drain before releasing OVERLAPPED or its buffers.
        try:
            win32file.CancelIo(handle)
        finally:
            try:
                win32file.GetOverlappedResult(handle, ov, True)
            except pywintypes.error:
                pass
        raise TimeoutError("Pipe operation timed out")
    return win32file.GetOverlappedResult(handle, ov, False)


def _read_exact(handle, length, deadline):
    result = bytearray()
    while len(result) < length:
        ov = _overlapped()
        try:
            buf = win32file.AllocateReadBuffer(min(length - len(result), 64 * 1024))
            status, received = win32file.ReadFile(handle, buf, ov)
            if status not in (0, winerror.ERROR_IO_PENDING):
                raise OSError("Pipe read failed")
            count = _finish(handle, ov, deadline)
            if not count:
                raise EOFError("Pipe closed")
            result.extend(bytes(received)[:count])
        finally:
            ov.hEvent.Close()
    return bytes(result)


def _write(handle, data, deadline):
    while data:
        ov = _overlapped()
        try:
            chunk = data[:64 * 1024]
            status, _ = win32file.WriteFile(handle, chunk, ov)
            if status not in (0, winerror.ERROR_IO_PENDING):
                raise OSError("Pipe write failed")
            count = _finish(handle, ov, deadline)
            if not count:
                raise EOFError("Pipe closed")
            data = data[count:]
        finally:
            ov.hEvent.Close()


def _receive(handle, maximum, deadline):
    length = struct.unpack("!I", _read_exact(handle, 4, deadline))[0]
    if not 1 <= length <= maximum:
        raise ValueError("Invalid frame")
    return json.loads(_read_exact(handle, length, deadline))


def _send(handle, payload, maximum, deadline):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if not 1 <= len(data) <= maximum:
        raise ValueError("Invalid frame")
    _write(handle, struct.pack("!I", len(data)) + data, deadline)


def _client_sid(handle):
    # Only after reading client bytes. Impersonate at identification level,
    # query TokenUser, then revert BEFORE invoking any vault operation.
    win32security.ImpersonateNamedPipeClient(handle)
    try:
        with closing_handle(win32security.OpenThreadToken(win32api.GetCurrentThread(), win32con.TOKEN_QUERY, True)) as token:
            return canonical_sid(sid_string(win32security.GetTokenInformation(token, win32security.TokenUser)[0]))
    finally:
        try:
            win32security.RevertToSelf()
        except BaseException:
            # Never operate the vault under a client's impersonation token.
            os._exit(1)


class WindowsServer:
    def __init__(self, name, service, *, allowed_sids=(), verbose=False):
        self.verbose = verbose
        owner = canonical_sid(current_sid())
        if service.owner_uid != owner:
            raise PermissionError("Service owner must match process SID")
        clients = {canonical_sid(sid) for sid in allowed_sids}
        if len(clients) > 64:
            raise ValueError("Too many client identities")
        clients.discard(owner)
        self.allowed = clients | {owner}
        self.service = service
        sddl = f"O:{owner}D:P(A;;GA;;;{owner})(A;;GA;;;SY)"
        sddl += "".join(f"(A;;0x{CLIENT_ACCESS:08x};;;{sid})" for sid in sorted(clients))
        self.handle = win32pipe.CreateNamedPipe(pipe_path(name),
            win32pipe.PIPE_ACCESS_DUPLEX | win32con.FILE_FLAG_OVERLAPPED | FIRST_INSTANCE,
            win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE | win32pipe.PIPE_WAIT | REJECT_REMOTE,
            1, 64*1024, 64*1024, 1000, security_attributes(sddl))

    def handle_request(self):
        ov = _overlapped()
        try:
            try:
                status = win32pipe.ConnectNamedPipe(self.handle, ov)
                if status == winerror.ERROR_IO_PENDING:
                    _finish(self.handle, ov, time.monotonic() + 1)
                elif status not in (0, None, winerror.ERROR_PIPE_CONNECTED):
                    raise OSError("Pipe connection failed")
            except pywintypes.error as exc:
                if exc.winerror in (winerror.ERROR_NO_DATA, winerror.ERROR_PIPE_NOT_CONNECTED):
                    try:
                        win32pipe.DisconnectNamedPipe(self.handle)
                    except pywintypes.error:
                        pass
                    return
                if exc.winerror != winerror.ERROR_PIPE_CONNECTED:
                    raise
        except TimeoutError:
            try:
                win32pipe.DisconnectNamedPipe(self.handle)
            except pywintypes.error:
                pass
            return
        finally:
            ov.hEvent.Close()
        try:
            deadline = time.monotonic() + 5
            try:
                payload = _receive(self.handle, MAX_REQUEST, deadline)
                sid = _client_sid(self.handle)
                if sid not in self.allowed:
                    raise PermissionError("Denied")
                result = self.service.execute(sid, payload)
                response = {"ok": True, "result": result}
            except Exception as exc:
                report(self.verbose, exc)
                response = {"ok": False, "error": "request denied or invalid"}
            _send(self.handle, response, MAX_RESPONSE, time.monotonic() + 5)
            # Do not disconnect until the client has consumed queued bytes:
            # client sends one-byte acknowledgement after reading response.
            _read_exact(self.handle, 1, time.monotonic() + 2)
        except (OSError, EOFError, ValueError, pywintypes.error) as exc:
            report(self.verbose, exc)
        finally:
            try:
                win32pipe.DisconnectNamedPipe(self.handle)
            except pywintypes.error:
                pass

    def serve_forever(self):
        while True:
            self.handle_request()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.handle.Close()


def request(name, payload, *, owner_sid):
    expected = canonical_sid(owner_sid)
    path = pipe_path(name)
    win32pipe.WaitNamedPipe(path, 3000)
    with closing_handle(win32file.CreateFile(path, CLIENT_ACCESS, 0, None, win32con.OPEN_EXISTING,
                             win32con.FILE_FLAG_OVERLAPPED | SQOS_IDENTIFICATION, None)) as handle:
        # Authenticate server ownership from the actual connected pipe handle.
        # Non-admin attackers cannot assign a different principal as owner.
        sd = win32security.GetSecurityInfo(handle, win32security.SE_KERNEL_OBJECT,
                                           win32security.OWNER_SECURITY_INFORMATION)
        if sid_string(sd.GetSecurityDescriptorOwner()) != expected:
            raise PermissionError("Unexpected pipe owner")
        _send(handle, payload, MAX_REQUEST, time.monotonic() + 5)
        response = _receive(handle, MAX_RESPONSE, time.monotonic() + 15)
        _write(handle, b"\x01", time.monotonic()+2)
        return response
