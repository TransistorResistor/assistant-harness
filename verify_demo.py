"""Local HTTP and SQLite verification for the reviewed DeepSeek demo."""
from pathlib import Path
from threading import Thread
from wsgiref.simple_server import make_server
import html
import runpy
import sqlite3
import requests

root = Path(__file__).parent / "deepseek-demo"
db = root / "notes.db"
app = runpy.run_path(str(root / "app.py"))["application"]
notes = ["O'Reilly said \"hello\". C:\\notes\\new\nnext line \u2603 \u4e2d", "Ada & Lee <sample> + 50%"]
with make_server("127.0.0.1", 0, app) as server, requests.Session() as session:
    session.trust_env = False
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        original = session.get(base+"/notes",timeout=5).json()
        if original and original != [dict(id=i, text=t) for i,t in enumerate(notes,1)]:
            raise ValueError("Unexpected demo contents. Refusing to change them")
        if not original:
            for index, note in enumerate(notes):
                response = session.post(base+"/notes", data={"text":note}, timeout=5,
                    headers={"Accept":"application/json" if index else "text/html"}, allow_redirects=False)
                assert response.status_code == (201 if index else 303)
        results = session.get(base+"/notes", timeout=5).json()
        assert results == [dict(id=i, text=t) for i,t in enumerate(notes,1)]
        page = session.get(base+"/",timeout=5).text
        assert all(html.escape(t) in page for t in notes)
        assert session.get(base+"/missing",timeout=5).status_code == 404
    finally:
        server.shutdown()
        worker.join()
conn = sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)
try:
    assert conn.execute("pragma integrity_check").fetchone() == ("ok",)
    assert conn.execute("SELECT id,text FROM notes ORDER BY id").fetchall() == list(enumerate(notes,1))
    print("SQLite rows, HTML escaping and JSON round trip verified")
finally:
    conn.close()
