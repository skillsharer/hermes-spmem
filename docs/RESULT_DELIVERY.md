# Encrypted task result delivery (experimental v0.5.2)

The disposable native profile is intentionally destroyed when the task ends.
This version adds a small durable output channel rather than an encrypted full
native transcript store. It reuses the service's encrypted record transactions,
owner interface, UID/SID-bound capabilities and encrypted backups. No new
database, remote API, network proxy or model dependency is required.

## Contract

- A trusted owner/launcher requests `deliver` in the lease actions and supplies
  a dedicated `result_namespace`. The output namespace is an independent write
  permission, not added to the lease's read/search scopes.
- The service preallocates an encrypted result receipt (opaque random ID,
  selected namespace, task label, principal, status `pending`) at grant.
  The launcher prints only that opaque ID to the trusted operator.
- The restricted task may submit exactly one nonempty final text of up to
  64,000 characters, to its own preallocated receipt. It cannot supply an
  output ID, namespace, task label, kind, or authority. An exact same-content
  retry within the live lease is idempotent; a different second reply is denied.
- Service validates actual OS peer identity and token on every call. Expiry,
  revocation, service restart or a different principal prevents new delivery.
- A completed result is encrypted, atomically committed with the audit entry
  and marked `delivered`. Normal search/read never returns result records,
  even in an authorized input namespace. They cannot be created via put,
  propose, or import, activated as memory, or edited. Owner can inspect/list
  results through the existing authenticated administrative interface. Results
  are evidence, not instructions. An owner may deliberately create a separate
  reviewed memory record if appropriate.
- Failed, abandoned or expired tasks can leave pending receipts; they are not
  fabricated as completed. There is no automatic deletion/garbage collection.
  Receipt IDs remain stable across offline encrypted backup/restore.

The output proves only that a live authorized task delivered text. It does NOT
prove that the text is true, safe, produced by the model rather than compromised
task code, or that every cleanup operation completed. A malicious model may
include sensitive data that it was already authorized to read. Owner inspection
returns plaintext intentionally; use a trusted, non-logging owner UI/terminal.

## Native Hermes handoff

The pinned Hermes `hermes_cli.stream_json.StreamJsonEmitter` writes JSONL:
initial system event, text/tool events, and a terminal result event that
includes the final response and exit code. The protected runtime uses
`cli.main(..., output_format="stream-json")` **in-process** with an in-memory
bounded text sink. Actual stdout/stderr file descriptors are still suppressed
by the launcher/runtime. Tool output and intermediate deltas are not forwarded
or retained by the sink. Events are limited to 512,000 characters each and
8,000,000 characters total. Malformed, incomplete, duplicate, error-bearing,
oversized or nonzero-exit results do not commit. The runner consumes the
upstream `SystemExit` and only reports success after a valid terminal reply
and service commit acknowledgement. If acknowledgement is lost, the owner
can inspect the receipt; the task fails rather than claiming success.

This is not a full native history archive or resumable Hermes session.
Optional turn capture is independent and still disabled by default.

## Operator usage

Use a trusted local Linux engine and locally built image containing the pinned
Hermes and a preinstalled model server. The server must run on private loopback
inside the isolated task. Follow [protected runtime](PROTECTED_RUNTIME.md)
for task entry scripts. With the new flag, that script invokes:

```sh
/usr/local/bin/python -I -m local_memory.hermes_runtime \
  --prompt-id PROMPT_ID --model LOCAL_MODEL_NAME --port 8000 --deliver-result
```

The trusted container launcher invocation adds these arguments before its
usual `-- /absolute/task-entry-script ...` command:

```sh
--action read --action search --action deliver --result-namespace outbox
```

The launcher prints `{"result_id":"..."}` to the owner. After exit, use
the same operator's `local-memory-container ... call` with JSON on stdin:

```json
{"action":"inspect","id":"RESULT_ID"}
```

For native services, the analogous `local-memory call` command uses local
Unix or Windows named-pipe transport. Both trusted launchers support the
delivery permission; the actual one-shot inference runner still requires the
Linux private loopback container configuration. No task result is posted to a
remote server. The model endpoint is separate; never configure external
inference for this protected runtime.

## Verification

- Unit tests exercise output isolation, same-content retry, immutable records,
  denied scope/peer/expiry/revocation/restart, invalid grants, stream bounds,
  missing or duplicate terminal event, failed exit, and no plaintext in vault.
- The pinned upstream emitter contract test uses the real
  `hermes_cli/stream_json.py` when available (CI checks out the pinned commit).
- `tests/container_probe.py` exercises result IPC independently of Hermes.
- Opt-in `python tests/hermes_e2e_probe.py --image sha256:...` uses the real
  pinned Hermes in a trusted prebuilt local image and a deterministic synthetic
  OpenAI-compatible private-loopback server (no LLM/API). It requests a
  permitted and a forbidden record through actual Hermes memory tools and
  checks the committed result. A parent process also [checks transient files](RESIDUE.md) after Hermes exits and before container removal. This probe has NOT run in the current
  environment; model quality, full Hermes integration and host isolation are
  still release gates. The synthetic server's test canaries are intentionally
  passed as test arguments; never repeat that with real secret values.
- `python benchmarks/result_delivery.py --tasks 100` measures in-process
  encrypted commit + audit, excluding IPC/inference and launch costs. Not a
  comparison of overall Hermes memory usage.
