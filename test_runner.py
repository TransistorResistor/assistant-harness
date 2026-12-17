import json
import sqlite3
import os
from unittest.mock import MagicMock, patch
import test_harness
import unittest
from harness import Assistant
from runner import execute


class RunTests(unittest.TestCase):
    setUp = test_harness.Tests.setUp

    def test_disabled_and_declined(self):
        (self.root / "a.py").write_text("open('marker', 'w').close()")
        with self.assertRaises(PermissionError):
            self.ws.run("run_python", {"path": "a.py"})
        self.ask.assert_not_called()
        self.ws.python = self.ws.allow_writes = True
        with self.assertRaises(PermissionError):
            self.ws.run("run_python", {"path": "a.py"})
        self.ask.assert_called_once()
        self.assertFalse((self.root / "marker").exists())

    def test_timeout(self):
        path = self.root / "wait.py"
        path.write_text("import time; time.sleep(10)")
        self.assertEqual(execute(path, self.root, timeout=.2)["status"], "timed out")

    def test_database_debug_cycle(self):
        db = sqlite3.connect(self.root / "demo.db")
        self.addCleanup(db.close)
        db.executescript("create table items(qty integer); insert into items values(3);")
        self.ws.python = True
        self.ask.return_value = True
        script = """import sqlite3, os
assert 'ASSISTANT_API_KEY' not in os.environ
db = sqlite3.connect('file:demo.db?mode=ro', uri=True)
print(db.execute("select name from sqlite_master where type='table'").fetchall())
print(db.execute("select quantity from items").fetchall())
"""
        change = """import sqlite3
db = sqlite3.connect('demo.db')
with db:
    db.execute('update items set qty=4 where qty=3')
print(db.execute('select qty from items').fetchall())
"""
        session = MagicMock()
        agent = Assistant(session, "local", "test", self.ws)
        actions = [("write_file", dict(content=script)), ("run_python", {}),
                   ("edit_file", dict(old="quantity", new="qty")), ("run_python", {}),
                   ("write_file", dict(content=change)), ("run_python", {})]
        replies = [{"tool_calls": [dict(id=str(i), type="function", function=dict(
            name=name, arguments=json.dumps(dict(path="check.py", **args))))]}
            for i, (name, args) in enumerate(actions)]
        response = session.post.return_value.__enter__.return_value
        response.status_code = 200
        response.json.side_effect = [{"choices": [{"message": m}]} for m in replies + [{"content": "ok"}]]
        with patch.dict(os.environ, ASSISTANT_API_KEY="test"):
            self.assertEqual(agent.chat("test"), "ok")
        results = [json.loads(m["content"])["result"] for m in agent.messages if m["role"] == "tool"]
        self.assertIn("no such column", results[1]["output"])
        self.assertIn("items", results[3]["output"])
        self.assertIn("(3,)", results[3]["output"])
        self.assertEqual(results[5]["exit_code"], 0)
        self.assertEqual(db.execute("select qty from items").fetchone(), (4,))
        self.assertEqual(self.ask.call_count, 6)
