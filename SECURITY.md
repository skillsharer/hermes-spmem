# Threat model and limitations — v0.7.1

Research prototype only. Do not use production credentials or real sensitive
data until deployment, recovery and external review milestones are complete.

## Implemented boundary
- AES-GCM per record (96-bit random nonce, AAD binds opaque object ID), wrapped
  random DEK, scrypt N=2^17/r=8/p=1, random salt. Wrong passphrases fail closed.
  Use a high-entropy passphrase; offline guessing remains possible.
- Content, namespace, origin, authority, status and audit payload encrypted;
  SQLite schema, IDs, count, lengths, file and operation patterns remain visible.
  No plaintext FTS, vector index, or temporary database. SQLite is **not**
  SQLCipher; a generic client can open it and inspect ciphertext/metadata.
  Authentication detects modified ciphertext, not deletion, rollback or replay
  of previously valid ciphertext. No claim of whole-file integrity.
- Linux AF_UNIX/SO_PEERCRED and experimental macOS libc getpeereid authenticate the connecting UID. The trusted owner
  UID has full access; the task must run under a different, restricted UID.
  The service keeps bearer tokens in memory; the launcher passes a copy using
  a root-private runtime credential file and systemd LoadCredential. Tokens
  are bound to UID and exact namespace/
  action, expire using monotonic time and disappear on restart. A process with
  the same agent UID and token can use it. Separate UIDs/workspaces per concurrent
  mutually untrusted tasks are a deployment requirement. One live lease per UID. Root/admin, sudo,
  ptrace and writable service code/config are outside the protection boundary.
- Agent cannot read secret or evidence records even with a valid scope. The [optional credential check](docs/CREDENTIAL_USE.md) sends a bearer token to a fixed owner-selected endpoint once per granted lease. Injected instructions could trigger that request.
- Agent proposals cannot activate or gain owner authority by supplied JSON
  metadata. Every proposal requires review. This does not classify natural
  language, track full model input lineage, propagate all source confidentiality,
  or prevent poisoning of owner-approved data. Evidence-only labels do not
  control model behavior. Review is a security-sensitive act.
- Search authorizes before scoring. The service decrypts records inside its
  trusted process; scanning unrelated records can leak aggregate timing.
  Responses, queries, audit, storage and request limits need further review for
  side channels, resource abuse and denial of service.

- Offline backup includes encrypted authenticated inventory; restore validates
  all objects and refuses overwrite. Rotation changes the data key and
  passphrase transactionally. Entire valid snapshot replay remains possible.
  CLI locks are cooperative; direct API callers are trusted.
- Explicit UTF-8 imports preserve exact content and source hash as inactive
  evidence; original files remain untouched and may be plaintext.
- Optional systemd >=255 launcher requests a separate root filesystem, UID,
  no network socket families other than AF_UNIX, ephemeral workspace and
  cgroup limits. Root administrator and rootfs supply chain must be trusted.
  No verified full sandbox execution here; do not infer enforcement from
  command construction tests. See [deployment guide](docs/DEPLOYMENT.md).

- Windows implementation uses explicit NTFS protected DACLs, local-only
  first-instance named pipes with task SID allowlist, minimal pipe rights,
  kernel TokenUser authentication with impersonation reversion before vault
  access, and client expected-owner SID validation. No fallback to trusting
  caller JSON. Windows verification is pending in CI; dedicated non-admin
  identities, protected parent paths and trusted installation are required.
  See [Windows deployment](docs/WINDOWS.md).

- Optional local Linux container backend (including local guest engines on
  macOS/Windows) separates vault and task containers, exposes only a readonly
  IPC volume, isolates external networking, drops task privileges, bounds
  lifetime with a PID 1 watchdog, and revokes capabilities. Docker daemon,
  image and host are trusted; no daemon socket or host bind mounts for agents.
  Native macOS/Windows confinement remains unimplemented; actual Docker
  enforcement unverified locally. See [container deployment](docs/CONTAINERS.md).
- POSIX clients may pin the expected owner UID from trusted configuration;
  the container and systemd launcher owner paths require it. Legacy CLI clients
  without --owner-uid depend on trusted socket path provisioning.

## Explicit non-goals / remaining work
A compromised running host/root can access RAM, change code or intercept owner
input. A compromised authorized agent can retain, transmit or transform
already disclosed data. There is no verified end-to-end sandbox or egress denial, remote-model
protection, local model isolation, general credential broker, secure erasure or OS
keychain. Old keys can still decrypt retained backups or disk remnants. Memory and swap/crash dumps can
contain plaintext; terminal/client output and native Hermes logs remain outside
the service. Operating system ACLs/encrypted disk and locked-down identities
are required, not automatically installed. macOS native peer authentication is implemented but not yet verified; Windows native service implemented but not verified on Windows; macOS/Windows native isolated runtimes are pending.
Service is serial and local clients can cause denial of service; requests are
bounded and have per-read timeout, not a global rate or resource quota.
Audit records are encrypted but not append-only against the owner or host.
Successful operations and audit are committed before release; malformed requests,
internal failures and OS-level bypass attempts are not comprehensively audited.
No external penetration test, verified OS multi-user deployment test or formal proof.
Real UID probe is required in CI; systemd VM probe is a manual gate. The
launcher uses a fixed 8 GiB cgroup memory limit and disposable task output;
model serving and persistent encrypted task workspaces are future work. A killed
launcher may leave root-only runtime token files until reboot; expiry bounds
future valid requests. Operator must check stopped units before reusing a UID.
Report suspected security issues privately using synthetic examples.

References: [cryptography AEAD](https://cryptography.io/en/latest/hazmat/primitives/aead/),
[scrypt](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/),
[Linux unix(7)](https://man7.org/linux/man-pages/man7/unix.7.html).

## Native Hermes provider boundary (v0.5.0)
The provider performs authenticated local IPC only. It never falls back to
plaintext or another memory backend. Hermes itself may continue after provider
failure; native memory must be explicitly disabled. Hermes session DB, native
skills/SOUL.md, logs, exports, models and tools are outside this boundary.
Use synthetic data and a fresh disposable isolated profile. Full Hermes runtime validation remains open. See docs/HERMES.md.

## Disposable native profile (v0.5.1)
The optional runner requires a restricted Linux task with a read-only root,
explicit tmpfs paths, private loopback and cgroup v2 no-swap limit. It does
not replace the sandbox or encrypt Hermes' native SQLite while running. The
existing launcher tears down the entire task. Explicit owner-authored
assets are materialized only for the lifetime of that task. No native session
archive/resume or automatic file synchronization; optional inactive evidence
proposals remain the only automatic durable turn capture. The kernel guard,
actual Hermes loop, inference server and native persistence canary coverage
must be validated on the target engine before real data. See
[PROTECTED_RUNTIME.md](docs/PROTECTED_RUNTIME.md).

## Encrypted result receipt (v0.5.2)
Delivery requires a separate capability and owner-chosen output namespace.
Only the live lease principal can fill its preallocated result record; a
same-content retry is idempotent and a changed reply is denied. Results are
owner-inspectable evidence and cannot be recalled, activated or edited. The
runner takes only a valid successful terminal event and requires commit
acknowledgement; no transcript is persisted by the result sink. This does
not attest answer truth or prevent an authorized compromised task from
submitting arbitrary text (including data it could already read). Owner
inspection, host/guest/engine trust and real Hermes runtime gates remain.
See docs/RESULT_DELIVERY.md.

## Offline owner editor

The [editor](docs/OWNER_EDITOR.md) requires the existing vault passphrase and OS file access. It adds no RPC, administrator token or agent tool. Run it on a trusted graphical desktop inaccessible to the agent. Widgets and process memory hold plaintext while editing. Idle locking depends on event processing and cannot defend against a compromised owner account. An owner opening the vault can decrypt every record even though the UI limits displayed kinds. Keep native Hermes files, caches and backups in the threat model.

## Live owner editor

The existing service authorizes owner RPC by kernel identity. The editor checks that the socket peer UID or pipe owner SID matches its own account. The service rejects task principals for editor_info and editor_list. The latter returns only supported record metadata. The owner CLI still has broader access. The passphrase check gates the editor locally using the existing vault header through a read-only SQLite connection. **Any process running as the service owner can already use the owner API without that prompt.** Isolate the task OS account and desktop. Never forward the endpoint or run Hermes as owner.

The service instance identifier detects restarts. It grants no access. Matching OS identities remain trusted. Selected records and edits travel as plaintext over local IPC. General-purpose owner actions remain available to owner processes. Review checks the displayed status again during the service transaction. An active lease can access newly approved or updated records in its granted namespace immediately. Locking this window leaves other clients and leases running.

## Optional Desktop patch

LOCAL_MEMORY_DESKTOP_STATUS=1 opts the patched backend into sharing action names and lease lifetime through the existing profile-scoped memory status route. All authorized consumers of that route may see this metadata, including web clients. Leave it unset on shared gateways. Renderer state is advisory. Owner authentication stays separate. Never run the agent under the trusted owner identity.

## Standalone Desktop plugin

The optional [SDK plugin](docs/STANDALONE_DESKTOP.md) registers a gateway RPC independently of the source patch. The same opt-in flag allows authorized gateway clients to see action names and time remaining for the serving profile. Turning off the renderer alone does not disable that RPC. Remote gateways can transmit this metadata off-device. The plugin cannot grant permissions, execute a credential operation, edit records or administer the vault. The underlying renderer and gateway remain trusted.

## Service diagnostics

The optional serve flag `--verbose` writes fixed categories and up to eight internal module names and line numbers to service stderr. The diagnostic formatter excludes exception text, source lines, frame locals, file paths and request bodies. The client's protocol is unchanged. Diagnostics may reveal request timing and broad error types. Use the flag only on a trusted console with test data and avoid forwarding stderr to remote log collectors. The owner CLI can still print sensitive results.
