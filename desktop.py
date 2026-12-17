"""Tk desktop client. Run with python desktop.py."""
import os
from project_controls import ProjectControls
from project_store import Store
from context_budget import parse_window
from time import strftime, perf_counter
from activity import preview as safe_preview
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText

import llm_connection as llm
from PIL import ImageTk, Image
from pictures import picture, message

from harness import Assistant, Workspace, display


class Desktop(ProjectControls):
    def __init__(self, window):
        self.window = window
        window.title("Python Assistant")
        window.geometry("1040x800")
        window.minsize(680, 560)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(2, weight=1)
        self.attachments = []
        self.yolo = tk.BooleanVar()
        header = tk.Frame(window, bg="#15334a", padx=16, pady=9)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="Python Assistant", font=("Segoe UI", 15, "bold"),
                 fg="white", bg="#15334a").pack(side="left")
        ttk.Button(header, text="Connection settings", command=self.toggle_setup).pack(side="right")
        self.activity_btn = ttk.Button(header, text="Activity", command=self.toggle_activity)
        self.activity_btn.pack(side="right", padx=4)
        self.secrets = ()
        self.mode = ttk.Checkbutton(header, text="YOLO - small document changes",
                                    variable=self.yolo)
        self.mode.pack(side="right", padx=12)
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.session = self.agent = self.settings = None
        self.busy = False
        self.preview = []
        top = ttk.Frame(window)
        top.grid(row=1, column=0, sticky="ew", padx=14)
        self.initial_folder = os.getenv("ASSISTANT_ROOT", "")
        setup = ttk.LabelFrame(top, text="Connection and workspace", padding=10)
        self.setup = setup

        setup.columnconfigure(1, weight=1)
        self.fields = []
        for i, (label, key, default) in enumerate([
            ("Endpoint", "ENDPOINT", llm.DEFAULT_ENDPOINT),
            ("Model", "MODEL", ""), ("Bearer key", "API_KEY", ""),
            ("Headers (JSON)", "HEADERS", "{}")]):
            ttk.Label(setup, text=label).grid(row=i, column=0, sticky="w")
            entry = ttk.Entry(setup, show="*" if i in (2, 3) else "")
            entry.insert(0, os.getenv("ASSISTANT_" + key, default))
            entry.grid(row=i, column=1, sticky="ew", padx=8, pady=2)
            self.fields.append(entry)
        self.project_controls(top)
        setup.pack(fill="x", pady=(0,6))
        self.reveal = tk.BooleanVar()
        ttk.Checkbutton(setup, text="Show headers", variable=self.reveal,
                        command=lambda: self.fields[3].configure(show="" if self.reveal.get() else "*")
                        ).grid(row=3, column=2)
        timing = ttk.Frame(setup)
        timing.grid(row=5, columnspan=3, sticky="w", pady=4)
        self.timeouts = []
        for label, default in zip(("Connect timeout (s)", "Read timeout (s)"), llm.DEFAULT_TIMEOUT):
            ttk.Label(timing, text=label).pack(side="left")
            value = tk.StringVar(value=str(default))
            ttk.Spinbox(timing, from_=1, to=3600, width=6, textvariable=value).pack(side="left", padx=8)
            self.timeouts.append(value)
        ttk.Label(timing, text="Context tokens").pack(side="left")
        self.context_size = tk.StringVar(value=os.getenv("ASSISTANT_CONTEXT", "Auto"))
        ttk.Combobox(timing, textvariable=self.context_size, width=10,
                     values=("Auto", "8192", "16384", "32768", "65536", "128000", "262144")
                     ).pack(side="left", padx=6)
        self.python = tk.BooleanVar()
        self.strict = tk.BooleanVar(value=True)
        options = ttk.Frame(setup)
        options.grid(row=6, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Checkbutton(options, text="Keep file tools inside project", variable=self.strict).pack(side="left")
        ttk.Checkbutton(options, text="Allow reviewed Python runs (full user access)",
                        variable=self.python).pack(side="left", padx=16)
        prefs = ttk.Frame(setup)
        prefs.grid(row=7, columnspan=3, sticky="w")
        ttk.Checkbutton(prefs, text="Stream responses", variable=self.streaming).pack(side="left")
        self.persist_btn = ttk.Checkbutton(prefs, text="Save chats locally (includes files and images)", variable=self.persist)
        self.persist_btn.pack(side="left", padx=12)
        middle = ttk.Frame(window)
        middle.grid(row=2, column=0, sticky="nsew", padx=14)
        middle.columnconfigure(0, weight=3)
        middle.rowconfigure(0, weight=1)
        self.panel = ttk.Frame(middle, padding=(8, 0, 0, 0))
        self.panel.grid(row=0, column=1, sticky="nsew")
        self.panel.grid_remove()
        toolbar = ttk.Frame(self.panel)
        toolbar.pack(fill="x", pady=(0, 4))
        ttk.Label(toolbar, text="Activity", font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Button(toolbar, text="Clear", command=self.clear_activity).pack(side="right")
        self.timeline = ScrolledText(self.panel, width=32, height=6, wrap="word", state="disabled",
                                     background="#eef4f8", relief="flat", padx=10, pady=8)
        self.timeline.pack(fill="both", expand=True)
        for tag, color in (("normal", "#125d91"), ("warn", "#a83220"), ("summary", "#166344")):
            self.timeline.tag_configure(tag, foreground=color, font=("Segoe UI", 9, "bold"))
        self.history = ScrolledText(middle, width=30, wrap="word", state="disabled", font="TkFixedFont",
                                    padx=12, pady=10, height=10)
        self.history.grid(row=0, column=0, sticky="nsew")
        self.history.tag_configure("heading", foreground="#125d91", font=("Segoe UI", 10, "bold"))
        self.history.tag_configure("error", foreground="#a83220")
        self.write("Choose a project and enter a task. File contents and run output can go to the endpoint. "
                   "Changing connection or project settings starts a new chat.", "heading")
        context_bar = ttk.Frame(window)
        context_bar.grid(row=3, column=0, sticky="ew", padx=14, pady=3)
        self.gauge = ttk.Progressbar(context_bar, maximum=100, length=95)
        self.gauge.pack(side="left")
        self.context_label = tk.StringVar(value="Context estimate after first send")
        ttk.Label(context_bar, textvariable=self.context_label).pack(side="left", padx=6)
        self.memory_btn = ttk.Button(context_bar, text="View memory", command=self.view_memory, state="disabled")
        self.memory_btn.pack(side="right")
        self.compact_btn = ttk.Button(context_bar, text="Compact now", command=self.compact, state="disabled")
        self.compact_btn.pack(side="right", padx=4)
        self.tray = ttk.Frame(window)
        self.tray.grid(row=4, column=0, sticky="ew", padx=14)
        self.prompt = ScrolledText(window, wrap="word", height=4, padx=8, pady=6)
        self.prompt.grid(row=5, column=0, sticky="ew", padx=14, pady=8)
        self.prompt.bind("<Control-Return>", self.send)
        bar = ttk.Frame(window)
        bar.grid(row=6, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.attach_btn = ttk.Button(bar, text="+ Picture", command=self.attach)
        self.attach_btn.pack(side="left", padx=(0, 10))
        self.status = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status).pack(side="left")
        self.send_btn = ttk.Button(bar, text="Send   Ctrl+Enter", command=self.send)
        self.send_btn.pack(side="right")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="right", padx=8)
        self.reset_btn = ttk.Button(bar, text="New chat", command=self.reset)
        self.reset_btn.pack(side="right")
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(60, self.poll)

    def update_meter(self, data):
        used, limit, source = data
        percent = 100 * used / limit
        self.gauge.configure(value=min(100, percent))
        self.context_label.set(f"Est. {used:,} / {limit:,}  ({percent:.0f}%, {source})")

    def view_memory(self):
        dialog = tk.Toplevel(self.window)
        dialog.title("Compacted memory")
        area = ScrolledText(dialog, width=82, height=28, wrap="word", padx=12, pady=12)
        area.pack(fill="both", expand=True)
        budget = self.agent.budget
        summary = budget.memory() or "No older turns have been summarized yet."
        area.insert("end", display(f"Last reported prompt tokens: {budget.last_prompt or 'unavailable'}"
                                   f"\n\n{summary}"))
        area.configure(state="disabled")

    def compact(self):
        if self.busy or not self.agent:
            return
        try:
            self.agent.window = parse_window(self.context_size.get())
        except ValueError as exc:
            self.write(str(exc), "error")
            return
        self.cancel.clear()
        self.set_busy(True)
        threading.Thread(target=self.do_compact, daemon=True).start()

    def do_compact(self):
        try:
            self.events.put(("log", self.agent.compact()))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            self.events.put(("done", None))

    def toggle_activity(self):
        visible = bool(self.panel.winfo_manager())
        if visible:
            self.panel.grid_remove()
        else:
            self.panel.grid()
        self.panel.master.columnconfigure(1, weight=0 if visible else 2)
        self.activity_btn.configure(text="Activity" if visible else "Hide activity")

    def clear_activity(self):
        self.timeline.configure(state="normal")
        self.timeline.delete("1.0", "end")
        self.timeline.configure(state="disabled")

    def record(self, label, value):
        event = (strftime("%H:%M:%S"), label, safe_preview(value, self.secrets))
        self.events.put(("activity", event))

    def show_event(self, stamp, label, value):
        view = self.timeline
        follow = view.yview()[1] >= .99
        tag = "warn" if label in ("Error", "Tool error", "Declined") else "normal"
        if label == "Provider summary":
            tag = "summary"
        view.configure(state="normal")
        view.insert("end", f"{stamp}   {label}\n", tag)
        view.insert("end", display(value) + "\n\n")
        if view.compare("end-1c", ">", "1.0 + 200000 chars"):
            view.delete("1.0", "end-180000c linestart")
        if follow:
            view.see("end")
        view.configure(state="disabled")

    def toggle_setup(self):
        if self.setup.winfo_manager():
            self.setup.pack_forget()
        else:
            self.setup.pack(fill="x", pady=(0,6))

    def attach(self):
        paths = filedialog.askopenfilenames(title="Add pictures to the next message",
            filetypes=[("Pictures", "*.png *.jpg *.jpeg *.webp")])
        for path in paths:
            if len(self.attachments) >= 4:
                self.write("Up to four pictures per message.", "error")
                break
            try:
                self.attachments.append(picture(path))
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                self.write(f"Cannot attach picture. {exc}", "error")
        self.refresh_tray()

    def remove(self, index):
        self.attachments.pop(index)
        self.refresh_tray()

    def refresh_tray(self):
        for child in self.tray.winfo_children():
            child.destroy()
        for index, (name, thumbnail, _) in enumerate(self.attachments):
            photo = ImageTk.PhotoImage(thumbnail)
            button = ttk.Button(self.tray, image=photo, compound="left",
                                text="Remove x", command=lambda i=index: self.remove(i))
            button.photo = photo
            button.pack(side="left", padx=2, pady=3)

    def browse(self):
        folder = filedialog.askdirectory(mustexist=True)
        if folder:
            self.fields[-1].delete(0, "end")
            self.fields[-1].insert(0, folder)

    def write(self, text, tag=""):
        self.history.configure(state="normal")
        self.history.insert("end", display(text) + "\n", tag)
        self.history.see("end")
        self.history.configure(state="disabled")

    def reset(self, clear=True):
        self.gauge.configure(value=0)
        self.context_label.set("Context estimate after first send")
        self.memory_btn.configure(state="disabled")
        self.compact_btn.configure(state="disabled")
        self.clear_activity()
        self.secrets = ()
        if clear:
            self.attachments.clear()
            self.refresh_tray()
            self.prompt.delete("1.0", "end")
        if self.session:
            self.session.close()
        self.session = self.agent = self.settings = None
        self.history.configure(state="normal")
        self.history.delete("1.0", "end")
        self.history.configure(state="disabled")

    def stop(self):
        self.cancel.set()
        self.status.set("Stopping after the current request…")

    def close(self):
        if self.busy:
            self.stop()
            self.window.after(100, self.close)
        else:
            self.reset()
            self.window.destroy()

    def connect(self):
        config = tuple(entry.get().strip() for entry in self.fields) + (self.python.get(), self.strict.get())
        endpoint, model, key, headers, folder, python, strict = config
        if not all((endpoint, model, folder)):
            self.write("Enter an endpoint, model and existing project folder.", "error")
            return False
        try:
            timeout = tuple(int(field.get()) for field in self.timeouts)
            if not all(1 <= v <= 3600 for v in timeout):
                raise ValueError
        except ValueError:
            self.write("Enter whole seconds from 1 to 3600 for both timeouts.", "error")
            return False
        try:
            window = parse_window(self.context_size.get())
        except ValueError as exc:
            self.write(str(exc), "error")
            return False
        config += (self.profile.get(), self.interpreter)
        if self.settings and config[:1] + config[2:] == self.settings[:1] + self.settings[2:] and not self.saved_id:
            if model != self.agent.model:
                self.agent.model = model
                self.agent.detected = None
                self.agent.budget.scale = 1.0
                self.settings = config
                self.write("Switched model to " + model, "heading")
        if config != self.settings or self.saved_id:
            try:
                extra = llm.parse_headers(headers)
                workspace = Workspace(folder, ask=self.ask, strict=strict, python=python,
                                      log=self.log, cancel=self.cancel, profile=self.profile.get(), interpreter=self.interpreter)
            except (ValueError, OSError) as exc:
                self.write(str(exc), "error")
                return False
            self.reset(clear=False)
            self.session = llm.create_session(key, extra)
            self.secrets = (key, *extra.values())
            self.agent = Assistant(self.session, endpoint, model, workspace, activity=self.record,
                                   meter=lambda data: self.events.put(("meter", data)))
            self.store = workspace.journal = Store(workspace.root)
            self.settings = config
            if self.saved_id:
                self.store.load(self.agent, self.saved_id)
        self.agent.emit = (lambda piece: self.events.put(("piece", piece))) if self.streaming.get() else None
        self.save_turn = self.persist.get()
        self.agent.window = window
        self.agent.timeout = timeout
        self.agent.workspace.yolo = self.yolo.get()
        return True

    def send(self, event=None):
        text = self.prompt.get("1.0", "end-1c").strip()
        if not text and self.attachments:
            text = "Describe the attached pictures."
        if self.busy or not text:
            return "break"
        if not self.connect():
            return "break"
        self.partial = False
        self.cancel.clear()
        self.set_busy(True)
        self.prompt.delete("1.0", "end")
        self.write("You", "heading")
        self.write(text)
        if self.attachments:
            self.write("Attached " + ", ".join(item[0] for item in self.attachments))
        content = message(text, self.attachments)
        self.attachments.clear()
        self.refresh_tray()
        threading.Thread(target=self.work, args=(content,), daemon=True).start()
        return "break"

    def set_busy(self, busy):
        self.busy = busy
        for control in [*self.fields, self.menu_btn, self.browse_btn, self.persist_btn]:
            control.configure(state="disabled" if busy else "normal")
        self.profiles.configure(state="disabled" if busy else "readonly")
        self.status.set("Working…" if busy else "Ready")
        for widget in (self.send_btn, self.reset_btn, self.mode, self.attach_btn, self.memory_btn, self.compact_btn):
            widget.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if busy else "disabled")

    def work(self, text):
        timer = perf_counter()
        self.record("Turn started", "YOLO on" if self.agent.workspace.yolo else "Manual review")
        self.preview.clear()
        try:
            answer = self.agent.chat(text)
            self.events.put(("answer", answer))
            if self.save_turn:
                try:
                    self.store.save(self.agent)
                except Exception as exc:
                    self.events.put(("error", f"Chat was not saved: {exc}"))
        except Exception as exc:
            msg = type(exc).__name__ if isinstance(exc, llm.RequestException) else str(exc)
            self.record("Error", msg)
            self.events.put(("error", msg + ". Turn discarded. Completed file or database changes remain."))
        finally:
            self.record("Turn ended", f"{perf_counter() - timer:.2f} s including review time")
            self.events.put(("done", None))

    def log(self, line):
        if line.startswith("YOLO approved "):
            self.record("Auto-approved", line)
        if line.startswith("Tool: "):
            self.preview.clear()
        self.preview.append(line)
        self.events.put(("log", line))

    def ask(self, question):
        reply = queue.Queue()
        self.events.put(("ask", (question, "\n".join(self.preview), reply)))
        approved = reply.get() and not self.cancel.is_set()
        self.record("Approved" if approved else "Declined", question)
        return approved

    def review(self, question, preview, reply):
        dialog = tk.Toplevel(self.window)
        dialog.title("Review action")
        dialog.transient(self.window)
        ttk.Label(dialog, text=display(question), wraplength=680, padding=12).pack(fill="x")
        area = ScrolledText(dialog, width=90, height=24, wrap="word")
        area.insert("end", display(preview))
        area.configure(state="disabled")
        area.pack(fill="both", expand=True, padx=10)

        def finish(ok):
            dialog.destroy()
            reply.put(ok)

        dialog.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        dialog.bind("<Escape>", lambda event: finish(False))
        ttk.Button(dialog, text="Approve once", command=lambda: finish(True)).pack(side="right", padx=10, pady=10)
        deny = ttk.Button(dialog, text="Decline", command=lambda: finish(False))
        deny.pack(side="right")
        dialog.grab_set()
        deny.focus_set()

    def poll(self):
        for _ in range(100):
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "meter":
                self.update_meter(data)
            elif kind == "activity":
                self.show_event(*data)
            elif kind == "ask":
                if self.cancel.is_set():
                    data[-1].put(False)
                else:
                    self.review(*data)
            elif kind == "done":
                self.set_busy(False)
            elif kind == "piece":
                if not self.partial:
                    self.write("Assistant", "heading")
                self.partial = True
                self.history.configure(state="normal")
                self.history.insert("end", display(data))
                self.history.see("end")
                self.history.configure(state="disabled")
            elif kind == "answer" and self.partial and getattr(self.agent,"streamed",False):
                self.write("")
                self.partial = False
            elif kind == "answer":
                self.write("Assistant", "heading")
                self.write(data)
            else:
                if self.partial:
                    self.write("")
                    self.partial = False
                self.write(data, kind)
        self.window.after(60, self.poll)


if __name__ == "__main__":
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
