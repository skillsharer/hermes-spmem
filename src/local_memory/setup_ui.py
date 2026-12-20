"""Owner and task setup run in separate OS sessions."""
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import __version__
from .platform_security import current_principal, privileged
from .setup_flow import assets, checked_profile, install, owner_session


class Wizard:
    def __init__(self, root):
        self.root = root
        root.title("Secure memory  ·  Setup")
        self.frame = ttk.Frame(root, padding=22)
        self.frame.pack(fill="both", expand=True)
        self.frame.columnconfigure(1, weight=1)
        self.note = tk.StringVar()
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.worker = None
        self.closing = False
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.label("Current account   " + str(current_principal()))
        if privileged():
            self.label("Restart as an ordinary user. Administrator access is blocked.")
            return
        self.label("Start on the Hermes account. Use a separate account for the encrypted vault.")
        self.actions = ttk.Frame(self.frame)
        self.actions.grid(columnspan=3, pady=12)
        self.button("1   Set up Hermes", self.task)
        self.button("2   Manage vault", self.owner)
        self.timer = root.after(100, self.poll)

    def label(self, text):
        ttk.Label(self.frame, text=text, wraplength=520).grid(columnspan=3, sticky="w", pady=6)

    def button(self, text, command):
        ttk.Button(self.actions, text=text, command=command).pack(side="left", padx=4)

    def field(self, title, initial="", secret=False, browse=False):
        row = self.frame.grid_size()[1]
        ttk.Label(self.frame, text=title).grid(row=row, column=0, sticky="w", padx=4)
        entry = ttk.Entry(self.frame, width=48, show="*" if secret else "", exportselection=False)
        entry.insert(0, initial)
        entry.grid(row=row, column=1, sticky="ew", pady=4)
        if browse:
            def choose():
                name = filedialog.askopenfilename()
                if name:
                    entry.delete(0, "end")
                    entry.insert(0, name)
            ttk.Button(self.frame, text="Browse", command=choose).grid(row=row, column=2)
        return entry

    def footer(self):
        self.actions.grid_forget()
        for child in self.actions.winfo_children():
            child.destroy()
        self.actions.grid(columnspan=3, pady=12)
        ttk.Label(self.frame, textvariable=self.note, wraplength=520).grid(columnspan=3)

    def owner(self):
        self.label("Choose a private vault folder. Grant one account read and search for five minutes.")
        self.db = self.field("Vault file", str(Path.home() / ".secure-memory" / "vault.db"), browse=True)
        self.target = self.field("Hermes UID or SID")
        self.scope = self.field("Namespace", "demo")
        self.password = self.field("Passphrase (16+)", secret=True)
        self.confirm = self.field("Repeat for new vault", secret=True)
        self.address = self.field("Generated endpoint")
        self.token = self.field("Generated lease", secret=True)
        for field in (self.address, self.token):
            field.configure(state="readonly")
        self.footer()
        self.button("Create and grant", lambda: self.start(True))
        self.button("Unlock and grant", lambda: self.start(False))
        self.button("Show / hide lease", lambda: self.token.configure(show="" if self.token.cget("show") else "*"))
        self.button("Stop and lock", self.stop.set)
        self.button("Edit offline", self.edit)

    def edit(self):
        if self.worker:
            self.note.set("Stop the service before editing.")
            return
        from .owner import OwnerSession
        from .owner_ui import Editor
        path = Path(self.db.get())
        if not path.is_absolute() or not path.is_file():
            self.note.set("Select an existing vault.")
            return
        for field in (self.password, self.confirm):
            field.delete(0, "end")
        self.root.after_cancel(self.timer)
        Editor(self.root, OwnerSession(path))

    def start(self, create):
        if self.worker:
            return
        password = self.password.get()
        matches = password == self.confirm.get()
        for field in (self.password, self.confirm):
            field.delete(0, "end")
        if len(password) < 16 or (create and not matches):
            self.note.set("Check passphrase length and confirmation.")
            return
        self.run(self.serve, Path(self.db.get()), [password], create, self.target.get(), self.scope.get())

    def serve(self, path, secret, create, account, scope):
        with owner_session(path, secret.pop(), create, account, scope) as (server, address, token):
            end = time.monotonic() + 300
            self.events.put(("ready", (address, token, end)))
            while not self.stop.is_set() and time.monotonic() < end:
                server.handle_request()
        return "Service stopped. All grants ended."

    def task(self):
        self.label("Choose the Python executable inside a dedicated Hermes virtual environment.")
        self.python = self.field("Hermes Python", browse=True)
        self.label("After installation, get these details from the owner window. Keep the lease private.")
        self.account = self.field("Owner UID or SID")
        self.address = self.field("Endpoint")
        self.token = self.field("Lease", secret=True)
        self.config = self.field("Saved config.yaml", browse=True)
        self.label("Blank uses a temporary profile. Saved profiles must already use a local custom model at 127.0.0.1 with no fallbacks.")
        self.model = self.field("Trial model ID")
        self.port = self.field("Local port", "8000")
        self.desktop = self.field("Desktop executable", browse=True)
        self.status = tk.BooleanVar()
        ttk.Checkbutton(self.frame, variable=self.status,
                        text="Share permissions and expiry with trusted gateway clients").grid(columnspan=3)
        self.footer()
        self.button("Install provider", self.provision)
        self.button("Check connection", lambda: self.connect(False))
        self.button("Apply to profile", lambda: self.connect(False, True))
        self.button("Launch Desktop", lambda: self.connect(True))

    def provision(self):
        python = Path(self.python.get())
        if not self.worker and messagebox.askyesno("Install provider",
                f"Run {python} and install the local provider wheel in this trusted environment? "
                "This may add pip. Existing dependencies are required."):
            self.choose_wheel(python)

    def choose_wheel(self, python):
        wheel = f"hermes_spmem-{__version__}-py3-none-any.whl"
        source = assets() / wheel
        if not source.is_file():
            selected = filedialog.askopenfilename(title="Select the reviewed provider wheel", filetypes=[("Wheel", wheel)])
            if not selected or Path(selected).name != wheel:
                return
            source = Path(selected)
        self.run(self.install_provider, python, source)

    @staticmethod
    def install_provider(python, source):
        install(python, source)
        return "Provider discovered. Now grant access in the owner account."

    def connect(self, launch, configure=False):
        if self.worker:
            return
        saved = Path(self.config.get()) if self.config.get() else None
        if configure:
            if not saved:
                self.note.set("Select your task profile config.yaml first.")
                return
            if not messagebox.askyesno("Change this profile?",
                    f"{saved}\n\nQuit Hermes first. Select secure_memory and disable native memory, USER.md, "
                    "recall spill, nudges and session search. Existing files are retained. "
                    "Changes persist even if the final verification fails. Continue?"):
                return
        app = Path(self.desktop.get()) if launch else None
        if launch and (not app.is_absolute() or not app.is_file() or
                       not messagebox.askyesno("Experimental Desktop trial",
                           f"Fully quit Desktop first. Trust {app} with the grant? "
                           "Desktop may ignore the profile. Use synthetic data only.")):
            return
        token = self.token.get()
        self.token.delete(0, "end")
        self.run(self.trial, app, Path(self.python.get()), self.account.get(), self.address.get(),
                 token, self.model.get(), self.port.get(), self.status.get(), saved, configure)

    def trial(self, app, *args):
        with checked_profile(*args) as env:
            if app:
                for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XAUTHORITY"):
                    if key in os.environ:
                        env[key] = os.environ[key]
                self.events.put(("note", "Check Settings → Plugins in Desktop. Quit Desktop to finish."))
                subprocess.run([str(app)], cwd=env["HERMES_HOME"], env=env, check=True)
                return "Desktop process exited. Temporary lease file removed."
        if args[-1]:
            return "Saved and verified. Re-enter the lease and launch with this same profile."
        return "Live provider check passed. Re-enter the lease for a Desktop trial."

    def run(self, fn, *args):
        self.stop.clear()
        self.note.set("Working…")
        def work():
            try:
                result = fn(*args)
            except Exception:
                result = {
                    self.serve: "Check account, namespace, vault permissions and create/unlock choice.",
                    self.install_provider: "Check the setup wheel, Hermes environment, pip and dependencies.",
                }.get(fn, "Setup stopped. Check local model, selected config, interpreter, lease and provider version. Recheck saved settings before restarting.")
            self.events.put(("done", result))
        self.worker = threading.Thread(target=work)
        self.worker.start()

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "ready":
                address, token, self.end = value
                for field, text in ((self.address, address), (self.token, token)):
                    field.configure(state="normal")
                    field.insert(0, text)
                    field.configure(state="readonly")
            else:
                self.note.set(value)
                if kind == "done":
                    self.worker = None
                    if hasattr(self, "end"):
                        del self.end
                        for field in (self.address, self.token):
                            field.configure(state="normal")
                            field.delete(0, "end")
                            field.configure(state="readonly")
                        self.token.configure(show="*")
                    if self.closing:
                        self.root.destroy()
                        return
        if hasattr(self, "end"):
            self.note.set(f"Share only with the task account. Locks in {max(0, int(self.end-time.monotonic()))} s.")
        self.timer = self.root.after(100, self.poll)

    def close(self):
        if self.worker:
            self.closing = True
            self.stop.set()
            self.note.set("Waiting for completion. Quit any launched Desktop process.")
        else:
            self.root.destroy()


def main():
    root = tk.Tk()
    Wizard(root)
    root.mainloop()
