# Graphical setup preview

Use synthetic data and two ordinary OS accounts on the same machine. The owner app handles the vault passphrase. The task app installs the provider and checks a temporary or explicitly selected Hermes profile. Neither step creates operating system accounts. Root, administrator access or a compromised owner session can defeat this boundary.

## Get the app

Open [Build setup preview](https://github.com/skillsharer/hermes-spmem/actions/workflows/setup.yml) and choose a successful run at a trusted commit. Download the matching artifact and extract both archives. Open SecureMemorySetup inside the extracted folder or the macOS app bundle. Keep the adjacent runtime files. Builds are unsigned previews. If no successful run is available, there is no verified binary for that platform. Do not bypass OS security warnings.

For development from a reviewed checkout with Python 3.10+ and Tk, use a virtual environment and run these commands once before opening the window.

```sh
python -m pip install .
python -m pip wheel . --no-deps -w integrations
local-memory-setup
```

The development build can download dependencies. When running outside the checkout, select the reviewed provider wheel if prompted. The wizard installs it offline with pip. It requires an existing dedicated Hermes virtual environment with cryptography >=44,<52 and, on Windows, pywin32 >=306. If pip is missing, the wizard tries Python's bundled ensurepip. Managed Desktop installations may lack a compatible interpreter.

## Repair an existing profile

1. Update both plugin components to 0.9.0 in the intended profile and enable them. Follow the [Git installation guide](STANDALONE_DESKTOP.md). Fully quit Hermes. Keep a private backup of the profile configuration. Use a dedicated, trusted task profile with a custom local model at `http://127.0.0.1:PORT/v1` and no fallback providers. Setup refuses incompatible configurations. A Hermes profile alone does not provide OS account separation.
2. Follow steps 1–4 below to update the separate Python provider and obtain a read/search grant. Leave **Saved config.yaml** blank for the initial disposable check.
3. In **Set up Hermes**, select the task account's **Saved config.yaml** (for example `~/.hermes/profiles/developer/config.yaml`). Re-enter the lease and choose **Apply to profile**. Review the exact file before confirming. This selects `secure_memory`, disables native memory and user profile injection, recall spill and nudges, and adds session search to disabled toolsets. It preserves unrelated disabled toolsets. Changes persist if subsequent verification fails. To undo, quit Hermes and restore the backup. Restoring it may re-enable plaintext memory.
4. Setup checks the saved settings in a fresh process, loads the provider, checks both native tool blocks and runs a random search. If verification fails, stop. Check that the selected Python environment and profile have the current provider and enabled agent plugin. Repeat step 5 below with the same file selected. The grant is temporary even though the settings persist.
5. In a new chat verify both secure tools, synthetic recall and denial after revocation using the [live test](../benchmarks/LIVE.md). Stop if native memory appears or the selected gateway differs. Strict launches set `LOCAL_MEMORY_STRICT=1` for the plugin to block `memory` and `session_search`. This cannot prevent filesystem tools from reading accessible plaintext, protect earlier chats or guarantee another launch uses this environment.

### Optional offline import

In the owner account, stop the service and choose **Edit offline**. Use **Import MEMORY.md or USER.md** with a trusted local copy and review the namespace. Each file becomes one inactive proposal. Review before approval, as the whole approved fact can be returned to the model. Never import credentials this way. Originals, backups and transcripts remain plaintext. Secure them separately outside task access. The trial grant permits no automatic writing.

## First trial

1. **Task account** — Open **Set up Hermes**. Record the displayed UID or SID. Browse to the trusted virtual environment's Python executable, typically `bin/python` or `Scripts/python.exe`. Select **Install provider**. This changes that environment. Keep the window open.
2. **Owner account** — Switch users without signing out. Open **Manage vault**. Use a new file in an owner-only directory, enter the task account ID and a namespace, and confirm a strong passphrase of at least 16 characters. Choose **Create and grant**. Existing vaults require **Unlock and grant**. Losing the passphrase can mean losing the vault.
3. **Optional test record** — For a new vault, choose **Stop and lock**, wait for shutdown, then **Edit offline**. Use the [editor](OWNER_EDITOR.md) to create and approve a synthetic fact in the chosen namespace. Reopen setup and use **Unlock and grant**.
4. **Task account** — Transfer only the owner's displayed UID or SID, endpoint and revealed five-minute lease through a trusted local channel. Avoid shared clipboards, chat, logs and screenshots. Keep the owner app open. Enter the local model ID and port. Select **Check connection**. This checks the OS peer, read and search permissions, and native provider loading. It does not contact the model or test Desktop.
5. **Optional Desktop trial** — Fully quit Desktop. Choose the trusted Desktop executable, re-enter the lease and select **Launch Desktop**. On macOS use the executable inside the app bundle under Contents/MacOS. Enable permission sharing only if every gateway client is trusted. The temporary profile includes the plugin even when sharing is off. Verify the active profile in **Settings → Plugins → Secure memory** before testing. If unavailable, stop and use the [standalone instructions](STANDALONE_DESKTOP.md) for a dedicated gateway. A running or packaged Desktop may ignore the supplied environment or use a different gateway. No global profile migration is attempted.

## End the trial

**Stop and lock** ends the service and its grants. The owner worker also stops after five minutes. Quit Desktop before closing setup. The temporary profile and owner-only plaintext lease file are removed on normal process exit. Crashes can leave files behind. The encrypted vault and installed Python package remain. To undo installation, remove the disposable Hermes environment.

The provider uses local IPC. The trial configuration selects a loopback model, disables native memory stores and stages no owner secrets. This cannot restrict Desktop networking, change an existing gateway, prevent a model from repeating granted facts or guarantee removal of transcripts. An application launched under the task account can read that account's temporary lease. Never launch an untrusted executable. See [trial residue checks](RESIDUE.md).
