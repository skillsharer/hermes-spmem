"""Optional local OCI isolation backend using a trusted Docker CLI/daemon.

No Docker socket or host path is mounted into either container. Native memory
services remain usable independently. Operator access to the daemon is privileged.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from .container_worker import OWNER_UID, valid_task_uid
from .service import namespace, string

PYTHON = "/usr/local/bin/python"
WORKER = [PYTHON, "-I", "-m", "local_memory.container_worker"]
LABEL = "org.local-memory.workspace"
ROLE = "org.local-memory.role"


def local_endpoint(value):
    if re.fullmatch(r"unix:///[A-Za-z0-9_./ -]+", value) and ".." not in Path(value[7:]).parts:
        return value
    if value in ("npipe:////./pipe/docker_engine", "npipe:////./pipe/dockerDesktopLinuxEngine"):
        return value
    raise ValueError("Explicit local Unix socket or local Windows engine named pipe required")


def name_valid(value):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", value):
        raise ValueError("Invalid workspace name")
    return value


def image_valid(value):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", value):
        raise ValueError("Pin a locally installed image ID (sha256:...)")
    return value


def volume_mount(name, target, *, readonly=False):
    return f"type=volume,source={name},target={target},volume-nocopy" + (",readonly" if readonly else "")


def common(name, image, *, role, user, mounts):
    """No implicit environment, host binds, host namespaces or published ports."""
    args = ["run", "--rm", "--pull=never", "--name", name,
            "--label", f"{ROLE}={role}", "--network=none", "--ipc=private", "--cgroupns=private",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges=true",
            "--log-driver=none", "--pids-limit=128", "--memory=8g", "--memory-swap=8g", "--cpus=2",
            "--ulimit", "core=0:0", "--user", user,
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777"]
    for mount in mounts:
        args += ["--mount", mount]
    return args


def task_args(workspace, image, name, uid, ttl, command):
    name_valid(workspace)
    image_valid(image)
    if not valid_task_uid(uid) or type(ttl) is not int or not 1 <= ttl <= 3600:
        raise ValueError("Invalid task UID or TTL")
    if not command or not command[0].startswith("/"):
        raise ValueError("Task command must be absolute inside the image")
    args = common(name, image, role="task", user="0:0", mounts=[
        volume_mount(workspace + "-ipc", "/run/local-memory", readonly=True)])
    return args + ["--label", f"{LABEL}={workspace}", "--label", f"org.local-memory.uid={uid}",
                   "--interactive", "--cap-add=SETUID", "--cap-add=SETGID",
                   "--tmpfs", "/work:rw,nosuid,nodev,noexec,size=256m,mode=1777",
                   "--tmpfs", "/var/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777",
                   "--entrypoint", PYTHON, image, "-I", "-m", "local_memory.container_worker",
                   "watchdog", str(uid), str(ttl), *command]


def service_args(workspace, image, *, interactive=True):
    name_valid(workspace)
    image_valid(image)
    args = common(workspace+"-service", image, role="service",
                  user=f"{OWNER_UID}:{OWNER_UID}", mounts=[
                      volume_mount(workspace+"-vault", "/vault"),
                      volume_mount(workspace+"-ipc", "/run/local-memory")])
    args += ["--label", f"{LABEL}={workspace}", "--interactive"]
    if interactive:
        args += ["--tty"]
    else:
        args += ["--detach"]
    return args + ["--entrypoint", PYTHON, image, "-I", "-m", "local_memory.container_worker", "serve"]


def validate_service(info, workspace, image):
    """Reject configurations outside the minimal declared boundary."""
    config, host = info["Config"], info["HostConfig"]
    labels = config.get("Labels") or {}
    if (info["Image"] != image or not info["State"]["Running"]
        or labels.get(LABEL) != workspace or labels.get(ROLE) != "service"
        or config["User"] != f"{OWNER_UID}:{OWNER_UID}"
        or host["NetworkMode"] != "none" or host["ReadonlyRootfs"] is not True
        or host["Privileged"] or set(host.get("CapDrop") or []) != {"ALL"}
        or host.get("Memory") != 8*1024**3 or host.get("MemorySwap") != 8*1024**3
        or host.get("CapAdd") or host.get("Binds") or host.get("Devices")
        or host.get("DeviceRequests") or host.get("PortBindings")
        or host.get("PidMode") not in ("", "private") or host.get("IpcMode") != "private"
        or host.get("LogConfig", {}).get("Type") != "none"
        or set(host.get("SecurityOpt") or []) not in ({"no-new-privileges"}, {"no-new-privileges=true"}, {"no-new-privileges:true"})
        or host.get("UsernsMode") not in ("", None)
        or host.get("CgroupnsMode") == "host"):
        raise PermissionError("Service is not the expected restricted container")
    expected = {(workspace+"-vault","/vault",True),(workspace+"-ipc","/run/local-memory",True)}
    volumes = {(m.get("Name"),m["Destination"],m["RW"]) for m in info["Mounts"] if m["Type"] == "volume"}
    if volumes != expected or any(m["Type"] not in ("volume","tmpfs") for m in info["Mounts"]):
        raise PermissionError("Unexpected mount configuration")
    if any(m["Type"] == "tmpfs" and m["Destination"] != "/tmp" for m in info["Mounts"]):
        raise PermissionError("Unexpected tmpfs")


class Backend:
    def __init__(self, endpoint, workspace, image):
        self.endpoint, self.workspace, self.image = local_endpoint(endpoint), name_valid(workspace), image_valid(image)
        executable = shutil.which("docker")
        if not executable:
            raise RuntimeError("Optional Docker CLI unavailable")
        self.executable = executable
        # Explicit local endpoint, no DOCKER_HOST/CONTEXT override or TLS env.
        self.env = {k:v for k,v in os.environ.items() if not k.upper().startswith("DOCKER_")}

    def call(self, args, *, data=None, timeout=30, check=True, capture=True):
        with tempfile.TemporaryDirectory() as config:
            return subprocess.run([self.executable,"--config",config,"--host",self.endpoint]+args,
                                  env=self.env,input=data,timeout=timeout,check=check,
                                  stdout=subprocess.PIPE if capture else None,
                                  stderr=subprocess.PIPE if capture else None)

    def json_call(self, args, **kwargs):
        return json.loads(self.call(args, **kwargs).stdout)

    def preflight(self):
        if self.call(["info","--format","{{.OSType}}"]).stdout.strip() != b"linux":
            raise RuntimeError("Linux container engine required")
        image, = self.json_call(["image","inspect",self.image])
        if image["Id"] != self.image or (image["Config"].get("Volumes") or {}):
            raise PermissionError("Unexpected image ID or automatic image volumes")

    def verify_volume(self, name, role):
        volume, = self.json_call(["volume","inspect",name])
        labels = volume.get("Labels") or {}
        if (volume["Name"] != name or volume["Driver"] != "local" or volume.get("Options")
                or labels.get(LABEL) != self.workspace or labels.get(ROLE) != role):
            raise PermissionError("Unexpected or host-backed volume")

    def prepare(self):
        self.preflight()
        # Explicit preparation, never reuse or overwrite existing volume data.
        for role in ("vault","ipc"):
            name = self.workspace+"-"+role
            if self.call(["volume","inspect",name],check=False).returncode == 0:
                raise FileExistsError("Workspace volume already exists")
        for role in ("vault","ipc"):
            name = self.workspace+"-"+role
            self.call(["volume","create","--driver","local","--label",f"{LABEL}={self.workspace}",
                       "--label",f"{ROLE}={role}",name])
            self.verify_volume(name,role)
        args = common(self.workspace+"-init",self.image,role="init",user="0:0",mounts=[
            volume_mount(self.workspace+"-vault","/vault"),
            volume_mount(self.workspace+"-ipc","/run/local-memory")])
        # Only initialization needs CHOWN; no general host access.
        code = ("import os; "
                "os.chmod('/vault',0o700); os.chmod('/run/local-memory',0o711); "
                f"os.chown('/vault',{OWNER_UID},{OWNER_UID}); "
                f"os.chown('/run/local-memory',{OWNER_UID},{OWNER_UID})")
        self.call(args+["--cap-add=CHOWN","--entrypoint",PYTHON,self.image,"-I","-c",code])

    def verify_volumes(self):
        for role in ("vault","ipc"):
            self.verify_volume(self.workspace+"-"+role,role)

    def serve(self):
        self.preflight()
        self.verify_volumes()
        return self.call(service_args(self.workspace,self.image),timeout=None,check=False,capture=False).returncode

    def owner_request(self, payload):
        answer = self.json_call(["exec","--interactive","--user",f"{OWNER_UID}:{OWNER_UID}",
                                 self.workspace+"-service",*WORKER,"call"],
                                data=json.dumps(payload).encode())
        if not answer.get("ok"):
            raise PermissionError("Owner operation denied")
        return answer["result"]

    def verify_service(self):
        self.preflight()
        self.verify_volumes()
        info, = self.json_call(["container","inspect",self.workspace+"-service"])
        validate_service(info,self.workspace,self.image)

    def run(self, *, uid, task, scopes, actions, ttl, command, result_namespace=None, on_result=None):
        self.verify_service()
        task = string(task)
        scopes = [namespace(scope) for scope in scopes]
        if not scopes or not actions or any(action not in {"read","search","propose","deliver"} for action in actions):
            raise ValueError("Invalid task policy")
        if ("deliver" in actions) != (result_namespace is not None):
            raise ValueError("Delivery requires result namespace")
        name = self.workspace+"-task-"+uuid.uuid4().hex[:16]
        args = task_args(self.workspace,self.image,name,uid,ttl,command)
        # One active lease per UID enforced by the service. Refuse a stale task
        # container with the same UID before a grant; container isolation and
        # distinct bearer tokens protect against expiry/reuse races.
        existing = self.call(["ps","--filter",f"label={LABEL}={self.workspace}",
                              "--filter",f"label=org.local-memory.uid={uid}","--format","{{.ID}}"]).stdout.strip()
        if existing:
            raise PermissionError("Task identity has a running container")
        policy = {"action":"grant","principal":uid,"task":task,"scopes":scopes,"actions":actions,"ttl":ttl}
        if result_namespace is not None:
            policy["result_namespace"] = namespace(result_namespace)
        grant = self.owner_request(policy)
        token = grant["token"]
        try:
            if result_namespace is not None and on_result:
                on_result(grant["result_id"])
            # Child receives only one stdin credential frame. No output retained.
            return self.call(args,data=(token+"\n").encode(),timeout=ttl+30,check=False).returncode
        finally:
            try:
                self.owner_request({"action":"revoke_lease","target_token":token})
            finally:
                self.call(["rm","-f",name],check=False)


def main():
    parser = argparse.ArgumentParser(description="Optional trusted local container isolation; administrator only")
    parser.add_argument("--endpoint",required=True)
    parser.add_argument("--workspace",required=True)
    parser.add_argument("--image",required=True)
    sub = parser.add_subparsers(dest="operation",required=True)
    sub.add_parser("prepare")
    sub.add_parser("serve")
    call = sub.add_parser("call")
    run = sub.add_parser("run")
    run.add_argument("--uid",type=int,required=True)
    run.add_argument("--task",required=True)
    run.add_argument("--scope",action="append",required=True)
    run.add_argument("--action",action="append",choices=["read","search","propose","deliver"],required=True)
    run.add_argument("--ttl",type=int,default=300)
    run.add_argument("--result-namespace")
    run.add_argument("command",nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        backend = Backend(args.endpoint,args.workspace,args.image)
        if args.operation == "prepare":
            backend.prepare()
        elif args.operation == "serve":
            return backend.serve()
        elif args.operation == "call":
            backend.verify_service()
            print(json.dumps(backend.owner_request(json.loads(sys.stdin.buffer.read(512001)))))
        else:
            command = args.command[1:] if args.command[:1]==["--"] else args.command
            return backend.run(uid=args.uid,task=args.task,scopes=args.scope,actions=args.action,
                               ttl=args.ttl,command=command,result_namespace=args.result_namespace,
                               on_result=lambda id_: print(json.dumps({"result_id":id_}), flush=True))
        return 0
    except (Exception, KeyboardInterrupt):
        print("Local container operation failed or interrupted",file=sys.stderr)
        return 1
