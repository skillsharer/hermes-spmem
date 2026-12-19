# Proposal for Hermes maintainers

**Update for v0.7.0** — the [standalone status page](../../docs/STANDALONE_DESKTOP.md) uses the existing registerSettingsPage and register_rpc APIs. No upstream change is required for that approach. The draft below is relevant only if maintainers want a common interface across providers.

## Could the Desktop SDK expose profile-scoped memory permissions?

A provider may be installed and responding while the current task has only search permission or its access is about to expire. A ready badge alone leaves users guessing whether they can read records or submit changes.

We propose an optional provider hook for a short-lived access snapshot and a read-only SDK method for the current profile. A Desktop plugin could display it through a registered settings page. Existing providers would need no changes.

An example response follows.

```json
{"actions":["read","search"],"remaining_seconds":120}
```

The backend should resolve the selected connection and saved profile before querying its active provider. Restrict results to reviewed action identifiers and bounded lifetime. Exclude credentials, scope names, record IDs, file paths and arbitrary display text. A disabled hook, unsupported provider, invalid response or error should return no snapshot. Treat this as display information only. Enforce access on the service for every operation.

The renderer should discard stale responses after a profile or connection switch, clear expired snapshots and support manual refresh. Tests should cover concurrent profiles, a pending request during a switch, a revoked grant, malformed payloads and providers that implement no hook.

Would a generic provider hook and SDK accessor fit the existing profile routing model, or is there already a supported API that supplies this information?

## Local contribution checklist

This is a discussion draft. No issue or pull request has been submitted. The [Hermes contribution rules](https://github.com/NousResearch/hermes-agent/blob/59ddb5483fa01671593b8ecaf3583566c0d1aa0a/CONTRIBUTING.md) direct memory providers to standalone distribution. The current source patch illustrates the interaction for developers. Keep it out of the catalog submission.

- Confirm the supported SDK route with maintainers. Replace the source patch with a plugin using public APIs and a registered settings page.
- Keep provider installation independent. Ensure the catalog artifact excludes developer tooling and any source patching.
- Test the actual Desktop build on each supported OS. Record behavior with the vault unavailable, native memory enabled and multiple profiles.
- Follow the [catalog admission checklist](https://github.com/NousResearch/hermes-agent/blob/59ddb5483fa01671593b8ecaf3583566c0d1aa0a/plugin-catalog/README.md). Validate the manifest and dependencies, disclose local IPC and optional credential traffic, and pin the reviewed revision.
