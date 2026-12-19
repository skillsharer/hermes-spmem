"""Run under xvfb-run on Linux CI with a synthetic owner database."""
from pathlib import Path
import tempfile
import tkinter as tk

from local_memory.owner import OwnerSession
from local_memory.owner_ui import Editor
from local_memory.vault import Vault


def probe(root, path):
    password = "disposable-test-phrase"
    with Vault(path, password):
        pass
    session = OwnerSession(path)
    editor = Editor(root, session)
    editor.password.insert(0, password)
    editor.unlock()
    root.update()
    editor.scope.insert(0, "orchid")
    editor.kind.set("document")
    editor.new()
    editor.text.insert("1.0", "# Synthetic\n")
    editor.buttons["Save revision"].invoke()
    assert editor.record["content"] == "# Synthetic\n"
    editor.text.insert("end-1c", "revision")
    editor.buttons["Save revision"].invoke()
    assert editor.record["version"] == 2
    editor.buttons["Previous"].invoke()
    assert editor.record["status"] == "revoked"
    assert str(editor.text["state"]) == "disabled"
    editor.lock()
    assert not editor.text.winfo_exists() and not session.active()
    assert editor.password.get() == ""
    editor.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        probe(tk.Tk(), Path(tmp) / "private" / "vault.db")
