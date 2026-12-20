"""Owner-only Markdown editor for an existing local vault."""
import argparse
import os
from pathlib import Path

from .owner import KINDS, LiveOwnerSession, OwnerSession, owner_transport


class Editor:
    def __init__(self, root, session):
        import tkinter as tk
        self.root, self.session = root, session
        self.note = tk.StringVar()
        root.title("Secure memory  ·  Owner")
        root.geometry("980x600")
        root.minsize(800, 480)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind_all("<KeyPress>", lambda e: session.touch(), add="+")
        root.bind_all("<ButtonPress>", lambda e: session.touch(), add="+")
        self.lock()
        self.tick()

    def tick(self):
        if self.opened and not self.session.active():
            self.lock()
        self.root.after(500, self.tick)

    def reset(self):
        from tkinter import ttk
        for child in self.root.winfo_children():
            child.destroy()
        self.record = None
        self.frame = ttk.Frame(self.root, padding=18)
        self.frame.pack(fill="both", expand=True)
        ttk.Label(self.frame, textvariable=self.note, wraplength=740).pack(side="bottom", pady=8)

    def close(self):
        self.session.lock()
        self.root.destroy()

    def lock(self):
        from tkinter import ttk
        self.opened = False
        self.session.lock()
        self.reset()
        self.note.set("Live mode. Locking this window leaves the service and task access running."
                      if self.session.live else "Stop the service before opening this vault. Use synthetic data only.")
        title = "Unlock live editor" if self.session.live else "Unlock offline vault"
        ttk.Label(self.frame, text=title, font=("TkDefaultFont", 18)).pack(pady=(90, 12))
        self.password = ttk.Entry(self.frame, show="*", width=40, exportselection=False)
        self.password.pack(pady=8)
        self.password.bind("<Return>", lambda e: self.unlock())
        self.password.focus_set()
        ttk.Button(self.frame, text="Unlock", command=self.unlock).pack()

    def unlock(self):
        try:
            self.session.unlock(self.password.get())
        except Exception:
            self.password.delete(0, "end")
            self.note.set("Could not unlock. Check the passphrase, vault path, owner permissions and service mode.")
            return
        self.opened = True
        self.run(self.workspace)

    def run(self, fn):
        if not self.session.active():
            self.lock()
            return
        try:
            fn()
        except Exception:
            self.lock()
            self.note.set("Vault locked after an error. Reopen to check the last saved revision.")

    def workspace(self):
        import tkinter as tk
        from tkinter import ttk
        self.reset()
        top = ttk.Frame(self.frame)
        top.pack(fill="x")
        ttk.Label(top, text="Live editor" if self.session.live else "Owner workspace", font=("TkDefaultFont", 16)).pack(side="left")
        ttk.Button(top, text="Lock editor" if self.session.live else "Lock now", command=self.lock).pack(side="right")
        ttk.Label(top, text="Locks after 5 minutes idle. Locking discards unsaved edits.  ").pack(side="right")
        body = ttk.Frame(self.frame)
        body.pack(fill="both", expand=True, pady=12)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y", padx=(0, 14))
        listing = ttk.Frame(left)
        listing.pack(fill="both", expand=True)
        if self.session.live:
            ttk.Button(left, text="Refresh from service", command=lambda: self.run(self.reload)).pack(fill="x")
        self.rows = tk.Listbox(listing, width=39, exportselection=False)
        scroll = ttk.Scrollbar(listing, command=self.rows.yview)
        scroll.pack(side="right", fill="y")
        self.rows.configure(yscrollcommand=scroll.set)
        self.rows.pack(fill="both", expand=True)
        self.rows.bind("<<ListboxSelect>>", lambda e: self.run(self.select))
        ttk.Label(left, text="New record namespace and type").pack(anchor="w", pady=(10, 4))
        self.scope = ttk.Entry(left)
        self.scope.pack(fill="x")
        self.kind = ttk.Combobox(left, values=KINDS, state="readonly")
        self.kind.current(0)
        self.kind.pack(fill="x", pady=4)
        ttk.Button(left, text="New record", command=lambda: self.run(self.new)).pack(fill="x")
        if not self.session.live:
            ttk.Button(left, text="Import MEMORY.md or USER.md", command=lambda: self.run(self.import_memory)).pack(fill="x")
        self.heading = ttk.Label(body, wraplength=460)
        self.heading.pack(anchor="w")
        actions = ttk.Frame(body)
        actions.pack(side="bottom", fill="x", pady=6)
        self.buttons = {}
        for label, fn in [("Save revision", self.save), ("Previous", self.previous),
                          ("Approve", lambda: self.review("activate")),
                          ("Revoke", lambda: self.review("revoke")), ("Discard edits", self.discard)]:
            button = ttk.Button(actions, text=label, command=lambda f=fn: self.run(f))
            button.pack(side="left", padx=2)
            self.buttons[label] = button
        area = ttk.Frame(body)
        area.pack(fill="both", expand=True)
        self.text = tk.Text(area, wrap="word", undo=False, exportselection=False, padx=10, pady=10)
        vertical = ttk.Scrollbar(area, command=self.text.yview)
        vertical.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=vertical.set)
        self.text.pack(fill="both", expand=True, pady=6)
        for event in ("<<Copy>>", "<<Cut>>"):
            self.text.bind(event, lambda e: "break")
        self.refresh()
        self.show(None)

    def reload(self):
        if self.clean():
            self.refresh()
            self.show(None)

    def refresh(self):
        self.items = self.session.records()
        self.rows.delete(0, "end")
        for r in self.items:
            self.rows.insert("end", f"{r['namespace']} · {r['kind']} · {r['status']} v{r['version']} · {r['id'][:6]}")

    def show(self, record):
        self.rows.selection_clear(0, "end")
        if record:
            for index, row in enumerate(self.items):
                if row["id"] == record["id"]:
                    self.rows.selection_set(index)
                    self.rows.see(index)
                    break
        self.record = record
        self.pending = None
        r = record or {}
        self.heading.configure(text=(f"{r['namespace']} / {r['kind']}   ·   {r['status']}   ·   "
                                     f"{r['origin']}   ·   v{r['version']}   ·   {r['id']}") if r else "Select a record or create one")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", r.get("content", ""))
        writable = r.get("status") in ("active", "new")
        if not writable:
            self.text.configure(state="disabled")
        for label, enabled in zip(self.buttons, (writable, bool(r.get("previous_id")),
                r.get("status") == "proposed", r.get("status") in ("proposed", "active"), writable)):
            self.buttons[label].configure(state="normal" if enabled else "disabled")
        self.note.set("Saving or approving makes content available immediately to matching active leases."
                      if self.session.live else "Approved documents and skills can become instructions. Review untrusted text carefully.")

    def clean(self):
        if self.record and self.text.get("1.0", "end-1c") != self.record["content"]:
            self.note.set("Save or discard your edits first.")
            return False
        return True

    def select(self):
        selection = self.rows.curselection()
        if selection:
            if self.clean():
                self.show(self.session.inspect(self.items[selection[0]]["id"]))
            else:
                self.rows.selection_clear(0, "end")

    def discard(self):
        self.show(self.record)

    def previous(self):
        if self.clean():
            self.show(self.session.inspect(self.record["previous_id"]))

    def import_memory(self):
        from tkinter import filedialog, messagebox
        from .service import namespace
        if not self.clean():
            return
        try:
            scope = namespace(self.scope.get())
        except ValueError:
            self.note.set("Enter the destination namespace first.")
            return
        source = filedialog.askopenfilename(title="Select a trusted MEMORY.md or USER.md")
        if not source or not messagebox.askyesno("Import for review?",
                f"Import {source} as one inactive fact into {scope}? The plaintext original stays in place. "
                "Only approve after checking for secrets and unrelated personal data."):
            return
        record_id = self.session.import_memory(Path(source), scope)
        self.refresh()
        self.show(self.session.inspect(record_id))
        self.note.set("Encrypted proposal created. The original still exists. Review before approval.")

    def new(self):
        from .service import namespace
        if not self.clean():
            return
        try:
            name = namespace(self.scope.get())
        except ValueError:
            self.note.set("Enter a namespace such as project.orchid before creating a record.")
            return
        self.show(dict(id="", namespace=name, kind=self.kind.get(), status="new", origin="owner", version=1, content=""))

    def save(self):
        content = self.text.get("1.0", "end-1c")
        if not content.strip() or len(content) > 64000:
            self.note.set("Enter 1 to 64,000 characters.")
            return
        r = self.record
        if content == r["content"]:
            return
        if r["id"]:
            saved = self.session.save(r["id"], content)
        else:
            saved = self.session.create(r["namespace"], r["kind"], content)
        self.refresh()
        self.show(saved)
        self.note.set("Saved encrypted revision. References to old IDs must be updated.")

    def review(self, decision):
        if not self.clean():
            return
        if self.pending != decision:
            self.pending = decision
            self.note.set(f"Click again to {decision} this {self.record['kind']}. "
                          "Approving a skill or document grants instruction authority.")
            return
        result = self.session.review(self.record["id"], decision, self.record["status"])
        self.refresh()
        self.show(result)


def main():
    parser = argparse.ArgumentParser(description="Edit an existing local vault as its owner")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--pipe" if os.name == "nt" else "--socket", dest="endpoint",
                        help="Connect to the running owner service. Omit for exclusive offline mode.")
    args = parser.parse_args()
    session = (LiveOwnerSession(args.db, owner_transport(args.endpoint))
               if args.endpoint is not None else OwnerSession(args.db))
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:
        parser.error("A graphical desktop and Python with Tk are required")
    try:
        Editor(root, session)
        root.mainloop()
    finally:
        session.lock()
