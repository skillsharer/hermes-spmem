# Native Hermes provider (experimental)

For Desktop discovery, lease status and switching behavior see [Desktop connection status](DESKTOP.md).

Start with the [offline demo and live connection guide](QUICKSTART.md).

This package implements the public Hermes memory-provider interface. No SP-Mem,
external embedding service, memory API, or remote transport is used for memory retrieval. It is an
integration milestone, **not an end-to-end secure Hermes distribution**.

Target revision: [NousResearch/hermes-agent @ 59ddb548](https://github.com/NousResearch/hermes-agent/tree/59ddb5483fa01671593b8ecaf3583566c0d1aa0a).
Relevant upstream contracts: [provider](https://github.com/NousResearch/hermes-agent/blob/59ddb5483fa01671593b8ecaf3583566c0d1aa0a/agent/memory_provider.py),
[discovery](https://github.com/NousResearch/hermes-agent/blob/59ddb5483fa01671593b8ecaf3583566c0d1aa0a/plugins/memory/__init__.py),
[manager](https://github.com/NousResearch/hermes-agent/blob/59ddb5483fa01671593b8ecaf3583566c0d1aa0a/agent/memory_manager.py).
Compatibility with other revisions is not asserted.

For the next-stage disposable task bootstrap see [protected runtime v0.5.1](PROTECTED_RUNTIME.md).

## Synthetic test setup

1. Install this package into the **same Python environment** as the pinned Hermes,
   from a trusted checkout: `python -m pip install /path/to/hermes-spmem`.
   Hermes discovers the `secure_memory` pip entry point. Do not install code
   from the task or use a multiplexed gateway; one fresh primary session per task.
2. Run the existing owner service under a different OS identity. Give the
   restricted task identity a short lease for the exact namespaces and actions
   needed. See [deployment](DEPLOYMENT.md), [containers](CONTAINERS.md) and
   [Windows](WINDOWS.md). Use synthetic data only until platform gates pass.
3. Set up a fresh disposable task Hermes home, not the existing user home.
   In the Linux sandbox/container, place it on the temporary /work filesystem.
   Do not copy native memory, skills, SOUL.md, credentials, or past sessions.
   Provide the following explicit config.yaml fragment:

   ```yaml
   memory:
     provider: secure_memory
     memory_enabled: false
     user_profile_enabled: false
     prefetch_spill_enabled: false
     nudge_interval: 0
   agent:
     disabled_toolsets: [session_search]
   ```

   Keep the memory toolset enabled for provider tools. A provider installed via
   pip runs in process; upstream plugin host isolation can refuse it. Do not
   bypass that policy on an existing deployment. Use a disposable test profile.
4. The trusted launcher sets these bindings (no credential value in environment):

   | Key | Value |
   |---|---|
   | HERMES_HOME, LOCAL_MEMORY_HERMES_HOME | Same absolute fresh profile path |
   | LOCAL_MEMORY_SOCKET, LOCAL_MEMORY_OWNER_UID | POSIX local socket and expected non-task service UID |
   | LOCAL_MEMORY_PIPE, LOCAL_MEMORY_OWNER_SID | Windows local pipe name and expected non-task service SID, instead of POSIX keys |
   | LOCAL_MEMORY_TOKEN_FILE | Absolute protected task lease file, or systemd CREDENTIALS_DIRECTORY/memory-token |
   | LOCAL_MEMORY_WRITE_NAMESPACE | Optional single granted namespace for proposals |
   | LOCAL_MEMORY_CAPTURE_TURNS | Default 0; optional 1 with granted proposal scope |

   The systemd and container launchers already deliver the socket identity and
   token; set the profile bindings inside a trusted task entry script.
   The service validates UID/SID and token on every request.
5. In the exact task environment, run `local-memory-hermes-check`.
   Stop if it exits nonzero. This checks the selected profile, explicit config
   fragment, provider discovery via Hermes' own loader, and live lease.
   It does not validate all effective overrides or enforce the whole runtime.
   Only then start a local test session. Configure the primary and auxiliary
   models locally; the existing isolated backends deny IP access, so providing a
   suitable local inference channel needs a separate deployment experiment.

## Behavior

- Prefetch: local deterministic lexical ranking, at most five records, 6,000
  characters of serialized reference data, no cache or embedding calls.
- Tools: search, bounded record read, and submit an inactive proposal. Schema
  names are registered before initialization; the active schema is filtered by
  the lease. No owner actions, secret retrieval, arbitrary namespace selection
  or self-activation. The service, not tool schema, is the enforcement point.
- Turn capture: disabled by default; optional capture of the two text arguments
  delivered by Hermes (which it redacts). Only inactive evidence is written.
  No raw tool/message list is copied. Redaction is not a guarantee of no secrets.
- Expiration, revocation, unavailability or changed/reset/rewound session: no
  new memory is disclosed. Resume and non-primary contexts are denied. Obtain
  a fresh process and lease for a new task.
- Owner can inspect/edit/review via existing CLI and encrypted record service.
  The provider does not change Hermes Desktop or automatically load executable
  native skills or SOUL.md; it returns permitted skill/document content as
  untrusted reference data. Do not interpret that label as injection prevention.

## Remaining security gates

Upstream catches provider failures and may keep the agent running. This plugin
fails closed **on its own access path**, not on the entire Hermes session. Native
memory flags are independent of provider selection. Session DB (state.db),
SOUL.md, skill files, logs, exports, prompt construction, tool output, shell
tools, auxiliary models and actual inference traffic remain outside this
provider. A disposable filesystem reduces persistent plaintext but does not
prevent runtime disclosure, swap, crash dumps, or host-root compromise.
An allowed record may be copied by a prompt-injected model. The context label,
bounded output and short lease reduce exposure but cannot prevent such copying.
See [one-use credential checks](CREDENTIAL_USE.md) for the optional HTTPS tool.

No automatic migration or deletion of old Hermes data. An owner may import
approved files using the existing trusted import mechanism, then review them
before use. Keep the original encrypted/offline backup before any manual cleanup.

The next gate is a real isolated end-to-end Hermes test with a local model and
canary scans across native persistence, tool/export surfaces and network paths.
