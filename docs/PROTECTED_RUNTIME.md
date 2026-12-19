# Disposable native Hermes runtime (experimental v0.5.1+)

For optional encrypted final output introduced in v0.5.2, see [result delivery](RESULT_DELIVERY.md).

**Only use synthetic data until the real runtime gates pass.** This is a
protected-profile bootstrap on top of the existing sandbox, not an independent
sandbox, a fork of Hermes or an encrypted replacement SQLite implementation.
Pinned Hermes revision: see [HERMES.md](HERMES.md). Its native persistence is
profile-scoped; upstream `hermes_state.SessionDB` now forwards to
`persistence_assembly.open_persistence(profile_scope())`. Hermes may also write
JSONL session rescue/history, logs, skills, configuration and cached outputs.
Instead of patching every writer, keep the entire mutable profile ephemeral.

## Runtime boundary

                       owner edits and chooses record IDs
                                      |
                 encrypted vault   <- service (UID + lease)
                                      |
                 isolated task       runtime bootstrap
                                      |
                 /work/profile-home/.hermes (tmpfs)
                 state.db, JSONL, SOUL.md, skills, logs, config
                                      |
                  fresh single-query Hermes CLI (memory toolset)
                                      |
                 trusted inference server on private loopback

Both launchers now request a swap limit of zero for tasks and no core dumps.
Docker task /work, /tmp and /var/tmp are explicit tmpfs with nosuid,nodev,noexec.
The systemd launcher uses explicit tmpfs for all three rather than disk-backed
PrivateTmp. The protected runner verifies the Linux mount table, read-only
root, absence of nested task mounts, selected writable mounts, restricted
identity/capabilities, loopback-only interfaces and cgroup v2
`memory.swap.max=0`. It refuses an inconclusive check; no fallback to a normal
profile. The guard supplements the trusted launchers; it does not attest the
whole kernel or prevent a hostile container engine/admin from lying.

A fresh directory is created exclusively. HOME, HERMES_HOME, temporary files,
and XDG paths are set before Hermes imports. Ambient API keys, proxy settings,
profile overrides and PYTHONPATH are not forwarded. Config is generated, not
copied from a user's profile; native memory stores, external skill discovery,
inline shell, telemetry upload/collection and update checks are disabled.
Only the memory toolset is selected and session_search is explicitly disabled.
Actual tool availability and effective configuration need live Hermes testing.

## Owner-controlled initialization

In the trusted owner CLI, create active owner-authored records:

- `fact` or `document`: task prompt.
- `document`: optional SOUL.md, explicitly selected by record ID.
- `skill`: optional Markdown skill, selected as `name=record-id` (use a valid
  Hermes SKILL.md, with the selected name matching its metadata). At most eight.
  Only SKILL.md is materialized; no scripts, support files or archives.

Grant only the required namespaces with read permission. All selections must be
active, owner-authored, granted records of the expected kind. SOUL and skill
records also require instruction authority. Agent proposals cannot seed native
instructions even after activation; the owner can explicitly create a
new owner-authored record through the owner interface. Old revoked IDs fail
rather than silently selecting the latest record. The ordinary provider still
recalls approved records as reference data. Native SOUL and selected skills
are intentionally instructions, not a protection against malicious owner content.

The owner may edit records using the existing encrypted edit/review interface;
use the returned new record ID for future tasks. The bootstrap does not edit,
migrate or delete existing Hermes profiles. No automatic synchronization of
task-side changes back into owner records.

## Test invocation (local container guest only for inference)

Build a **trusted** image with the pinned Hermes and this package installed
into the same interpreter, plus an already installed local OpenAI-compatible
inference server and model. The repository's basic Dockerfile has no Hermes
or model installed. A trusted task entry script must start the server on
127.0.0.1:8000 inside the task's private network, then wait for readiness and
exec the following command. No host model port, API keys, external URL, network
proxy, arbitrary CLI flags, raw prompt argument, or host mounts are supported.

```sh
/usr/local/bin/python -I -m local_memory.hermes_runtime \
  --prompt-id PROMPT_ID --soul-id SOUL_ID --skill demo=SKILL_ID \
  --model LOCAL_MODEL_NAME --port 8000 \
  --write-namespace demo --capture-turn
```

Omit --soul-id and --skill when not needed. Omit --capture-turn and
--write-namespace for a read-only task. Capture requires a proposal grant.
Prompt and asset IDs are non-secret opaque identifiers, not their content.
Only the protected script, non-secret IDs and model selector belong in launcher
arguments. The task calls the native one-shot CLI in-process (no plaintext
prompt in OS argv or env), fixed numeric loopback URL and a non-secret dummy
API key. There is no remote inference routing implemented here. The OS network
boundary must remain active even if Hermes attempts a fallback.

The existing systemd AF_UNIX-only sandbox cannot connect to this HTTP loopback
inference interface. Its tmpfs hardening is useful, but a working systemd
inference integration is pending. macOS/Windows can use a local Linux
container engine, subject to the same cgroup/mount checks and platform tests;
native protected launchers on those systems remain pending.

## Retention and limitations

Only reviewed encrypted vault records persist by design. Optional turn capture
uses the provider's existing redacted text proposal mechanism: encrypted
inactive evidence, not a complete native session backup or guaranteed delivery.
No native history/resume/export across task destruction; outputs are not
forwarded to stdout or a host file. To inspect captured proposals use the
trusted owner interface. If neither capture nor result delivery is enabled, task output may be lost entirely.
Raw transcript/attachments/tool output are not automatically archived.
Optional owner-approved final output is available in v0.5.2 via [result delivery](RESULT_DELIVERY.md); an encrypted resumable session store remains a future milestone.

During a live task, native files are plaintext **in tmpfs** and visible to
processes in that task. Deletion/destruction is not RAM zeroization. The
trusted host/guest/engine, kernel, hypervisor, page accounting, backups and
host/VM hibernation must be secure; host root and compromised local model remain
outside the threat guarantee. A non-secret lease can still be read by task
code and used within its limited permissions. Keep the offline runtime disconnected. The [optional credential check](CREDENTIAL_USE.md) requires a network-enabled owner service.
No claim of solving prompt injection or protecting all Hermes execution modes.

The container probe now exercises the kernel guard, writes synthetic SQLite,
SOUL, log and temp fixtures, and checks that a second task has none of them.
It does not run Hermes. The unit suite exercises exact owner-controlled
materialization and mocked native CLI handoff. Real container/host runs,
native Hermes state DB, output capture, local inference and adversarial tools
still require end-to-end testing before production or comparative claims.
