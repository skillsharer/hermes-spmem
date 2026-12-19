"""OS-owned file/lock boundary. Windows uses native ACLs, never chmod as ACL."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import stat
import sys


def current_principal():
    if sys.platform == "win32":
        from . import windows_security
        return windows_security.current_sid()
    return os.getuid()


def privileged():
    if sys.platform == "win32":
        from . import windows_security
        return windows_security.privileged()
    return os.getuid() == 0 or os.geteuid() == 0


def private_directory(path: Path):
    if sys.platform == "win32":
        from . import windows_security
        windows_security.private_directory(path)
        return
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Vault requires an owner-only directory")


def private_file(path: Path):
    if sys.platform == "win32":
        from . import windows_security
        windows_security.private_file(path)
        return
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Expected owner-only regular file")


def create_private_file(path: Path):
    if sys.platform == "win32":
        from . import windows_security
        windows_security.create_private_file(path)
        return
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)


@contextmanager
def exclusive_file_lock(path: Path):
    if sys.platform == "win32":
        from . import windows_security
        with windows_security.exclusive_file_lock(path):
            yield
        return
    import fcntl
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        private_file(path)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Invalid lock ownership or mode")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def sync_directory(path: Path):
    # Windows does not offer a portable fsync(directory) contract. File contents
    # are flushed and no-overwrite publication is atomic; power loss durability
    # of the directory entry is not guaranteed there.
    if sys.platform == "win32":
        return
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
