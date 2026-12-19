# Optional local container isolated task backend (v0.4.3)

The shared native memory service remains independent of Docker, WSL or a VM.
This backend is an additional deployment option for users who want an isolated
whole-task environment on Linux, macOS or Windows with a **local Linux
container engine**. Docker Desktop on macOS/Windows uses a local Linux guest;
do not describe that as native macOS/Windows process sandboxing. The vault and
service run inside that engine, not on the host. There is no bridge to a native
host vault, no network proxy and no remote model endpoint.

## Boundary

    Trusted operator / local Docker CLI
      | owner-only exec via stdin
      v
    Service container (UID 61000)    Task container (UID 61001+)
    /vault encrypted named volume    /work ephemeral tmpfs
    /run/local-memory <------------- read-only IPC named volume
      Unix peer UID + task lease
    Both: network none, readonly rootfs, private IPC/PID, no host binds,
    no Docker socket, no host GPU, no published ports, no agent logs.

The operator and local engine are trusted and privileged; never expose Docker
access or these management commands to an agent. The local daemon and runtime
must be trusted, including user namespace UID mapping, seccomp/default
confinement, local volume driver, image contents and configuration. An engine
configured to forward to another machine is outside the threat model. The
launcher refuses remote URL endpoints, non-Linux engine, unpinned image IDs,
image-declared volumes, host-backed volume options and unexpected service
container configuration. Docker CLI uses a fresh empty config and removes
DOCKER_* environment overrides (no inherited proxy credentials from CLI config).
No automatic pull or network dependency during execution. Pre-build/install may
download dependencies; Docker Desktop itself is external software with its own
network behavior. Memory is never sent to any remote service by this backend.

Task container has a trusted PID 1 watchdog with SETUID/SETGID only; it receives
the temporary grant via stdin, drops privileges in a child before it receives the
credential, and that child verifies zero effective/permitted/ambient capabilities
and no-new-privileges. Token written to private /work file, not command line or
environment; task receives path only, closes stdin and execs the specified
absolute trusted command. The token is readable by the restricted task and is
not a vault key. Service verifies UID + token + scope + action on every request.
The task cannot open the vault volume (it is not mounted). Agent stdout/stderr
are discarded. Controller revokes the grant and removes the task container on
normal exit/error; a PID 1 watchdog bounds the task lifetime even if the host
controller dies. PID namespace teardown kills descendants; lease expiry is
independent. If the controller is killed, root-only engine state may remain
until cleanup but the task is bounded. An agent can retain content it receives
within its lifetime; no running host-root protection.

Network none isolates external networking but allows private loopback sockets;
it does not prohibit all IPv4 socket creation. This is different from the
Linux systemd backend's AF_UNIX-only restriction. Resource caps are fixed
(2 CPUs, 8 GiB, 128 processes, /work 256 MiB); no model download, GPU or
persistent task output support yet. Memory-swap equals memory limit (no task
swap requested), core dumps disabled, and the protected runner checks cgroup v2
swap limit. Host/guest hibernation and dumps remain outside that guarantee; use
encrypted host and guest storage and disable/limit dumps and swap. No claim of production-grade
security or resistance to kernel/engine escape.

## Synthetic quick start

Install our project and a trusted local Linux Docker engine separately. On
Linux use `unix:///var/run/docker.sock`; Docker Desktop macOS may provide a
local Unix socket (verify location); on Windows use the local
`npipe:////./pipe/dockerDesktopLinuxEngine` or `npipe:////./pipe/docker_engine`
when configured for Linux containers. Do not select a remote context.
From trusted root of this repository, build once (network may be needed for
base image/dependency setup). Example in POSIX shell:

```sh
endpoint=unix:///var/run/docker.sock
docker --host "$endpoint" build -t local-memory-dev .
image=$(docker --host "$endpoint" image inspect --format '{{.Id}}' local-memory-dev)
local-memory-container --endpoint "$endpoint" --workspace demo --image "$image" prepare
local-memory-container --endpoint "$endpoint" --workspace demo --image "$image" serve
```

Preparation creates two new local named volumes and sets trusted ownership.
It refuses existing volumes; never deletes existing data automatically. Enter
strong passphrase interactively in service terminal. In another trusted terminal
(redefine endpoint and pinned image ID):

```sh
printf '%s\n' '{"action":"put","namespace":"demo","kind":"fact","content":"synthetic fact"}' |
  local-memory-container --endpoint "$endpoint" --workspace demo --image "$image" call
```

Run a synthetic scoped task (replace ID with the returned record ID):

```sh
local-memory-container --endpoint "$endpoint" --workspace demo --image "$image" run \
  --uid 61001 --task demo --scope demo --action read --ttl 30 \
  -- /usr/local/bin/python -I -c 'import os,sys; from pathlib import Path; from local_memory.ipc import request; r=request(os.environ["LOCAL_MEMORY_SOCKET"],{"action":"read","id":sys.argv[1],"token":Path(os.environ["LOCAL_MEMORY_TOKEN_FILE"]).read_text()},expected_uid=int(os.environ["LOCAL_MEMORY_OWNER_UID"])); sys.exit(0 if r["ok"] else 1)' RECORD_ID
```

Exit status only; no task stdout retained. Separate UID per concurrent task,
range 61001..65000. On Windows PowerShell use the same CLI flags and quote
the Python command appropriately. For actual workflows build trusted image with
tools/models already provided. See [protected Hermes runtime](PROTECTED_RUNTIME.md) for experimental one-shot
integration; live model and output path validation remain open.

Stop service with Ctrl-C; restart with the same pinned image and workspace.
Service lock excludes concurrent offline maintenance. Stale socket recovery
is opt-in only under the lock: check owner/type and refused connection before
unlinking. Vault volume persists; no auto deletion. Native CLI maintenance
commands can be used by a trusted operator in an offline service-volume
container under UID 61000; dedicated container backup/export UX remains future
work. Keep verified encrypted backups and don't move raw vault volumes casually.

## Validation

Run `python tests/container_probe.py --image "$image" --endpoint "$endpoint"`
on a disposable local engine. The test creates unique synthetic volumes,
uses real UID-authenticated IPC across containers, verifies denied cross-scope
and secret reads, no vault mount or engine socket, no effective task caps,
no non-loopback interface/external route, readonly root, tmpfs write,
independent deadline and cleanup. It removes only its unique test volumes.
Linux hosted CI builds and runs this probe; local environment has no Docker.
macOS and Windows hosts must run the same probe against their local engines
before their isolated runtime is considered validated. Native macOS App
Sandbox / Windows AppContainer integration remains open, not replaced by Docker.

References: [Docker none network](https://docs.docker.com/engine/network/drivers/none/),
[Apple App Sandbox inheritance](https://developer.apple.com/library/archive/documentation/Miscellaneous/Reference/EntitlementKeyReference/Chapters/EnablingAppSandbox.html),
[Windows AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation).
