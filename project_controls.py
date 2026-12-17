"""Project controls for the Tk client."""
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText
import tkinter as tk
import subprocess
import sqlite3

from extensions import git_view
from harness import Workspace, display
from project_store import Store
from context_budget import text_of


class ProjectControls:
    def project_controls(self, container):
        bar = ttk.Frame(container)
        bar.pack(fill="x", pady=5)
        ttk.Label(bar, text="Target folder").pack(side="left")
        entry = ttk.Entry(bar)
        entry.insert(0, self.initial_folder)
        self.fields.append(entry)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        self.browse_btn = ttk.Button(bar, text="Browse...", command=self.browse)
        self.browse_btn.pack(side="left")
        self.menu_btn = ttk.Menubutton(bar, text="Project tools")
        menu = tk.Menu(self.menu_btn, tearoff=False)
        self.menu_btn.configure(menu=menu)
        self.menu_btn.pack(side="left", padx=5)
        for title, action in [("Resume saved chat", self.resume), ("Undo last file change", self.undo),
                              ("Open editor", self.edit), ("Git changes and history", self.git),
                              ("Select Python executable", self.choose_python)]:
            menu.add_command(label=title, command=lambda fn=action: self.try_action(fn))
        self.profile = tk.StringVar(value="coding")
        self.profiles = ttk.Combobox(bar, width=11, textvariable=self.profile, state="readonly",
                                    values=["read-only","coding","database","extended"])
        self.profiles.pack(side="left")
        self.interpreter = None
        self.persist = tk.BooleanVar()
        self.streaming = tk.BooleanVar(value=True)
        self.saved_id = None
        self.store = None
        self.partial = False

    def try_action(self, fn):
        try:
            fn()
        except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
            messagebox.showerror("Project tools", str(exc))

    def local(self):
        raw = self.fields[-1].get().strip()
        if not raw:
            raise ValueError("Select a target folder first.")
        ws = Workspace(raw, strict=True, profile=self.profile.get(), allow_writes=True)
        ws.journal = Store(ws.root)
        return ws

    def choose_python(self):
        choice = filedialog.askopenfilename(title="Choose python.exe or a virtual environment interpreter")
        if choice:
            self.interpreter = choice
            self.python.set(True)
            self.write("Python executable " + choice)

    def undo(self):
        ws = self.local()
        result = ws.journal.undo(ws, lambda q: messagebox.askyesno("Undo checkpoint", q, default="no"))
        self.write(result)
        if self.agent and self.agent.workspace.root == ws.root and result.startswith("Undid"):
            self.agent.messages.append({"role":"user","content":result + ". Re-read the file before editing."})

    def resume(self):
        ws = self.local()
        choices = ws.journal.sessions()
        if not choices:
            raise ValueError("No saved chats for this target folder.")
        dialog = tk.Toplevel(self.window)
        dialog.title("Resume a project chat")
        listing = tk.Listbox(dialog, width=76)
        listing.pack(fill="both", expand=True)
        for ident, stamp, model in choices:
            listing.insert("end", f"{stamp}   {model}   {ident[:8]}")

        def select():
            if not listing.curselection():
                return
            self.saved_id = choices[listing.curselection()[0]][0]
            self.persist.set(True)
            dialog.destroy()
            try:
                if self.connect():
                    self.write("Resumed chat. The next send includes this history at the selected endpoint.", "heading")
                    for item in self.agent.messages[1:]:
                        if item["role"] in ("user","assistant") and text_of(item):
                            self.write(item["role"].title(), "heading")
                            self.write(text_of(item))
            finally:
                self.saved_id = None
        ttk.Button(dialog, text="Load selected chat", command=lambda: self.try_action(select)).pack(pady=8)
        dialog.grab_set()

    def edit(self):
        ws = self.local()
        raw = filedialog.askopenfilename(initialdir=ws.root)
        if not raw:
            return
        path, _ = ws.target("read_file", raw)
        original = ws.read(path)
        dialog = tk.Toplevel(self.window)
        dialog.title(str(path))
        area = ScrolledText(dialog, wrap="none", undo=True, width=100, height=32)
        area.pack(fill="both", expand=True)
        area.insert("1.0", original)

        def save():
            if ws.read(path) != original:
                raise ValueError("File changed on disk. Reopen before editing.")
            ws.run("write_file", {"path":str(path), "content":area.get("1.0","end-1c")})
            self.write("Editor saved " + str(path))
            dialog.destroy()
        if ws.profile != "read-only":
            ttk.Button(dialog, text="Save with checkpoint", command=lambda: self.try_action(save)).pack(pady=5)
        else:
            area.configure(state="disabled")
        dialog.grab_set()

    def git(self):
        ws = self.local()
        dialog = tk.Toplevel(self.window)
        dialog.title("Git | " + str(ws.root))
        bar = ttk.Frame(dialog)
        bar.pack(fill="x")
        area = ScrolledText(dialog, width=100, height=32)
        area.pack(fill="both", expand=True)
        def show(action):
            output = git_view(ws.root, action)
            area.configure(state="normal")
            area.delete("1.0","end")
            area.insert("end", display(output))
            area.configure(state="disabled")
        for action in ("Status","Diff","Staged","Branches","History"):
            ttk.Button(bar, text=action, command=lambda a=action:self.try_action(lambda:show(a))).pack(side="left")
        show("Status")
