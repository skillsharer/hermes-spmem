# Graphical setup preview

Use synthetic data and two ordinary OS accounts on the same machine. The owner app handles the vault passphrase. The task app installs the provider and checks a temporary Hermes profile. Neither step creates operating system accounts. Root, administrator access or a compromised owner session can defeat this boundary.

## Get the app

Open [Build setup preview](https://github.com/skillsharer/hermes-spmem/actions/workflows/setup.yml) and choose a successful run at a trusted commit. Download the matching artifact and extract both archives. Open SecureMemorySetup inside the extracted folder or the macOS app bundle. Keep the adjacent runtime files. Builds are unsigned previews. If no successful run is available, there is no verified binary for that platform. Do not bypass OS security warnings.

For development from a reviewed checkout with Python 3.10+ and Tk, use a virtual environment and run these commands once before opening the window.

```sh
python -m pip install .
python -m pip wheel . --no-deps -w integrations
local-memory-setup
```

The development build can download dependencies. When running outside the checkout, select the reviewed provider wheel if prompted. The wizard installs it offline with pip. It requires an existing dedicated Hermes virtual environment with cryptography >=44,<52 and, on Windows, pywin32 >=306. If pip is missing, the wizard tries Python's bundled ensurepip. Managed Desktop installations may lack a compatible interpreter.

## First trial

1. **Task account** — Open **Set up Hermes**. Record the displayed UID or SID. Browse to the trusted virtual environment's Python executable, typically `bin/python` or `Scripts/python.exe`. Select **Install provider**. This changes that environment. Keep the window open.
2. **Owner account** — Switch users without signing out. Open **Manage vault**. Use a new file in an owner-only directory, enter the task account ID and a namespace, and confirm a strong passphrase of at least 16 characters. Choose **Create and grant**. Existing vaults require **Unlock and grant**. Losing the passphrase can mean losing the vault.
3. **Optional test record** — For a new vault, choose **Stop and lock**, wait for shutdown, then **Edit offline**. Use the [editor](OWNER_EDITOR.md) to create and approve a synthetic fact in the chosen namespace. Reopen setup and use **Unlock and grant**.
4. **Task account** — Transfer only the owner's displayed UID or SID, endpoint and revealed five-minute lease through a trusted local channel. Avoid shared clipboards, chat, logs and screenshots. Keep the owner app open. Enter the local model ID and port. Select **Check connection**. This checks the OS peer, read and search permissions, and native provider loading. It does not contact the model or test Desktop.
5. **Optional Desktop trial** — Fully quit Desktop. Choose the trusted Desktop executable, re-enter the lease and select **Try Desktop**. On macOS use the executable inside the app bundle under Contents/MacOS. Enable permission sharing only if every gateway client is trusted. This stages the status plugin in the temporary profile. Verify the active profile in **Settings → Plugins → Secure memory** before testing. If unavailable, stop and use the [standalone instructions](STANDALONE_DESKTOP.md) for a dedicated gateway. A running or packaged Desktop may ignore the supplied environment or use a different gateway. No global profile migration is attempted.

## End the trial

**Stop and lock** ends the service and its grants. The owner worker also stops after five minutes. Quit Desktop before closing setup. The temporary profile and owner-only plaintext lease file are removed on normal process exit. Crashes can leave files behind. The encrypted vault and installed Python package remain. To undo installation, remove the disposable Hermes environment.

The provider uses local IPC. The trial configuration selects a loopback model, disables native memory stores and stages no owner secrets. This cannot restrict Desktop networking, change an existing gateway, prevent a model from repeating granted facts or guarantee removal of transcripts. An application launched under the task account can read that account's temporary lease. Never launch an untrusted executable. See [trial residue checks](RESIDUE.md).
