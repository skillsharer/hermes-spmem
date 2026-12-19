"""Native Windows identity and NTFS ACL enforcement (pywin32, Windows only)."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import stat

import pywintypes
import win32api
import win32con
import win32file
import win32security

SYSTEM = "S-1-5-18"
ADMINS = "S-1-5-32-544"
SE_DACL_PROTECTED = 0x1000


@contextmanager
def closing_handle(handle):
    try:
        yield handle
    finally:
        handle.Close()


def sid_string(sid):
    return win32security.ConvertSidToStringSid(sid)


def canonical_sid(value):
    if not isinstance(value, str) or not value.startswith("S-1-") or len(value) > 184:
        raise ValueError("Invalid SID")
    canonical = sid_string(win32security.ConvertStringSidToSid(value))
    if canonical != value:
        raise ValueError("Noncanonical SID")
    return canonical


def current_sid():
    with closing_handle(win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)) as token:
        return sid_string(win32security.GetTokenInformation(token, win32security.TokenUser)[0])


def privileged():
    with closing_handle(win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)) as token:
        user = sid_string(win32security.GetTokenInformation(token, win32security.TokenUser)[0])
        groups = win32security.GetTokenInformation(token, win32security.TokenGroups)
        return user == SYSTEM or any(sid_string(sid) == ADMINS for sid, _ in groups)


def security_attributes(sddl):
    attrs = pywintypes.SECURITY_ATTRIBUTES()
    attrs.bInheritHandle = False
    attrs.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(sddl, 1)
    return attrs


def _local_ntfs(path: Path):
    path = Path(path).absolute()
    # Disallow UNC/device paths, streams, parent traversal and alias components.
    if len(path.drive) != 2 or path.drive[1] != ":" or any(
        item in (".", "..") or ":" in item or item.endswith((" ", "."))
        for item in path.parts[1:]
    ):
        raise PermissionError("Use a normal absolute local NTFS path")
    if win32file.GetDriveType(path.anchor) != 3:  # DRIVE_FIXED
        raise PermissionError("Local fixed drive required")
    if win32api.GetVolumeInformation(path.anchor)[4].upper() != "NTFS":
        raise PermissionError("NTFS required")
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PermissionError("Reparse points are not allowed")
    return path


def _validate_descriptor(sd, *, directory):
    owner = current_sid()
    if sid_string(sd.GetSecurityDescriptorOwner()) != owner:
        raise PermissionError("Unexpected NTFS owner")
    control, _ = sd.GetSecurityDescriptorControl()
    if directory and not control & SE_DACL_PROTECTED:
        raise PermissionError("Vault directory DACL must be protected")
    acl = sd.GetSecurityDescriptorDacl()
    if acl is None or not acl.GetAceCount():
        raise PermissionError("Missing or empty DACL")
    for i in range(acl.GetAceCount()):
        ace = acl.GetAce(i)
        if len(ace) != 3 or ace[0][0] != win32security.ACCESS_ALLOWED_ACE_TYPE or sid_string(ace[2]) not in {owner, SYSTEM}:
            raise PermissionError("Vault ACL includes an unexpected principal or ACE")


def _validate_path(path, *, directory):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode):
        raise PermissionError("Unexpected filesystem object")
    sd = win32security.GetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION)
    _validate_descriptor(sd, directory=directory)


def private_directory(path):
    path = _local_ntfs(path)
    if not path.exists():
        # Require a pre-existing, trusted parent; protected DACL at creation,
        # not a temporary permissive directory followed by ACL repair.
        if not path.parent.is_dir():
            raise FileNotFoundError("Create trusted parent directory first")
        owner = current_sid()
        attrs = security_attributes(f"O:{owner}D:P(A;OICI;FA;;;{owner})(A;OICI;FA;;;SY)")
        win32file.CreateDirectory(str(path), attrs)
    _validate_path(path, directory=True)


def private_file(path):
    path = _local_ntfs(path)
    _validate_path(path, directory=False)


def _file_attributes():
    owner = current_sid()
    return security_attributes(f"O:{owner}D:P(A;;FA;;;{owner})(A;;FA;;;SY)")


def create_private_file(path):
    path = _local_ntfs(path)
    try:
        with closing_handle(win32file.CreateFile(str(path), win32con.GENERIC_WRITE, 0,
            _file_attributes(), win32con.CREATE_NEW, win32con.FILE_ATTRIBUTE_NORMAL, None)):
            pass
    except pywintypes.error as exc:
        if exc.winerror in (80, 183):
            raise FileExistsError(str(path)) from None
        raise


@contextmanager
def exclusive_file_lock(path):
    path = _local_ntfs(path)
    try:
        # Share mode zero is a kernel-enforced exclusive open, released on exit.
        with closing_handle(win32file.CreateFile(str(path), win32con.GENERIC_READ | win32con.GENERIC_WRITE,
            0, _file_attributes(), win32con.OPEN_ALWAYS, win32con.FILE_FLAG_OPEN_REPARSE_POINT, None)) as handle:
            sd = win32security.GetSecurityInfo(handle, win32security.SE_FILE_OBJECT,
                win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION)
            _validate_descriptor(sd, directory=False)
            yield
    except pywintypes.error as exc:
        if exc.winerror in (32, 33):
            raise BlockingIOError("Vault is locked") from None
        raise
