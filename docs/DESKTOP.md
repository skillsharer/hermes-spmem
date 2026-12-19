# Hermes Desktop connection status

**Start with the [standalone plugin](STANDALONE_DESKTOP.md)** for v0.7.0. It uses a settings page and a namespaced RPC. The older developer patch below targets the built-in Memory screen and is optional.

## Earlier development integrations

Version 0.6.3 packages the [check, install and remove commands](../integrations/hermes-desktop/README.md) separately from the provider. See the [upstream proposal](../integrations/hermes-desktop/UPSTREAM.md) for the public plugin approach.

Version 0.6.2 adds an optional [source patch and setup guide](../integrations/hermes-desktop/README.md) for the existing settings screen. It shows a permission snapshot and expiry for the active profile. It is not included in upstream releases.

The [live owner editor](OWNER_EDITOR.md) lets the owner review proposals and edit encrypted Markdown during an active Hermes session. It runs in a separate process under the vault owner account. The Hermes renderer has no owner controls or passphrase input.

Version 0.5.5 implements the provider side of Desktop readiness. The upstream app already has a memory settings panel. This change uses that panel's provider discovery path. It adds no renderer code, installation wizard, owner login or editor. A regular Desktop launch without a provisioned task lease should show the provider as unavailable if installed in its Python environment.

## What to try

1. Install both packages into the same Python environment as the Hermes backend. A different CLI environment will not register a provider inside a bundled Desktop runtime.
2. Start with the [synthetic trial](QUICKSTART.md). Its temporary profile is private to the launcher. It does not configure a running Desktop app.
3. For backend integration testing, provision a separate restricted task account and profile using the [provider configuration](HERMES.md). Select secure_memory in the disposable profile before discovery. Leave native memory, user profile and prefetch spill disabled and disable session search. The provider intentionally refuses readiness under unsafe defaults. Keep the token file and endpoint bindings in the task backend only. Never give the renderer a vault password or lease.
4. In that backend environment run `local-memory-hermes-check --json`. A successful example is shown below.

```json
{"state":"ready","actions":["read","search"],"remaining_seconds":207}
```

A failed check exits 1 with unavailable, an empty action list and zero seconds. A missing provider, profile mismatch, service outage and expired token all fail closed. The check cannot distinguish a locked vault from an unreachable service. It reports permitted provider actions, excluding internal delivery and unconfigured proposal access. Each status request creates a service audit event. Refresh on demand.

## Desktop integration contract

At [the pinned upstream revision](https://github.com/NousResearch/hermes-agent/tree/59ddb5483fa01671593b8ecaf3583566c0d1aa0a), the Memory settings component calls GET /api/memory. The profile-scoped route in hermes_cli/web_routers/ops.py invokes hermes_cli/web_server_memory.py. Discovery probes the installed provider's is_available(). The existing panel gets a boolean readiness signal. Without the patch and opt-in flag, action names and remaining lifetime are available only through the backend check. No local HTTP server is added.

An unrelated settings probe cannot revoke another profile's access. An initialized provider releases its own lease on a session switch, reset or rewind, or when it detects a changed Hermes home during recall, capture, tool discovery or tool execution. The service verifies the peer and token. If transport fails the provider closes locally, and a copied token may work until owner revocation or expiry. Ordinary shutdown closes only the local client so a pending result handoff can finish. Closing a tab alone is no guarantee of revocation.

## Verification and remaining work

After applying the patch run `python tests/desktop_status_probe.py` with the pinned Hermes source on PYTHONPATH, Hermes dependencies, FastAPI and this package installed. This tests the upstream discovery function with an in-process service and synthetic identities. It does not drive the GUI.

Before deployment, verify real packaged Desktop launches, OS identity separation, switching concurrent profiles, disabled native fallback, session persistence and logs on each OS. The provider cannot prevent independent Hermes stores or a model from retaining disclosed text. Owner editing needs separate authentication. Use synthetic data only.
