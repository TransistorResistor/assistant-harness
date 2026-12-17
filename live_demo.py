"""Explicit live test. Run manually with a key file. Never executes generated code."""
from pathlib import Path
import re
import sys

from harness import Assistant, Workspace
from llm_connection import create_session

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "deepseek/deepseek-v4.1-flash"


class DemoWorkspace(Workspace):
    def run(self, name, args):
        paths = {"write_file": "app.py", "edit_file": "app.py", "read_file": "app.py",
                 "inspect_sqlite": "notes.db", "list_directory": "."}
        if name not in paths or args.get("path") != paths[name]:
            raise ValueError("Use app.py, notes.db or . only")
        return super().run(name, args)


def event(label, value):
    if label == "Tool call":
        print(label, value["tool"], flush=True)
    elif label in ("Tool error", "Usage", "Tokens", "API response", "Retry"):
        print(label, str(value)[:250], flush=True)


def main():
    key = re.search(r"sk-or-v1-[a-zA-Z0-9_-]{32,}", Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    if not key:
        raise SystemExit("Missing OpenRouter key")
    root = Path(__file__).parent / "deepseek-demo"
    inspect = "--inspect" in sys.argv
    if inspect:
        if not (root / "notes.db").is_file():
            raise SystemExit("Run the separate local verification first")
        prompt = """Examine notes.db with inspect_sqlite. First inspect schema, then run a SELECT
        to list all notes and their IDs. Also use a SQL string literal containing an escaped
        apostrophe to count rows with O'Reilly in the text. Return the exact text and count.
        Do not edit anything."""
    else:
        root.mkdir(exist_ok=False)
        prompt = r"""Build a basic self-contained web app using a write_file call to create app.py.
Use Python 3.11 standard library only, wsgiref.simple_server and SQLite. Provide a WSGI
callable named application, an HTML form on GET /, POST /notes with form field text
(redirect to / or return 201), and GET /notes returning a JSON array of {id,text}.
Store notes in notes.db beside app.py. Create table notes(id integer primary key,text text not null)
automatically. Use SQL parameters and escape HTML. Accept UTF-8, newlines, single and double quotes,
literal backslashes and Unicode unchanged. Include "O'Reilly" in the page title.
If run directly serve only on 127.0.0.1 port 8765. No other network, subprocesses or file access.
Use exactly one file. Do not run anything. Read it back with read_file to check your work."""
    with create_session(key.group()) as session:
        with session.get("https://openrouter.ai/api/v1/models", timeout=20, allow_redirects=False) as r:
            entry = next(m for m in r.json()["data"] if m["id"] == MODEL)
            print(MODEL, "tools" in entry["supported_parameters"], flush=True)
        ws = DemoWorkspace(root, strict=True, profile="database", log=lambda line: None,
                           ask=lambda q: inspect and q.startswith("Read "), allow_writes=not inspect)
        agent = Assistant(session, ENDPOINT, MODEL, ws, activity=event, window=32768)
        agent.emit = lambda piece: None
        print(agent.chat(prompt)[:1200].encode("ascii","backslashreplace").decode())


if __name__ == "__main__":
    main()
