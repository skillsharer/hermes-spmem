# Edit encrypted memory as the vault owner

The experimental editor is a separate local window for an existing vault. It runs under the trusted vault owner's OS account. Use a separate restricted account for the task. The editor keeps its password out of IPC. This release has no embedded Hermes Desktop editor. Use synthetic data only.

## Edit while Hermes is running

Install the same version of the package for the owner and service. On the first upgrade, restart the service once to load the new code and issue fresh leases. Leave it running for subsequent edits. In a separate owner terminal, pass the same database and endpoint used by the service.

Linux and macOS

```sh
local-memory-owner --db "$LM_RUN/private/demo.db" --socket "$LM_RUN/vault.sock"
```

Set LM_RUN to the directory printed during the [quick start](QUICKSTART.md). Windows uses the service's local pipe name and a private NTFS path.

```powershell
local-memory-owner --db "C:\Users\Owner\private\demo.db" --pipe demo
```

Enter the existing vault passphrase in the window. **Refresh from service** loads new proposals and revisions on demand. Save or discard pending edits before refreshing. Approved documents and skills gain instruction authority. Changes to active content are immediately visible to matching leases. A saved revision receives a new ID and the prior ID is revoked. Content already in a running conversation can remain visible.

**Lock editor** ends only this window's access. The service stays unlocked and existing leases continue. Stop the service to invalidate all leases. An editor notices a restart on its next request and requires another unlock. A stale selection, timeout or transport failure can discard unsaved text. After an interrupted operation reopen the record and check its revision before retrying.

## Exclusive offline mode

1. From the repository, install the package in the owner's trusted Python environment with `python -m pip install .`. Run `python -m tkinter` to check that Tk can open a window, then close it.
2. Use the existing database from the [trial](QUICKSTART.md). Stop the service with Ctrl+C and keep the database directory. This invalidates outstanding task leases. The editor takes the same exclusive lock as service and maintenance commands.
3. Run the command below under the non-admin owner account. Replace the path with the actual vault path. On Windows supply a quoted local NTFS path. Enter the passphrase in the window only.

```sh
local-memory-owner --db "/absolute/path/to/private/demo.db"
```

## Editing in either mode

1. Select a record. To create one, enter a namespace such as `orchid`, choose fact, document or skill, then click **New record**. Edit Markdown as plain text. **Save revision** writes directly to the encrypted vault. New owner records are active immediately. An owner-created document or skill can serve as instructions.
2. For a proposal, review the entire text before clicking **Approve** twice. A second click confirms the decision. **Revoke** also requires confirmation. Approval preserves agent origin. The protected runtime still requires owner-authored records for SOUL.md and skill startup.
3. **Previous** opens the preceding revoked revision read-only. Saved changes get a new ID. Update pinned references before restarting a task. Revoking a version cannot retract content from a model that already received it.
4. In offline mode, save changes, click **Lock now**, then restart the memory service and grant a fresh lease. In live mode, click **Lock editor**. The editor discards unsaved changes on lock, window close or five minutes without keyboard or button activity. Scrolling or reading alone may not reset the timer.

## What stays outside the editor

Secrets, credential operations, raw evidence and result receipts have no editor views. The owner process is trusted and can decrypt the vault. The UI filter is a convenience, never an OS access control. The editor does not synchronize native Markdown files or change the current Hermes profile. See [protected runtime](PROTECTED_RUNTIME.md) for explicit SOUL.md and skill selection.

Use a separate trusted desktop session. Never launch this window in a session the agent can control. Avoid clipboard transfers. The editor disables automatic selection export and standard copy/cut bindings on the text area. Accessibility software, screenshots, input methods, clipboard history, screen sharing, swap, process memory and administrator access can still expose plaintext. Locking removes the widgets and closes the editor session. Only offline mode owns the database connection for editing. It cannot guarantee memory erasure.

## Verification

Run `python -m unittest discover -s tests -p test_owner.py -v` for the controller. With a graphical display, run `python tests/owner_ui_probe.py` to exercise the widgets on a disposable database. Linux CI uses `xvfb-run -a python tests/owner_ui_probe.py`. Manual testing on packaged macOS, Windows and Linux desktops remains open.
