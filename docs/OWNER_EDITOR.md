# Edit encrypted memory as the vault owner

The experimental editor is a separate local window for an existing vault. It runs under the trusted vault owner's OS account. The task account never receives a password or an owner session. This release has no embedded Hermes Desktop editor. Use synthetic data only.

## Open your first record

1. From the repository, install the package in the owner's trusted Python environment with `python -m pip install .`. Run `python -m tkinter` to check that Tk can open a window, then close it.
2. Use the existing database from the [trial](QUICKSTART.md). Stop the service with Ctrl+C and keep the database directory. This invalidates outstanding task leases. The editor takes the same exclusive lock as service and maintenance commands.
3. Run the command below under the non-admin owner account. Replace the path with the actual vault path. On Windows supply a quoted local NTFS path. Enter the passphrase in the window only.

```sh
local-memory-owner --db "/absolute/path/to/private/demo.db"
```

4. Select a record. To create one, enter a namespace such as `orchid`, choose fact, document or skill, then click **New record**. Edit Markdown as plain text. **Save revision** writes directly to the encrypted vault. New owner records are active immediately. An owner-created document or skill can serve as instructions.
5. For a proposal, review the entire text before clicking **Approve** twice. A second click confirms the decision. **Revoke** also requires confirmation. Approval preserves agent origin. The protected runtime still requires owner-authored records for SOUL.md and skill startup.
6. **Previous** opens the preceding revoked revision read-only. Saved changes get a new ID. Update pinned references before restarting a task. Revoking a version cannot retract content from a model that already received it.
7. Save changes, click **Lock now**, then restart the memory service and grant a fresh lease. The editor discards unsaved changes on lock, window close or five minutes without keyboard or button activity. Scrolling or reading alone may not reset the timer.

## What stays outside the editor

Secrets, credential operations, raw evidence and result receipts have no editor views. The owner process is trusted and can decrypt the vault. The UI filter is a convenience, never an OS access control. The editor does not synchronize native Markdown files or change the current Hermes profile. See [protected runtime](PROTECTED_RUNTIME.md) for explicit SOUL.md and skill selection.

Use a separate trusted desktop session. Never launch this window in a session the agent can control. Avoid clipboard transfers. The editor disables automatic selection export and standard copy/cut bindings on the text area. Accessibility software, screenshots, input methods, clipboard history, screen sharing, swap, process memory and administrator access can still expose plaintext. Locking closes the database and removes the widgets. It cannot guarantee memory erasure.

## Verification

Run `python -m unittest discover -s tests -p test_owner.py -v` for the controller. With a graphical display, run `python tests/owner_ui_probe.py` to exercise the widgets on a disposable database. Linux CI uses `xvfb-run -a python tests/owner_ui_probe.py`. Manual testing on packaged macOS, Windows and Linux desktops remains open.
