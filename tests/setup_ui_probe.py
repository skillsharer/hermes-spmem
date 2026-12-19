"""Run under Xvfb without touching an account, installing or starting a service."""
import tkinter as tk
from local_memory.setup_ui import Wizard

for role in ("task", "owner"):
    root = tk.Tk()
    ui = Wizard(root)
    getattr(ui, role)()
    root.update()
    assert ui.token.cget("show") == "*"
    if role == "owner":
        ui.password.insert(0, "test-password-only")
        ui.start(True)
        assert not ui.password.get() and not ui.worker
    ui.close()
