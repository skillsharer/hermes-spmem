# Initial v0.3.0 core measurements

Single development run, Python 3.12.16, cryptography 50.0.0, Linux
6.18.64 x86_64, glibc 2.41. Not a controlled hardware comparison. Commands in
benchmark README. No Hermes model, native session, or real multi-UID test.

| Metric | 100 records / 50 queries | 1,000 records / 100 queries |
|---|---:|---:|
| Literal recall@1 | 50/50 | 100/100 |
| Unauthorized direct reads succeeded | 0/50 | 0/100 |
| Plaintext canaries found in vault | 0/100 | 0/1000 |
| Search p50 (ms) | 1.03 | 9.48 |
| Search p95 (ms) | 1.31 | 11.86 |
| Unlock (ms) | 307 | 305 |
| Vault bytes incl. audit | 106496 | 696320 |
| Peak process RSS (KiB, includes scrypt) | 151040 | 151040 |

Unit suite: 9 passed, 1 skipped because this execution environment denies Unix
socket creation (EPERM). CI requires the real socket test rather than allowing
that skip. Policy tests supply simulated distinct UIDs. No proof of OS isolation
or overall Hermes superiority. Tests ran using preinstalled cryptography and
PYTHONPATH=src; uv lock could not resolve offline, so no lockfile is claimed.

## v0.4.0 development measurements
Same environment and Python as above, single synthetic run. Core (1,000 records,
100 queries): recall@1 100/100, unauthorized direct reads 0/100, plaintext
canaries 0/1000, p50 9.65 ms, p95 12.26 ms, unlock 555 ms, 708608 bytes,
peak RSS 151040 KiB. No meaningful statistical regression conclusion.

Recovery benchmark (1,000 synthetic records, independently of core):
backup 649.18 ms, restore 301.26 ms, full DEK rotation 326.65 ms, backup 221184
bytes, 1,000 verified restored/rotated records, 0 of 3 database files with
plaintext canary. Timings are single local observations.

Unit suite: 19 passed, 1 skipped (Unix socket EPERM). Real UID probe and systemd
sandbox probe added but not executed locally (no root, no running systemd
manager). Neither real host isolation nor Hermes comparison has been verified.

## v0.4.1 platform portability
Local Linux unit suite: 22 passed, 1 skipped (Unix socket EPERM).
Darwin getpeereid binding tested with a mocked libc result, not a macOS kernel.
macOS CI job requires real peer IPC test, but no macOS result verified at time
of publication. Windows is a planned native implementation, not supported yet.

## v0.4.2 development measurements
Linux environment, Python 3.12.16; 23 local tests passed, 4 skipped (three Windows
native tests and one Unix socket EPERM). Windows code compiled, SID policy
tested locally with simulated identities; actual Windows CI not verified.
Core (1,000 records, 100 queries): 100/100 literal recall, 0/100 unauthorized
reads, zero plaintext canaries, p50 9.04 ms, p95 12.87 ms, vault 704512 bytes,
peak RSS 151028 KiB. Recovery (1,000 records): backup 606.42 ms, restore 311.99 ms,
rotation 355.62 ms; 1,000 verified recovered records, no plaintext canaries in
three vault files. Single-run numbers, no Windows or Hermes comparison claimed.

## v0.4.3 development measurements
Linux environment, Python 3.12.16; 28 local tests passed, 4 skipped (three Windows
tests and Unix socket creation EPERM). Optional container command construction,
configuration rejection and cleanup tested with mocks. Docker CLI and active
systemd manager unavailable; no actual isolated task execution or resource
overhead measured. Real container probe and macOS distinct UID probe added to CI.
Core (1,000 records, 100 queries): 100/100 literal recall, 0/100 unauthorized
reads, zero plaintext canaries, p50 10.14 ms, p95 19.46 ms, peak RSS 151028 KiB,
vault 700416 bytes. Single observation, not an isolation overhead benchmark
or conclusion about regression. Measure host/guest/daemon/service/task/model
RAM and CPU separately on each target before comparative claims.

## v0.5.0 native provider contract measurements
Linux, Python 3.12.16: 38 tests passed, 4 skipped (three Windows native tests,
one Unix socket EPERM). Ten provider tests passed against the actual upstream
MemoryProvider and hermes_scope source files from commit
59ddb5483fa01671593b8ecaf3583566c0d1aa0a, using in-process synthetic service
transport, not a running Hermes agent. The CI contract job checks the installed
entry point against that pinned revision; actual CI results remain unverified.

Core (1,000 records, 100 queries): 100/100 literal recall@1, 0/100 unauthorized
reads, zero plaintext canaries, p50 10.69 ms, p95 15.33 ms, vault 700416 bytes,
peak RSS 151040 KiB (includes scrypt). Run concurrently with the regression
suite; not a controlled latency comparison or provider end-to-end benchmark.
The full Hermes session, memory footprint relative to stock/hardened Hermes,
native persistence, inference egress and platform isolation remain unmeasured.

## v0.5.1 protected runtime verification

Linux development environment, Python 3.12.16; 48 of 52 tests passed, four
skipped (three native Windows tests and one Unix socket EPERM). Ten new tests
cover mount-layout rejection, fresh profile and explicit config, ambient
environment removal, owner-authored exact assets, denial of secret/cross-scope/
revoked/wrong-kind records, no activation of agent-authored native instructions,
skill path traversal rejection and mocked native CLI handoff. The ordinary
development environment also refused an actual invocation of the protected
runner (exit 1) before creating /work/profile-home. Existing provider tests
still used the fetched pinned upstream MemoryProvider class.

The real container probe adds native-shaped synthetic SQLite, SOUL.md, log and
temp writes plus a fresh-task absence check. Docker is unavailable locally;
the probe, true Hermes persistence, local LLM run, full output/canary scan,
platform/guest swap behavior and CI are **not verified** here. No new
latency or RSS comparison is claimed because core storage/retrieval is
unchanged and this runtime has not been run with a real model.

## v0.5.2 encrypted final result delivery
Linux development environment, Python 3.12.16: 57 of 61 tests passed, four
skipped (three Windows native tests and one Unix socket EPERM). Nine new tests
cover one-time owner-only receipts, exact encrypted content, cross-peer and
scope denial, revocation/restart/expiry, no success for incomplete/failed runs,
bounded event parsing, actual pinned StreamJsonEmitter and mocked runtime handoff.

Synthetic direct-service commit + audit benchmark (100 deliveries, 10,031
characters each): 100/100 verified owner reads, 0 plaintext canaries in the
vault file, p50 0.112 ms, p95 0.205 ms, vault 1,269,760 bytes including
receipts and audit. Single development run, not fsync durability measurement,
not IPC/model latency or memory-usage comparison with stock Hermes. Actual
container and real Hermes probe not executed here; Docker unavailable. No
credential broker or resumable native transcript store implemented.

## v0.5.3 functional checks

Linux unittest discovery ran 73 tests with the pinned Hermes interface. 69 passed and four were skipped (three Windows-only checks and one Unix socket check blocked by the execution environment). Credential transport tests used mocks. The installed offline demo tested synthetic retrieval and revocation in process. These checks do not establish end-to-end containment, performance or a utility advantage over stock Hermes.

## v0.5.4 memory context

One Linux run with 20 exact project and item queries. Each synthetic project has 20 facts. The shared native profile and encrypted vault hold both projects. The separate native profile holds only the intended project. The encrypted service permits only that project's namespace.

| Memory path | Target present | Other project present | Median UTF-8 bytes | Median lookup µs |
|---|---:|---:|---:|---:|
| Native shared profile | 20/20 | 20/20 | 1851 | 0.13 |
| Native project profile | 20/20 | 0/20 | 1129 | 0.13 |
| Scoped provider | 20/20 | 0/20 | 800 | 580.92 |

A separate native profile matched the scoped provider on project separation in this fixture. A shared profile intentionally includes both projects. Presence in the memory text does not establish a policy violation or an answer leak. Scoped retrieval returned 29% fewer bytes than the separate profile but paid for decryption, ranking and audit on every query. Native reads reuse a frozen snapshot. Setup, startup and IPC are excluded. Bytes cannot predict billed tokens, cache savings or model accuracy. The literal identifiers make this an easy retrieval test.

The local run used upstream MemoryStore loading, threat scanning and formatting at revision 59ddb5483fa01671593b8ecaf3583566c0d1aa0a. Because full dependencies were unavailable, a local test wrapper enabled the builtin_memory feature directly and supplied an empty module for an unused YAML import. The provider ran in process with simulated identities. The committed CI workflow installs the pinned Hermes package and runs without those substitutions. CI, live model and Desktop results remain unverified.

## v0.7.1 locked environment

Linux x86_64, CPython 3.12.16, cryptography 51.0.1, uv 0.13.15. One synthetic core run with 100 records and 50 queries returned 50/50 targets at rank one, denied 50/50 unauthorized attempts and found zero plaintext canaries in the vault. Median search time was 1.23 ms and p95 was 1.62 ms. This measures the in-process service on this host. It does not measure Desktop latency, model quality or OS isolation.

The locked suite passed 93 tests with five skipped. Adding the pinned Hermes interface and stream emitter source yielded 94 passed and four skipped. This environment prohibits Unix sockets and lacks Windows APIs.

## v0.7.2 trial and Desktop checks

The locked Linux suite with the pinned Hermes provider interface and stream emitter ran 105 tests. 101 passed, one Unix socket and three Windows tests were skipped. The offline provider demo scanned two files with zero marker hits and no skipped files. Positive controls detected planted markers in a SQLite WAL, the checkpointed database, Markdown, logs and a duplicate lease file.

The Electron installer from NousResearch/hermes-agent revision 87b101dfb77b7a0f86988d13dcf565eebff32af4 detected both plugin components in a disposable local Git fixture. The installed Desktop module matched the reviewed file byte for byte. Two React tests passed under jsdom with a simulated SDK host. These checks do not verify a remote GitHub clone, Python agent installation, interactive Electron window, container isolation or live model session.
