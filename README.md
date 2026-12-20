# Local secure agent memory
**v0.9.0 — [Graphical setup preview](docs/SETUP.md) for the encrypted vault, Hermes provider and optional [Desktop status panel](docs/STANDALONE_DESKTOP.md). Native builds and Desktop profile inheritance remain unverified.**

See the [reproducible benchmark suite](benchmarks/REPRODUCE.md), [public dataset results](benchmarks/REPRODUCE.md#reference-measurements), [three-way memory comparison](benchmarks/RESULTS.md#v054-memory-context) and [Desktop roadmap](docs/ROADMAP.md).

This project tests whether an independently enforced, encrypted, task-scoped
knowledge service can improve agent memory without sacrificing utility. It
supersedes the previous plaintext filtering engine; it does not depend on SP-Mem
or call memory/embedding APIs. The repository name is retained for now.

## Try it in Hermes

**If Hermes still reads MEMORY.md or USER.md**, follow [Repair an existing profile](docs/SETUP.md#repair-an-existing-profile). The Git plugin ID is `secure-memory-status`. The Python memory provider is `secure_memory`. Enabling the plugin alone leaves native memory settings unchanged.

Already connected? [Check live recall, corrections and access controls](benchmarks/LIVE.md) using disposable records.

Run these commands from the repository in your activated Hermes environment.

```sh
python -m pip install .
local-memory-hermes demo
```

The offline demo checks provider discovery, scoped retrieval and revocation with synthetic data.
Follow the [live connection guide](docs/QUICKSTART.md) to issue a five-minute lease and run
`local-memory-hermes connect` in a temporary profile on Linux, macOS or Windows.
Existing Hermes files are outside the vault. Use test data only.

## Hermes Desktop

In **Capabilities → Plugins → + → Install from Git**, enter `https://github.com/skillsharer/hermes-spmem`. Look for **Secure memory** by **skillsharer**, version 0.9.0. Review both components before installing. Leave **Ref** empty for native Git update checks. An explicit commit pin disables those checks. [GUI setup](docs/STANDALONE_DESKTOP.md#install-from-the-desktop-gui) also covers the separate Python provider requirement.

The [setup and status plugin](docs/STANDALONE_DESKTOP.md) uses public SDK hooks. It shows allowed actions and time remaining under **Settings → Plugins → Secure memory**. Guided launches require it in the restricted task profile. Metadata sharing is off by default. The older source patch is unnecessary for this page.

## Edit encrypted memory

With the service running, open a trusted graphical session as the vault owner. Use Python with Tk and supply the actual database and local endpoint.

```sh
local-memory-owner --db "/absolute/path/to/private/demo.db" --socket "/absolute/path/to/vault.sock"
```

On Windows replace the socket option with `--pipe demo` using the active pipe name. Omit the endpoint for exclusive offline use after stopping the service. **Locking the live editor leaves the service and its leases active.**

The [owner guide](docs/OWNER_EDITOR.md) covers approval, Markdown edits and revision history. The window runs separately from [Hermes Desktop](docs/DESKTOP.md). Use synthetic data only.

## What exists today

- Exact sensitive facts, documents, skills, evidence and secrets are stored as
  authenticated encrypted records, not filtered or silently discarded.
- SQLite contains ciphertext with opaque random object IDs; a random AES-256-GCM
  vault key is wrapped under a scrypt-derived passphrase key.
- A local service uses kernel peer identity (POSIX Unix sockets and Windows named pipes) and expiring,
  owner-issued, exact-namespace capabilities. An agent cannot grant itself access,
  enumerate the vault, or activate its own proposed memory.
- Secrets, raw evidence and task results are never returned by agent read/search. The owner
  can inspect them. An optional [credential check](docs/CREDENTIAL_USE.md) lets a task trigger one owner-defined HTTPS request per lease. Released ordinary records can still be leaked by an agent.
- Optional [encrypted final result delivery](docs/RESULT_DELIVERY.md) gives the owner a one-time result receipt without saving native transcripts.
- Owner can inspect, review, edit and revoke ordinary records. Edits retain revoked prior
  revisions; encrypted audit entries record outcomes and returned record IDs.
- Offline verified encrypted backup/restore, full vault-key rotation, exact document import as inactive proposals, and exclusive maintenance locking.
- Optional trusted systemd launcher with dedicated UID, separate rootfs, temporary task workspace and network restriction. Actual systemd enforcement remains unverified in this environment. See [deployment guide](docs/DEPLOYMENT.md).
- Default vault operations run locally without telemetry or a model. Opting into credential use sends a bearer token to the selected endpoint when invoked. Installation may download Python dependencies.

```mermaid
flowchart TD
    O[Trusted owner CLI] -->|Kernel UID| S[Local memory service]
    H[Restricted task process] -->|Kernel UID + lease| S
    S --> P[Deterministic policy and review]
    P --> V[(Encrypted SQLite records and audit)]
    P --> R[Only authorized active non-secret records]
```

**Native Hermes memory provider implemented.** See [integration guide](docs/HERMES.md).
Optional [protected runtime](docs/PROTECTED_RUNTIME.md) creates a disposable
RAM-backed native profile, with explicitly selected owner-authored SOUL and
skills. Native files are plaintext during the task and not retained; actual
full isolated Hermes execution remains an open release gate. See [roadmap](docs/ROADMAP.md), [threat model](SECURITY.md),
[benchmark protocol](benchmarks/README.md), and
[Hermes comparison agent description](benchmarks/HERMES_AGENT.md).

## Platform support
An optional [local container isolated task backend](docs/CONTAINERS.md) runs separate
service and task Linux containers on supported local Linux engines. It is not
a mandatory dependency or native macOS/Windows sandbox.
Linux task launcher, experimental native macOS service and experimental native
Windows service (NTFS + authenticated named pipes). See [cross-platform design](docs/PLATFORMS.md)
and [Windows setup](docs/WINDOWS.md). Windows and macOS kernel tests are not yet
verified; native isolated task launchers are still pending on those platforms.

## Quick start (Linux/macOS service, synthetic data only)

Python 3.10+ and uv:

```sh
uv sync --locked
uv run python -m unittest discover -s tests -v
uv run python benchmarks/core.py --records 100 --queries 50
```

Run the daemon **as a dedicated trusted non-root identity**, not the agent
identity. Choose trusted absolute paths outside synced directories. The owner
identity needs a private vault directory (0700), and a socket directory owned by
it with execute access for the task identity (0711). All ancestor paths must be
trusted and traversable by the intended identities. For example, an administrator
can provision separate directories under /var/lib/local-memory and
/run/local-memory with appropriate ownership. Ensure the agent has no sudo,
ptrace, access to the owner's terminal, code, package files, vault directory,
or launch credentials. Use only a disposable environment for experiments.

```sh
uv run local-memory serve --db /var/lib/local-memory/private/vault.db --socket /run/local-memory/vault.sock
```

For development, append `--verbose` to the serve command on Linux, macOS or Windows.
The service prints error categories and internal line numbers to its own stderr.
Client errors stay generic. Keep stderr private because event timing and failure
types can still reveal activity. The default is quiet.

If you see `[sqlite-programming]`, check that the thread serving requests also
opens and closes the vault. Requests are serialized. When embedding, construct
the vault and server inside the worker thread or run the CLI as a separate
process. Sharing one connection across worker threads is unsupported.

Enter a strong unique passphrase interactively. In another trusted owner terminal
send JSON over stdin (examples are synthetic; use a trusted editor or secure
input channel for real content, not shell history, env vars or command arguments):

```sh
printf '%s\n' '{"action":"put","namespace":"demo","kind":"fact","content":"Use bounded retries"}' |
  uv run local-memory call --socket /run/local-memory/vault.sock
printf '%s\n' '{"action":"grant","uid":1001,"task":"demo-task","scopes":["demo"],"actions":["search","read","propose"],"ttl":300}' |
  uv run local-memory call --socket /run/local-memory/vault.sock
```

Replace 1001 with the distinct restricted OS user's UID. The grant returns a
bearer token; hand it to the task through a protected channel, never the model
prompt or shell history. From that identity use the Python IPC client
or CLI with JSON stdin: `{"action":"search","token":"...","query":"bounded retries"}`.
A same-UID agent is an owner, **not an isolated deployment**. Revoking a lease,
expiry, or service restart denies future requests; it cannot erase content already
returned. Stop the service to lock the vault; Python cannot guarantee RAM wiping.

### API
Owner-only actions: `put(namespace,kind,content)`, `inspect(id)`,
`list(after?)`, `review(id,decision=activate|revoke)`, `edit(id,content)`,
`grant(uid,task,scopes,actions,ttl)`, `revoke_lease(target_token)`,
`register_credential_operation(namespace,secret_id,url)`, `audit(after?)`. List/audit return at most 20 entries per page, sorted by opaque
ID; pass the last ID as `after`. Audit is not a tamper-proof ledger.
Optional `use_credential()` requires a grant with an exact `credential_operation_id`. Agent actions require a capability: `lease_status()` (no record content), `search(query,limit?)`, `read(id)`,
`propose(namespace,kind,content)`, and optional `deliver(content)` with a dedicated owner-selected result namespace. Proposals are inactive until owner review; results remain immutable owner-only evidence.
Facts are evidence, not policy. Owner-approved skill/document authority is
explicit metadata, not protection against instructions embedded in model input.

## Deployment and recovery
See [DEPLOYMENT.md](docs/DEPLOYMENT.md) for administrator setup, sandbox probe,
backup, restore, verification, key rotation and explicit document import.
The v0.3 vault schema is unchanged; stop the service before upgrading and
verify a backup first. No automatic native Hermes migration.

## Migration and attribution
The old v0.2.0 API is intentionally incompatible. Its source is retained in
Git commit e92accfdf008d68fe74db855f5c40de6c2eae592. No existing database,
Hermes memory, skill or session is automatically migrated or removed. Explicit
owner UTF-8 import and encrypted backup/restore are available. Do not copy real data into this prototype yet.

Research influences and comparison projects: [SP-Mem](https://github.com/Jensassss/SP-Mem),
[Compartment](https://github.com/MaxFreedomPollard/Compartment),
[ZMem](https://github.com/zerkerlabs/zmem), [Agent Vault Protocol](https://github.com/inflectiv/agent-vault-protocol),
[Fides](https://github.com/microsoft/fides). See the roadmap for the specific
hypotheses; no claim of invention or superiority from overlapping functionality.
