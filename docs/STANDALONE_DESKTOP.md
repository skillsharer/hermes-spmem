# Secure memory in Settings → Plugins

For the guided provider and vault trial, see [Graphical setup](SETUP.md). The Git installation below installs the status panel separately.

Version 0.8.0 provides a standalone, read-only status page. It uses the public Desktop settings and gateway RPC hooks found in [Hermes 59ddb548](https://github.com/NousResearch/hermes-agent/tree/59ddb5483fa01671593b8ecaf3583566c0d1aa0a). No Hermes source changes or renderer rebuild are required by the plugin. Compatibility with individual packaged releases is unverified. Use synthetic data in a separate restricted task profile.

## Install from the Desktop GUI

The standalone plugin has two parts. Its Desktop component draws the page and its agent component answers the status request. The encrypted memory provider is a separate Python dependency. A successful GUI install does not provision a vault, choose the provider or create a lease.

1. Complete steps 1 and 2 below for the restricted task profile. Use the native Desktop app connected to that gateway.
2. Open **Capabilities → Plugins**. Select **+ (Install from Git)**. Use the repository field and paste this exact value.

   ```text
   https://github.com/skillsharer/hermes-spmem
   ```

3. Choose **Review repository**. Under **Advanced**, pin the full 40-character commit you reviewed. For a known checkout, `git rev-parse HEAD` prints it. Confirm the reviewed revision and that the installer detects both **Agent** and **Desktop**. Stop if the repository, permissions or components differ. The app needs Git access to the repository. Never paste a repository token into this field.
4. Install and enable both components. Complete steps 4 and 5 below to enable status reporting and open the page. Skip the CLI installation in step 3.

**Identify the plugin.** Hermes can show **User** as the installation source. Look for **Secure memory by skillsharer** in the description, version **0.8.0**, and the ID `secure-memory-status`. Verify the repository and revision independently. The author field is self-declared.

**Upgrading from 0.7.0.** The previous nested package has the same ID. Updating it keeps its existing source. To change to the repository URL, uninstall the old status plugin in that profile first, then start a fresh review. Leave the separate Python provider and vault in place.

**Security review.** The root install includes the repository's development and deployment files. The [unified plugin](https://github.com/NousResearch/hermes-agent/blob/f96408c40f1aed2a6b67c7561b9def9ae5a8da62/apps/docs/content/en/developer-guide/desktop-plugin-sdk.md#one-package-both-sdks) registers only the status RPC and Desktop settings page. It never runs the administrator launcher or installs provider dependencies. The Linux launcher is a separate, privileged deployment tool. Never run it from a user-writable plugin directory. Use an administrator-owned installation as described in [deployment](DEPLOYMENT.md).

The [installer test](../tests/desktop_install_probe.cjs) checks the original GitHub URL and both legacy identifiers with local Git. The [gateway probe](../tests/standalone_gateway_probe.py) requires a safe verdict on the full tracked tree and zero findings on the standalone package. Hermes may still report medium and low findings on the full tree. Review the report and stop if Hermes blocks installation. Never disable the scanner.

## Provider setup and CLI alternative

1. Use the same task profile and Python environment as your Hermes gateway. From a reviewed checkout of this repository, install the memory provider and confirm offline discovery.

   ```sh
   python -m pip install .
   local-memory-hermes demo
   ```

2. Follow the [profile and task lease setup](HERMES.md) for a dedicated profile. Its backend must receive the protected token file, profile binding and service identity. The CLI demo and temporary chat do not configure a running Desktop profile. Do not copy the owner's credentials or run Hermes as the vault owner.

3. From this provider repository in a POSIX shell or PowerShell, install the plugin subdirectory at the same reviewed commit. This step contacts GitHub and may check the Hermes catalog. It requires access to the repository. This is a custom plugin outside the catalog.

   ```sh
   hermes plugins install "skillsharer/hermes-spmem/integrations/secure-memory-status" --ref "$(git rev-parse HEAD)"
   hermes plugins enable secure-memory-status
   ```

4. Set `LOCAL_MEMORY_DESKTOP_STATUS=1` in the **gateway process** environment only if you trust every client with session-control access. Restart that gateway. Run `local-memory-hermes-check --json` in the same environment to confirm the lease before opening the panel. This check and the panel never require an owner password.
5. In Desktop, enable **Secure memory** in **Capabilities → Plugins** if disabled. Open **Settings → Plugins → Secure memory**. The page labels the active gateway profile. A settings draft for a different profile does not select a different vault. If your build lacks plugin settings or RPC support, leave the plugin disabled and use the CLI check.

If you previously applied the experimental developer patch, [reverse it](../integrations/hermes-desktop/README.md#remove) before testing the standalone route to avoid two separate status displays.

## What to verify

- A five-minute read and search lease should show **Read records** and **Search memory**. The countdown runs locally. Refresh makes one gateway request. There is no background polling.
- Revoke the grant as owner. Refresh should clear the actions. Until refresh or expiry a previous snapshot can remain visible. The service checks each operation independently.
- Switch to another gateway profile. Old responses should be discarded. A missing backend plugin, disabled metadata, invalid response or unbound profile should yield no verified permissions.
- Use the [owner editor](OWNER_EDITOR.md) for edits. This panel has no owner controls. It cannot unlock the vault or issue leases.

## Data boundary and removal

The gateway method `plugin.secure-memory-status.status` accepts an empty object. Only the gateway's current profile is considered. The response is either unavailable or a bounded lifetime and a list of permitted action names. It excludes scope names, record contents, paths, lease tokens and exception details. The handler never invokes a credential check. A status lookup creates a local lease audit event.

The Desktop page uses the existing gateway connection, which can be remote. Clients with session-control access may request the same metadata. Use a local-only gateway if that information must stay on the machine. Treat renderer plugins as trusted code. The provider does not control where Hermes sends ordinary conversation content.

To stop sharing status, unset the flag and restart the gateway. Disable the Desktop plugin and run `hermes plugins disable secure-memory-status` for the task profile. This leaves the underlying memory provider installed. Locking the editor or hiding this page does not revoke a lease.

## Test coverage

`node --experimental-vm-modules tests/status_plugin.mjs` exercises the shipped module with simulated SDK hooks. Python tests check filtering and opt-in. The pinned CI jobs exercise standalone registry discovery with synthetic task transport and React rendering with a mocked host. They run before applying any developer patch. Actual Electron installation, profile switching and platform isolation still need validation.
