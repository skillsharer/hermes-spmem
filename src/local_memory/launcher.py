"""Trusted Linux administrator launcher using systemd, not a custom sandbox.

Install the launcher and its Python environment as root-owned, non-writable
software. Never expose this command or sudo access to the agent.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys

if sys.platform != "win32":
    import fcntl
    import grp
    import pwd
import subprocess
import tempfile
import uuid

from .service import namespace, string

SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
RUNTIME = Path("/run/local-memory-launcher")
SOCKET_IN_TASK = "/run/local-memory/vault.sock"
CLEAN_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}


def trusted_path(path: Path, *, owners: set[int], expected: str) -> Path:
    """Reject symlinks, writable ancestors and systemd property metacharacters."""
    path = Path(path)
    if not path.is_absolute() or not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path)) or ".." in path.parts:
        raise ValueError("Unsafe path")
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        if (info.st_uid not in owners or stat.S_ISLNK(info.st_mode)
                or (info.st_mode & 0o022 and not (item == path and expected == "socket"))):
            raise PermissionError("Untrusted path ownership/mode")
        if item != path and not stat.S_ISDIR(info.st_mode):
            raise PermissionError("Invalid ancestor")
    if expected == "directory" and not stat.S_ISDIR(info.st_mode):
        raise ValueError("Expected directory")
    if expected == "socket" and not stat.S_ISSOCK(info.st_mode):
        raise ValueError("Expected socket")
    return path


def task_unit(*, unit, uid, gid, rootfs, socket_path, credential_path, ttl, command, owner_uid=None):
    """Pure command construction, test without privileges."""
    if not re.fullmatch(r"local-memory-[a-f0-9]{32}\.service", unit):
        raise ValueError("Invalid unit name")
    if type(uid) is not int or uid <= 0 or type(gid) is not int or gid <= 0:
        raise ValueError("Invalid identity")
    if type(ttl) is not int or not 1 <= ttl <= 3600:
        raise ValueError("Invalid task duration")
    if not command or not command[0].startswith("/"):
        raise ValueError("Task command must be absolute inside the rootfs")
    # systemd >=255 is required for expand-environment=no. No ambient env or stdio.
    props = [
        f"User={uid}", f"Group={gid}", f"RootDirectory={rootfs}",
        f"BindReadOnlyPaths={socket_path}:{SOCKET_IN_TASK}",
        f"LoadCredential=memory-token:{credential_path}",
        "WorkingDirectory=/work",
        "TemporaryFileSystem=/work:rw,nosuid,nodev,noexec,mode=1777,size=256M "
        "/tmp:rw,nosuid,nodev,noexec,mode=1777,size=64M /var/tmp:rw,nosuid,nodev,noexec,mode=1777,size=64M",
        "ProtectSystem=strict", "PrivateTmp=no", "PrivateDevices=yes",
        "MemorySwapMax=0", "LimitCORE=0",
        "PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX",
        "NoNewPrivileges=yes", "CapabilityBoundingSet=", "AmbientCapabilities=",
        "RestrictNamespaces=yes", "RestrictSUIDSGID=yes", "ProtectKernelTunables=yes",
        "ProtectKernelModules=yes", "ProtectKernelLogs=yes", "ProtectControlGroups=yes",
        "ProtectClock=yes", "ProtectProc=invisible", "ProcSubset=pid",
        "LockPersonality=yes", "SystemCallFilter=~@mount @raw-io @reboot @swap @privileged @debug",
        "SystemCallErrorNumber=EPERM", "UMask=0077",
        "StandardInput=null", "StandardOutput=null", "StandardError=null",
        "KillMode=control-group", "TimeoutStartSec=30s", "TimeoutStopSec=5s",
        f"RuntimeMaxSec={ttl}s", "TasksMax=128", "MemoryMax=8G",
    ]
    args = [SYSTEMD_RUN, "--quiet", "--wait", "--collect", "--service-type=exec",
            "--expand-environment=no", f"--unit={unit}",
            "--setenv=HOME=/work", "--setenv=LOCAL_MEMORY_SOCKET=" + SOCKET_IN_TASK]
    if owner_uid is not None:
        if type(owner_uid) is not int or owner_uid <= 0 or owner_uid == uid:
            raise ValueError("Invalid service identity")
        args.append(f"--setenv=LOCAL_MEMORY_OWNER_UID={owner_uid}")
    for prop in props:
        args.extend(("--property", prop))
    return args + ["--", *command]


def _owner_request(socket_path, owner, payload):
    """Run only the lease exchange in a fresh, unprivileged interpreter."""
    uid, gid = owner.pw_uid, owner.pw_gid
    if uid <= 0 or gid <= 0 or payload.get("action") not in {"grant", "revoke_lease"}:
        raise PermissionError("Invalid owner exchange")
    # The OS sets credentials before exec. The helper inherits neither the
    # administrator's interpreter state nor open files, cwd or user packages.
    process = subprocess.run(
        [sys.executable, "-I", "-B", "-m", "local_memory.lease_exchange",
         str(uid), str(gid), str(socket_path)],
        user=uid, group=gid, extra_groups=[], close_fds=True, cwd="/", env=CLEAN_ENV,
        input=json.dumps(payload).encode(), stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=15, umask=0o077)
    if process.returncode or not process.stdout:
        raise RuntimeError("Owner request failed")
    answer = json.loads(process.stdout)
    if answer.get("ok") is not True:
        raise PermissionError("Owner request denied")
    return answer["result"]


def _dedicated_user(uid):
    user = pwd.getpwuid(uid)
    if uid <= 0 or user.pw_gid <= 0 or user.pw_shell not in {"/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false"}:
        raise PermissionError("Task must use a dedicated non-login identity")
    if any(group.gr_gid != user.pw_gid and user.pw_name in group.gr_mem for group in grp.getgrall()):
        raise PermissionError("Task user has supplementary groups")
    if any(other.pw_uid != uid and other.pw_gid == user.pw_gid for other in pwd.getpwall()):
        raise PermissionError("Task primary group is shared")
    # Dedicated task account must not already be running other processes.
    for proc in Path("/proc").iterdir():
        if proc.name.isdecimal():
            try:
                if proc.stat().st_uid == uid:
                    raise PermissionError("Task identity has existing processes")
            except FileNotFoundError:
                continue
    return user


def run_task(*, socket_path, owner_uid, task_uid, rootfs, task, scopes, actions, ttl, command, result_namespace=None, on_result=None, credential_operation_id=None):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("The systemd launcher requires Linux")
    if os.getuid() != 0 or os.geteuid() != 0:
        raise PermissionError("Trusted administrator only")
    if owner_uid <= 0 or owner_uid == task_uid or task_uid <= 0:
        raise PermissionError("Distinct non-root identities required")
    if type(ttl) is not int or not 1 <= ttl <= 3600:
        raise ValueError("Invalid task duration")
    task = string(task)
    scopes = [namespace(scope) for scope in scopes]
    if not scopes or not actions or any(action not in {"search", "read", "propose", "deliver", "use_credential"} for action in actions):
        raise ValueError("Invalid scope/actions")
    if ("deliver" in actions) != (result_namespace is not None):
        raise ValueError("Delivery requires result namespace")
    if ("use_credential" in actions) != (credential_operation_id is not None):
        raise ValueError("Explicit credential operation required")
    owner = pwd.getpwuid(owner_uid)
    socket_path = trusted_path(socket_path, owners={0, owner_uid}, expected="socket")
    if socket_path.stat().st_uid != owner_uid:
        raise PermissionError("Socket not owned by service identity")
    rootfs = trusted_path(rootfs, owners={0}, expected="directory")
    if rootfs == Path("/"):
        raise ValueError("Dedicated minimal rootfs required")
    # Do not accept arbitrary host trees: verify administrator-provisioned layout.
    for relative in ("work", "run/local-memory", "tmp"):
        target = rootfs / relative
        trusted_path(target, owners={0}, expected="directory")
    version = subprocess.run([SYSTEMD_RUN, "--version"], env=CLEAN_ENV, check=True, capture_output=True, text=True)
    match = re.match(r"systemd (\d+)", version.stdout)
    if not match or int(match.group(1)) < 255:
        raise RuntimeError("systemd >=255 required")
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    trusted_path(RUNTIME, owners={0}, expected="directory")
    if RUNTIME.stat().st_mode & 0o077:
        raise PermissionError("Launcher runtime must be private")
    lock_fd = os.open(RUNTIME / f"uid-{task_uid}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        user = _dedicated_user(task_uid)
        # One unit per UID; service also rejects concurrent leases for that UID.
        unit = "local-memory-" + uuid.uuid4().hex + ".service"
        policy = {"action":"grant", "uid":task_uid, "task":task, "scopes":scopes, "actions":actions, "ttl":ttl}
        if result_namespace is not None:
            policy["result_namespace"] = namespace(result_namespace)
        if credential_operation_id is not None:
            if not re.fullmatch(r"[a-f0-9]{32}", credential_operation_id):
                raise ValueError("Invalid credential operation ID")
            policy["credential_operation_id"] = credential_operation_id
        grant = _owner_request(socket_path, owner, policy)
        token = grant["token"]
        try:
            if result_namespace is not None and on_result:
                on_result(grant["result_id"])
            with tempfile.TemporaryDirectory(dir=RUNTIME) as temp:
                credential = Path(temp) / "token"
                fd = os.open(credential, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w") as stream:
                    stream.write(token)
                args = task_unit(unit=unit, uid=task_uid, gid=user.pw_gid, rootfs=rootfs,
                                 socket_path=socket_path, credential_path=credential,
                                 ttl=ttl, command=command, owner_uid=owner.pw_uid)
                # No shell, no agent output in journal/terminal, timeout keeps
                # abandoned tasks bounded even if this process is terminated.
                return subprocess.run(args, env=CLEAN_ENV, timeout=ttl+45).returncode
        finally:
            # Revoke first, then stop whole cgroup even on launch error/interrupt.
            try:
                _owner_request(socket_path, owner, {"action":"revoke_lease", "target_token":token})
            finally:
                subprocess.run([SYSTEMCTL, "stop", unit], env=CLEAN_ENV, timeout=15,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        os.close(lock_fd)


def main():
    parser = argparse.ArgumentParser(description="Trusted systemd task launcher; never expose to an agent")
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--owner-uid", type=int, required=True)
    parser.add_argument("--task-uid", type=int, required=True)
    parser.add_argument("--rootfs", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--scope", action="append", required=True)
    parser.add_argument("--action", action="append", choices=["read","search","propose","deliver","use_credential"], required=True)
    parser.add_argument("--ttl", type=int, default=300)
    parser.add_argument("--result-namespace")
    parser.add_argument("--credential-operation-id")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        return run_task(socket_path=args.socket, owner_uid=args.owner_uid, task_uid=args.task_uid,
                        rootfs=args.rootfs, task=args.task, scopes=args.scope, actions=args.action,
                        ttl=args.ttl, command=command, result_namespace=args.result_namespace,
                        on_result=lambda id_: print(json.dumps({"result_id":id_}), flush=True),
                        credential_operation_id=args.credential_operation_id)
    except (Exception, KeyboardInterrupt):
        # Do not echo token, task args or paths.
        print("Isolated task launch failed or interrupted", file=sys.stderr)
        return 1
