"""Local project-scoped chat snapshots and conflict-checked file history."""
import hashlib
import json
from pathlib import Path
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from uuid import uuid4

from context_budget import Budget


class Store:
    def __init__(self, root, directory=None):
        project = hashlib.sha256(str(root).encode()).hexdigest()
        self.folder = Path(directory or Path.home() / ".python-assistant")
        self.path = self.folder / (project + ".sqlite3")

    @contextmanager
    def db(self):
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, updated TEXT, model TEXT, data TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS edits(id INTEGER PRIMARY KEY, path TEXT, original TEXT, replacement TEXT)")
            yield db

    def save(self, agent):
        if not getattr(agent, "chat_id", None):
            agent.chat_id = uuid4().hex
        payload = json.dumps(dict(messages=agent.messages[1:], budget=vars(agent.budget),
                                  tokens=agent.total_tokens, cost=agent.total_cost, priced=agent.priced))
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO chats VALUES(?,?,?,?)",
                       (agent.chat_id, datetime.now().isoformat(timespec="seconds"), agent.model, payload))

    def sessions(self):
        with self.db() as db:
            return db.execute("SELECT id, updated, model FROM chats ORDER BY updated DESC, rowid DESC").fetchall()

    def load(self, agent, session_id):
        with self.db() as db:
            row = db.execute("SELECT data FROM chats WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise ValueError("Unknown session for this project")
        saved = json.loads(row[0])
        budget = Budget()
        for key in vars(budget):
            if key in saved["budget"]:
                setattr(budget, key, saved["budget"][key])
        agent.messages = agent.messages[:1] + saved["messages"]
        agent.budget = budget
        agent.chat_id = session_id
        agent.total_tokens, agent.total_cost, agent.priced = saved["tokens"], saved["cost"], saved["priced"]
        agent.refresh()

    def apply(self, path, before, after, change):
        with self.db() as db:
            db.execute("INSERT INTO edits(path, original, replacement) VALUES(?,?,?)",
                       (str(path), before, after))
            change()

    def undo(self, workspace, confirm):
        if workspace.profile == "read-only":
            raise PermissionError("Read-only profile")
        with self.db() as db:
            row = db.execute("SELECT id,path,original,replacement FROM edits ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                return "No checkpoints"
            ident, raw, original, replacement = row
            path, inside = workspace.target("undo", raw)
            if not inside:
                raise PermissionError("Undo is limited to project files")
            action = "Delete created file" if original is None else "Restore previous contents of"
            if not confirm(f"{action} {raw!r}?"):
                return "Undo cancelled"
            current = workspace.read(path) if path.exists() else None
            if current != replacement:
                raise ValueError("File changed since checkpoint. Undo stopped.")
            if original is None:
                path.unlink()
            else:
                workspace.save(path, original.encode("utf8"), current)
            db.execute("DELETE FROM edits WHERE id=?", (ident,))
            return f"Undid change to {raw}"
