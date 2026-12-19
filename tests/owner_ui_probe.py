"""Run under xvfb-run on Linux CI with a synthetic owner database."""
from pathlib import Path
import tempfile
import tkinter as tk

from local_memory.owner import OwnerSession, LiveOwnerSession
from local_memory.service import Service
from local_memory.platform_security import current_principal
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
    with Vault(path, password, existing=True) as vault:
        owner = current_principal()
        service = Service(vault, owner)
        live = LiveOwnerSession(path, lambda req: {"ok": True, "result": service.execute(owner, req)})
        editor = Editor(tk.Tk(), live)
        editor.password.insert(0, password)
        editor.unlock()
        editor.root.update()
        assert live.active()
        service.execute(owner, dict(action="put", namespace="orchid", kind="fact", content="new"))
        editor.reload()
        assert len(editor.items) == 3
        editor.close()
        assert not live.active()
        assert len(service.execute(owner, dict(action="editor_list"))) == 3


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        probe(tk.Tk(), Path(tmp) / "private" / "vault.db")
