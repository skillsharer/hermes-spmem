# Implementation roadmap and release gates

The objective is measurable improvement over stock Hermes and a realistically
hardened Hermes, not merely adding encryption or claiming new algorithms.
Release numbers refer to planned milestones, not promises. Keep the existing
repository name until the maintainer renames it.

| Version | Scope | Gate before moving forward |
|---|---|---|
| 0.3.0 foundation | Encrypted exact-value records, independent local Linux IPC, UID-bound task leases, review/authority, owner editing, audit, synthetic benchmark | Wrong key/tamper rejection, zero unauthorized reads in test cases, no plaintext canaries, deterministic benign recall; report limits |
| 0.4.0 deployment (implemented prototype, runtime gate open) | Trusted launcher and dedicated service identity, isolated whole task process, separate concurrent task identities, OS-level egress restriction, lifecycle, verified import/backup/restore, key rotation; evaluate SQLCipher vs encrypted-row backend | Real two-UID adversarial tests, restricted filesystem/network probes, restart/recovery, canary scans including logs and backups; platform-specific gates in PLATFORMS.md |
| 0.4.1–0.4.3 cross-platform | Native macOS/Windows service, OS-specific isolation, common principal abstraction | Separate platform release gates; see [PLATFORMS.md](PLATFORMS.md) |
| 0.5.0 native Hermes (provider implemented) | Native provider, pinned contract, local prefetch/tools/optional evidence proposals, explicit native-store config and preflight | Genuine base-class contract test; full runtime gate remains open |
| 0.5.1 protected runtime (bootstrap implemented) | Explicit RAM-backed native profile and selected owner-authored SOUL/skills; no native history retention; local one-shot CLI handoff | Real container/host checks and actual Hermes + local inference canaries pending |
| 0.5.2 encrypted result delivery (implemented) | Owner-scoped one-time result receipt, bounded native terminal event capture, optional real Hermes probe | In-process and emitter tests passed; actual Hermes/container probe and egress gates pending |
| 0.5.3 Hermes quick start and optional credential checks (implemented) | Offline provider demo, disposable connection, fixed one-use bearer GET | Synthetic provider and mocked transport tests passed. Live validation pending |
| 0.5.4 memory comparison (partial) | Compare native shared and project profiles with scoped retrieval, verify native plugin discovery | Component measurements recorded. Full CI and model session pending |
| 0.5.5 Desktop connection (provider implemented, GUI verification pending) | Provider discovery in Desktop, read-only connection and lease status, lock on expiry and profile switch | Test two concurrent profiles and deny fallback to native storage. Keep owner authentication outside the agent |
| Runtime verification before embedded owner editing | Run native IPC and full Hermes with a local model, evaluate encrypted resumable sessions | Verify tool access, persistence, exports and egress. Measure utility and overhead against stock Hermes |
| 0.6.0 offline owner editor (implemented) | Separate Tk window, existing vault passphrase, exclusive lock, timed close, proposal decisions and revision history | Controller tests passed. GUI and OS validation pending |
| 0.6.1 live owner editor (implemented) | Owner-only socket or pipe, read-only local passphrase check, service instance binding, metadata listing, refresh | In-process lease continuity and restart denial passed. Real desktop, socket and pipe validation pending |
| 0.6.2 Desktop settings (source patch) | Profile-specific permission snapshot, expiry, refresh and separate owner instructions | Patch application and backend filtering tested. Full Vitest and packaged app checks pending |
| 0.6.3 Desktop setup (developer preview) | Separate development package, check, install and remove with source verification | Fixture round trip tested. Pinned upstream CI, packaged rendering and SDK migration pending |
| 0.7.0 standalone Desktop status | Settings page and opt-in status RPC through public hooks | Local simulated SDK and response tests passed. Full registry, React CI and packaged Electron checks pending |
| 0.7.2 GUI install and plaintext checks | Test Electron installer against a local Git fixture, scan synthetic trial artifacts after chat | Desktop install helper and scanner controls passed. Packaged Electron, full Hermes run and OS containment pending |
| Next desktop integrity and owner UX | Trusted ingress identity and conservative lineage, confidentiality inheritance, version-specific revocation, owner review and editing in native Hermes Desktop, separate admin auth; optional FTS/semantic retrieval if measured | Poisoning persistence/activation/repair tests; provenance cannot be self-promoted; GUI/CLI parity and no persistent plaintext copies; evaluate indexing quality |
| Planned evaluation | Repeatable stock/hardened/plugin/overlap baseline, ablations (encryption, scope, review individually), independent security review, performance tuning based on profiles | Publish raw synthetic runs, configs, pinned revisions, hardware, failures, confidence intervals, no cherry picking |
| 1.0 | Stable APIs, documented deployment, upgrade/recovery, supported platforms, threat model checked against real setup | Community review, release checklist, no unresolved high-severity issues within declared threat model |

## v0.4 status
v0.4.3 adds the optional isolated local container backend and integration probes.
Actual engine and native macOS/Windows isolation gates remain open. No fallback
to unrestricted tasks. See [container deployment](CONTAINERS.md).
v0.4.2 implements native Windows NTFS and pipe service; real Windows CI and
platform isolation gates remain open. See [Windows setup](WINDOWS.md).
Offline maintenance, one lease per UID, systemd launcher and probe scripts are
implemented. Local unit and recovery benchmarks pass, but local execution
blocks Unix sockets and has no running systemd manager. The genuine distinct
UID CI probe and manual sandbox probe are release gates, not claimed passes.
SQLCipher comparison remains an explicit unmeasured tradeoff, not a completed
head-to-head benchmark. Complete these gates before trusting production data.

## Research design decisions
- Compartment already offers encrypted local memory, review/ACL-related features
  and a Hermes plugin; compare actual documented setup rather than assume novelty.
- ZMem supplies a useful model of typed memory, provenance and lifecycle;
  Agent Vault Protocol motivates session capabilities and explicit permissions.
- Fides and CaMeL motivate deterministic authority/data-boundary enforcement;
  IntentCap motivates task-limited capabilities; MemoryDojo/MemSecBench motivate
  measuring persistent poisoning, activation and repair separately.
- NIST SP 800-207 / IAM-style least privilege: trust neither agent-supplied role
  nor model classification as authorization. Default deny, trusted task grant,
  bounded duration and exact namespaces. Do not build a new general IAM system.
- SP-Mem motivates separating useful information and sensitive values; this
  prototype retains exact content and separates release from retention.
- SQLCipher was the earlier candidate; v0.3 uses standard-library SQLite plus
  the maintained cryptography library because native SQLCipher is not installed
  in the development environment. The encrypted-row scan is intentionally simple,
  but scales poorly (including audit). Benchmark before changing storage.
- No mandatory local embedding classifier, remote memory API, vector DB, custom
  encryption primitive, Merkle graph, hardware vault or general credential broker.
  Reuse upstream features where sufficient. Do not treat encryption or task
  scoping as novel by itself; the hypothesis is their integration and measured
  security/utility tradeoff at the full Hermes boundary.

## Definition of done for the community proposal
Demonstrate added benefit against hardened Hermes, not just stock. If hardened
Hermes or another existing project achieves the same results with less complexity,
prefer improving that project. Publish failed tests and benchmark limitations;
do not claim resistance to running root or leakage of already released context.
