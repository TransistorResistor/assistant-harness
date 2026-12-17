import json
import sqlite3
import unittest
from unittest.mock import MagicMock, patch

import test_harness
import llm_connection as llm
from harness import Assistant, Workspace
from project_store import Store


class Projects(unittest.TestCase):
    setUp = test_harness.Tests.setUp

    def test_undo_and_conflict(self):
        store = self.ws.journal = Store(self.root, self.root.parent / "state")
        self.ask.return_value = True
        p = self.root / "a.txt"
        self.ws.run("write_file", dict(path=p.name, content="one"))
        self.ws.run("write_file", dict(path=p.name, content="two"))
        self.ws.run("delete_file", dict(path=p.name))
        store.undo(self.ws, self.ask)
        self.assertEqual(p.read_text(), "two")
        store.undo(self.ws, self.ask)
        self.assertEqual(p.read_text(), "one")
        p.write_text("manual")
        with self.assertRaises(ValueError):
            store.undo(self.ws, self.ask)
        self.assertEqual(p.read_text(), "manual")
        self.assertEqual(Store(self.root.parent, store.folder).undo(self.ws, self.ask), "No checkpoints")

    def test_restore(self):
        store = Store(self.root, self.root.parent / "state")
        agent = Assistant(MagicMock(), "local", "model", self.ws)
        agent.messages.append({"role":"user","content":"goal"})
        agent.budget.original = "first"
        store.save(agent)
        fresh = Assistant(MagicMock(), "local", "other", self.ws)
        store.load(fresh, store.sessions()[0][0])
        self.assertEqual(fresh.messages, agent.messages)
        self.assertEqual(fresh.budget.original, "first")
        self.assertEqual(Store(self.root.parent, store.folder).sessions(), [])

    def test_sql(self):
        db = sqlite3.connect(self.root/"db.sqlite")
        db.executescript("CREATE TABLE notes(body); INSERT INTO notes VALUES ('O''Reilly');")
        db.close()
        self.ws.profile = "database"
        self.ask.return_value = True
        args = dict(path="db.sqlite", sql="select * from notes where body='O''Reilly'")
        self.assertEqual(self.ws.run("inspect_sqlite", args)["rows"], [["O'Reilly"]])
        for sql in ("delete from notes", "attach ':memory:' as foo", "PRAGMA user_version=1"):
            with self.assertRaises(ValueError):
                self.ws.run("inspect_sqlite", dict(args, sql=sql))

    def test_search_and_profile(self):
        self.ws.profile = "read-only"
        (self.root/"file.py").write_text("def example(): pass")
        self.assertEqual(self.ws.run("search_code",dict(path=".",query="example"))[0][1], 1)
        with self.assertRaises(PermissionError):
            self.ws.run("write_file",dict(path="x",content="bad"))

    def test_instructions(self):
        (self.root/"AGENTS.md").write_text("Use SQLite.")
        agent = Assistant(MagicMock(),"local","model",self.ws)
        self.assertIn("Use SQLite.",agent.messages[0]["content"])


class Transport(unittest.TestCase):
    def test_interleaved(self):
        payload = json.dumps({"content": "O'Reilly \"hello\" \\path\nnext line"})
        chunks = []
        for i in range(0,len(payload),3):
            calls = [{"index":j, "function":{"arguments":payload[i:i+3]}} for j in (0,1)]
            if i == 0:
                for j,call in enumerate(calls):
                    call["id"] = str(j)
                    call["function"]["name"] = "write_file"
            chunks.append(b"data: " + json.dumps({"choices":[{"delta":{"tool_calls":calls}}]}).encode())
        response = MagicMock()
        response.iter_lines.return_value = chunks + [b"data: [DONE]"]
        result = llm.stream_payload(response, print)["choices"][0]["message"]["tool_calls"]
        self.assertEqual([call["function"]["arguments"] for call in result], [payload, payload])
        response.iter_lines.return_value = chunks[:-1]
        with self.assertRaises(ValueError):
            llm.stream_payload(response, print)

    def test_retry(self):
        session = MagicMock()
        session.post.side_effect = [MagicMock(status_code=429,headers={"Retry-After":"1"}),MagicMock(status_code=200)]
        with patch("llm_connection.time.sleep") as sleep:
            self.assertEqual(llm.post(session,"local",{},(1,1),None,True).status_code,200)
            sleep.assert_called_once_with(1)
