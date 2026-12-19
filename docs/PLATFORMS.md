# Cross-platform design and release gates

Native Linux, macOS (Intel and Apple Silicon) and Windows are product
requirements. Linux is the first deployment implementation, not a required
host OS. No cloud service, additional physical hardware or mandatory VM.

The shared vault format, encryption, review, policy, task leases and benchmark
protocol remain one implementation. Platform-specific authentication, file
protection, launcher, process lifecycle and network restrictions are separate
boundaries. No fallback to a caller-supplied identity, unauthenticated localhost
HTTP, or running an agent as the owner. Never claim that a platform's process
sandbox is equivalent until tested under the same scenarios.

| Boundary | Linux | macOS | Windows |
|---|---|---|---|
| Local IPC identity | AF_UNIX SO_PEERCRED | AF_UNIX libc getpeereid (introduced v0.4.1) | Local-only named pipes, explicit DACL, client TokenUser SID (implemented, testing pending) |
| Vault ACL / lock | POSIX owner-only, flock | POSIX owner-only, flock | Protected NTFS DACL, reparse-point checks, exclusive OS lock (implemented) |
| Trusted service | Dedicated non-root service UID | Dedicated non-admin service UID, launchd provisioning | Dedicated service account, Service Control Manager |
| Task isolation | systemd rootfs/namespace/cgroup | Evaluate native isolated account plus supported sandbox/network enforcement; do not rely on deprecated sandbox-exec | Evaluate restricted token/AppContainer, job object, filesystem and network capability restrictions |
| Optional local isolation backend | Local Linux Docker engine | Local Linux Docker engine (local guest) | Local Linux Docker engine (local guest) |
| Tested status | Core tests pass; real UID and systemd gate open | IPC implementation and CI added; real macOS results pending | Native service implementation + CI, Windows results pending |

Windows identity must be canonical, kernel-derived SID, not a Linux numeric UID,
username or agent-provided JSON field. v0.4.2 generalizes policy principals without changing vault format, uses Windows
native DACL/locking and local pipe endpoints (reject remote clients), acquires
peer token identity through documented API and reverts impersonation before
vault access. Tests and Windows CI are added, actual host verification pending.
See [Windows setup](WINDOWS.md).
Do not use a generic Windows named pipe with default security descriptor.

macOS getpeereid verifies the effective UID on a connected local socket.
Separate OS identities protect the vault from ordinary agents with no admin
access. This alone is not whole-process isolation or network denial. The Linux
launcher remains Linux-only. Add native macOS process containment only after
verifying a supported approach; a local VM can be an optional isolation backend
but is not a requirement for using the native memory service. Do not silently
fall back to unrestricted execution.

## Milestones
- v0.4.1: native macOS POSIX peer authentication and mandatory macOS core/IPC
  CI. No native macOS task launcher, no verified measurements yet.
- v0.4.2: native Windows encrypted storage, NTFS permissions/locks,
  authenticated named pipe service and SID-bound leases implemented; Windows CI
  uses two real standard-user logon tokens. Results remain unverified; separate
  isolated process tests belong to v0.4.3. Keep all existing POSIX checks.
- v0.4.3: optional isolated container backend and real Linux container probe,
  stronger POSIX server authentication and macOS multi-UID CI. Native macOS/Windows
  isolated launchers and actual host validation are still open release gates.
  See [container deployment](CONTAINERS.md). Native service and isolated mode
  are separate support levels.
- v0.5+: same Hermes provider protocol on all supported platforms; platform
  adapters belong below the memory service, not in Hermes agent logic.

Release criteria for each platform: verified owner/agent separation, deny
cross-identity/token replay, wrong-key rejection, filesystem bypass probes,
verified expiry/revocation, crash/restart/backup/restore, no plaintext canaries;
for isolated mode also prove no unauthorized network sockets, no host file
bypass, child cleanup, and benign task completion. Compare native vs optional
VM overhead separately. No promise of protection against running privileged
host compromise or data already disclosed to the agent.

References:
- Linux [unix(7)](https://man7.org/linux/man-pages/man7/unix.7.html).
- macOS getpeereid(3) (Darwin libc; check local man page on target).
- [Apple Virtualization framework](https://developer.apple.com/documentation/virtualization/running-linux-in-a-virtual-machine).
- [Windows named-pipe security](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights).
- [Impersonating a Named Pipe Client](https://learn.microsoft.com/en-us/windows/win32/ipc/impersonating-a-named-pipe-client).
