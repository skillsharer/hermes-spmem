# Secure memory in Hermes Desktop

This experimental source patch adds a panel to **Settings → Memory & Context → Persistent memory**. It targets [Hermes revision 59ddb548](https://github.com/NousResearch/hermes-agent/commit/59ddb5483fa01671593b8ecaf3583566c0d1aa0a). It changes the Desktop renderer and the Python backend. Installing the provider alone leaves a packaged Desktop app unchanged.

## Try it in a development checkout

Use a separate, clean Hermes source checkout. Keep the owner editor in the trusted owner account. Use synthetic data for the task account. From the root of this provider repository, with the Hermes backend's virtual environment activated, run the following in a POSIX shell or Git Bash. Replace the first path.

```sh
HERMES=/absolute/path/to/hermes-agent
PATCH="$PWD/integrations/hermes-desktop/secure-memory.patch"
git -C "$HERMES" rev-parse HEAD
git -C "$HERMES" apply --check "$PATCH" && git -C "$HERMES" apply "$PATCH"
python -m pip install .
```

Compare the printed revision with the pinned commit before applying. Use the same checkout for both the backend and renderer. Follow the [profile and lease setup](../../docs/HERMES.md) for a disposable restricted task profile. The CLI trial runs a separate temporary profile and cannot provision an existing Desktop session.

In the **task backend's** environment set `LOCAL_MEMORY_DESKTOP_STATUS=1` to opt in to sharing permission metadata. Restart the backend. Run the patched Desktop development build against that local backend. With the pinned Node and pnpm versions from Hermes pm/lock.json, the renderer tests and Desktop development command are

```sh
cd "$HERMES"
pnpm install --frozen-lockfile
pnpm --dir apps/desktop exec vitest run src/app/settings/memory/memory-layers.test.tsx
pnpm --dir apps/desktop dev
```

Open the settings page with secure_memory active. Select **Refresh access** to recheck the grant. **How to open** explains how to start the [owner editor](../../docs/OWNER_EDITOR.md) in a separate trusted account. It cannot run commands, elevate privileges or accept a password. Do not copy the owner's files into the task profile.

## What the status means

Only the saved active provider is eligible. A draft selection does not reveal permissions. A successful snapshot lists permitted actions and the remaining seconds when queried. The display clears the snapshot on expiry, profile change or refresh. Revocation between checks may leave a stale label until refresh. The service enforces permissions on each request. The snapshot grants no access. There is no background polling.

The existing GET /api/memory route is also used outside Desktop. With the flag enabled, clients authorized to see that profile's memory status may see action names and lifetime. Keep this disabled on shared gateways. The added fields exclude namespaces, paths, lease tokens, owner identity and record content. The panel uses English strings. Upstream localization and packaged-app testing remain open.

## Remove

Unset LOCAL_MEMORY_DESKTOP_STATUS and restart the backend to stop returning the snapshot. From the original shell with the same absolute paths, reverse only this patch after checking for conflicts.

```sh
git -C "$HERMES" apply --reverse --check "$PATCH" && git -C "$HERMES" apply --reverse "$PATCH"
```

Restart the development build. Removing the patch does not change the provider, profiles or vault.
