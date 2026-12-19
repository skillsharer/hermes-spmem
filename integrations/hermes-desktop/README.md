# Secure memory in Hermes Desktop

This experimental source patch adds a panel to **Settings → Memory & Context → Persistent memory**. It targets [Hermes revision 59ddb548](https://github.com/NousResearch/hermes-agent/commit/59ddb5483fa01671593b8ecaf3583566c0d1aa0a). It changes the Desktop renderer and the Python backend. Installing the provider alone leaves a packaged Desktop app unchanged.

## Try it in a development checkout

The provider and Desktop patch tool are separate distributions. Run `python -m pip install .` at the provider repository root for normal provider discovery. Only install the developer tool if you want to modify a trusted, disposable Hermes source checkout. It does not modify signed applications, profiles, credentials or vaults.

From the provider repository root, with the Hermes backend's virtual environment activated, use the same commands in a POSIX shell or PowerShell. Substitute your checkout root in both commands.

```sh
python -m pip install ./integrations/hermes-desktop
local-memory-desktop check "/path/to/hermes-agent"
local-memory-desktop install "/path/to/hermes-agent"
```

For a one-off check without installing the developer tool, use `python integrations/hermes-desktop/desktop.py check "/path/to/hermes-agent"`. Git must be on PATH. The tool works offline and verifies the checkout revision, the four target files and patch applicability. Repeating install is safe. Staged changes to the target files, unexpected contents or a partial installation stop the command. Inspect your changes before retrying. No reset, stash, commit, download or build runs automatically. The tool checks source files only. It cannot confirm which build a running Desktop is using.

If your Hermes revision differs, keep it intact and create a separate worktree from a trusted clone containing the pinned commit.

```sh
git -C "/path/to/hermes-agent" worktree add --detach "/path/to/hermes-trial" 59ddb5483fa01671593b8ecaf3583566c0d1aa0a
```

Use the trial directory for the commands above. Keep the owner editor in the trusted owner account and use synthetic data for the task account.

Use the same checkout for both the backend and renderer. Follow the [profile and lease setup](../../docs/HERMES.md) for a disposable restricted task profile. The CLI trial runs a separate temporary profile and cannot provision an existing Desktop session.

In the **task backend's** environment set `LOCAL_MEMORY_DESKTOP_STATUS=1` to opt in to sharing permission metadata. Restart the backend. Run the patched Desktop development build against that local backend. With the pinned Node and pnpm versions from Hermes pm/lock.json, the renderer tests and Desktop development command are

```sh
cd "/path/to/hermes-agent"
pnpm install --frozen-lockfile
pnpm --dir apps/desktop exec vitest run src/app/settings/memory/memory-layers.test.tsx
pnpm --dir apps/desktop dev
```

Open the settings page with secure_memory active. Select **Refresh access** to recheck the grant. **How to open** explains how to start the [owner editor](../../docs/OWNER_EDITOR.md) in a separate trusted account. It cannot run commands, elevate privileges or accept a password. Do not copy the owner's files into the task profile.

## What the status means

Only the saved active provider is eligible. A draft selection does not reveal permissions. A successful snapshot lists permitted actions and the remaining seconds when queried. The display clears the snapshot on expiry, profile change or refresh. Revocation between checks may leave a stale label until refresh. The service enforces permissions on each request. The snapshot grants no access. There is no background polling.

The existing GET /api/memory route is also used outside Desktop. With the flag enabled, clients authorized to see that profile's memory status may see action names and lifetime. Keep this disabled on shared gateways. The added fields exclude namespaces, paths, lease tokens, owner identity and record content. The panel uses English strings. Upstream localization and packaged-app testing remain open.

## Remove

Unset LOCAL_MEMORY_DESKTOP_STATUS and restart the backend to stop returning the snapshot. To remove the source changes, run

```sh
local-memory-desktop remove "/path/to/hermes-agent"
python -m pip uninstall local-memory-desktop-dev
```

Rebuild and restart the development app. Removing the patch leaves the provider, profiles and vault intact. Uninstalling the tool by itself leaves any existing checkout edits in place.

See [the public API proposal](UPSTREAM.md) for a path toward a standalone Desktop plugin.
