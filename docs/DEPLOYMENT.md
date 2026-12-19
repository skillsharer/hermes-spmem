# Linux isolated deployment (v0.4.0, experimental)

This milestone introduces an opt-in privileged **trusted administrator launcher**
using existing systemd isolation mechanisms. It does not install an OS daemon,
create accounts, change firewalls, provision an image, or grant sudo automatically.
The launcher is not callable by the agent. Do all initial work in a disposable
Linux VM, with systemd >=255, a trusted kernel and supported mount/network/cgroup
namespaces. A Mac host requires a Linux VM; a host-root compromise remains out
of scope. Until the sandbox probe passes on your machine, do not claim isolation.

## Topology

- Trusted administrator installs package and dependencies in a root-owned
  environment, prepares a minimal separate root filesystem and creates users.
- Non-root, dedicated service/owner identity runs `local-memory serve`.
  Only that identity may open the encrypted vault or perform owner operations.
- Each concurrent task gets a distinct dedicated non-login UID and primary GID,
  with no supplementary groups, no sudo, and no existing processes. One active
  lease per UID; launcher takes a root-only UID lock. Do not share that UID with
  other applications or manually start other processes for it.
- Administrator invokes `local-memory-launch` **outside** the sandbox. It drops
  privilege in a child to request a lease as the owner; systemd runs the task as
  its restricted UID. The task rootfs contains only trusted code and approved
  static resources; no host filesystem bind except the memory socket.
- The bearer token is passed via systemd LoadCredential, not environment values,
  command arguments, or LLM input. It is readable by the task, hence not itself
  protected against a compromised task. The service additionally verifies UID.
- Rootfs read-only, /work, /tmp and /var/tmp ephemeral tmpfs, private dev/network, AF_UNIX only,
  no capabilities/namespace creation, no new privileges, bounded runtime,
  process count and RAM. Task output is not forwarded to terminal/journal;
  exit status only. No host model endpoint or internet access. This is a
  protected batch task prototype, not an interactive Hermes runtime yet.
- Leases revoked at task completion or normal error/interrupt; stop the unit's
  entire cgroup. Abrupt launcher loss may leave a unit until RuntimeMaxSec and a
  token until lease expiry. Task MemorySwapMax=0 and LimitCORE=0 are requested;
  verify actual cgroup enforcement. Host/guest hibernation, dumps and memory
  exposure remain possible; use encrypted storage and disable host swap/dumps.

## Example provisioning (trusted administrator, disposable VM only)

Install this reviewed repository using an administrator-controlled source
and Python environment. The example uses Ubuntu 24.04+ (systemd 255+).
Commands require root. Dependencies and rootfs packages may be downloaded
during installation, never during task execution. Do not use production data.

```sh
# Run as trusted root, from a trusted copy of the project:
python3 -m venv /opt/local-memory-venv
/opt/local-memory-venv/bin/pip install .
useradd --system --user-group --no-create-home --shell /usr/sbin/nologin lm-vault
useradd --system --user-group --no-create-home --shell /usr/sbin/nologin lm-task1
install -d -m 0755 /var/lib/local-memory
install -d -m 0700 -o lm-vault -g lm-vault /var/lib/local-memory/private
install -d -m 0711 -o lm-vault -g lm-vault /run/local-memory

# Create a minimal separate root filesystem, not a bind of the host root.
# Requires a trusted debootstrap installation and distro mirror.
debootstrap --variant=minbase --include=python3 noble /opt/lm-task-root
install -d -m 0755 /opt/lm-task-root/work /opt/lm-task-root/run/local-memory
chmod 0755 /opt/lm-task-root/tmp
install -m 0644 tests/sandbox_probe.py /opt/lm-task-root/probe.py
```

The rootfs and all its contents must be administrator-controlled, with no
unexpected bind mounts, host credentials, setuid helpers, writable executable
code or host socket endpoints. The launcher checks path ancestry, ownership
and layout, **not** the complete tree contents. Make a separate rootfs for
different trust domains. Provision separate task users for concurrent tasks.
Use an encrypted disk for service and host artifacts.

Run the service as the owner in a dedicated trusted terminal:

```sh
sudo -u lm-vault /opt/local-memory-venv/bin/local-memory serve \
  --db /var/lib/local-memory/private/vault.db \
  --socket /run/local-memory/vault.sock
```

Input the passphrase interactively. In another trusted terminal, save a synthetic
record and note its returned opaque ID:

```sh
printf '%s\n' '{"action":"put","namespace":"demo","kind":"fact","content":"synthetic probe fact"}' |
  sudo -u lm-vault /opt/local-memory-venv/bin/local-memory call --socket /run/local-memory/vault.sock
```

Run the isolated probe as administrator (replace RECORD_ID with the returned ID):

```sh
/opt/local-memory-venv/bin/local-memory-launch \
  --socket /run/local-memory/vault.sock \
  --owner-uid "$(id -u lm-vault)" --task-uid "$(id -u lm-task1)" \
  --rootfs /opt/lm-task-root --task sandbox-probe --scope demo --action read --ttl 60 \
  -- /usr/bin/python3 /probe.py RECORD_ID /var/lib/local-memory/private/vault.db
```

Exit 0 requires scoped IPC retrieval, inaccessible host vault path, denied
IPv4/IPv6 socket creation, writable ephemeral work directory and denied rootfs
write. Validate additional host sockets, /proc, child cleanup, multiple task
identities, lease expiry after forced termination, and real task runtime before
production. The local development environment could not launch systemd or
create Unix sockets. A separate privileged UID probe is wired into GitHub CI;
neither real isolation test has been verified here. Do not run agents
unsandboxed as a fallback if launcher fails.

## Offline maintenance

Stop the service first. All CLI service and maintenance operations cooperate
through an exclusive flock in the private directory (direct Python API callers
are trusted and must use the lock themselves). Run commands as the vault owner,
not root. All passphrases are prompted, not supplied in shell arguments.

```sh
local-memory verify --db /private/vault.db
local-memory backup --source /private/vault.db --destination /private/backup.db
local-memory restore --source /private/backup.db --destination /private/restored.db
local-memory rotate --db /private/restored.db
local-memory import --db /private/restored.db --file /trusted/SKILL.md --namespace demo --kind skill
```

- Backup uses SQLite's snapshot API, authenticates every record, stores an
  authenticated ciphertext inventory and publishes only a verified file.
- Restore copies the closed backup into private staging, checks SQLite integrity,
  AEAD tags and inventory, then publishes a new vault with no overwrite.
  Original backup remains untouched. Restore requires the password in effect
  when backup was created. Backups cannot be opened as live vaults through
  the normal API. No anti-rollback guarantee for a complete old valid backup.
- Rotation re-encrypts all objects under a new random DEK, wrapped with the new
  passphrase. SQLite transaction commits together or rolls back. Old backups,
  snapshots and disk remnants remain potentially decryptable with old keys.
  Rotation is not secure erasure; keep offline encrypted backups protected.
- Import preserves exact UTF-8 content (nonblank, up to 64k characters) and
  source SHA-256 inside ciphertext. Imported records are proposals, not trusted
  instructions; explicit owner review is required. Source remains unchanged,
  and may be plaintext. No automatic migration or deletion of native Hermes
  files. Review the imported record before activation.
- Inventory verification checks integrity and consistency, not truth or safety
  of memory content, and cannot detect a full authenticated rollback.

## Storage backend decision

SQLCipher was unavailable in the development environment (no installed shared
library or Python binding). Keep the encrypted-row design for v0.4.0 to avoid
an untested storage migration. SQLCipher would protect SQLite metadata and
indexes at rest, while this backend exposes schema, opaque IDs and sizes.
Both require an unlocked trusted service boundary. Benchmark actual library
builds, metadata leakage, import/restore correctness, and retrieval performance
before the next storage change. This is a documented design tradeoff, not an
empirical head-to-head SQLCipher benchmark.

References: [systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html),
[systemd-run](https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html).
