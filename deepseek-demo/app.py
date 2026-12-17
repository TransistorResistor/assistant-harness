"""Self-contained notes web app.

Standard library only: wsgiref.simple_server + sqlite3.

Routes
------
GET  /            -> HTML page with a form posting to /notes
POST /notes       -> insert a note from form field "text"; then redirect (303)
                     to / (or return 201 if the client does not want a redirect)
GET  /notes       -> JSON array of {"id": int, "text": str}

Storage
-------
SQLite database `notes.db` located beside this file. The table

    notes(id integer primary key, text text not null)

is created automatically if it does not exist. All values are written using
SQL parameters (no string interpolation into SQL), and all HTML output is
escaped with `html.escape`.

Notes are stored as TEXT exactly as received by SQLite, so UTF-8, newlines,
single quotes, double quotes, literal backslashes and other Unicode are
preserved unchanged.

Running
-------
If executed directly this serves only on 127.0.0.1 port 8765:

    python app.py
"""

import html
import json
import os
import sqlite3
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.db")

PAGE_TITLE = "Notes \u2014 O'Reilly demo"


def _connect():
    """Open the notes database, creating the table on first use."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS notes ("
        "id INTEGER PRIMARY KEY, "
        "text TEXT NOT NULL)"
    )
    conn.commit()
    return conn


def _list_notes():
    """Return a list of {"id": int, "text": str} dicts, oldest first."""
    conn = _connect()
    try:
        rows = conn.execute("SELECT id, text FROM notes ORDER BY id").fetchall()
    finally:
        conn.close()
    return [{"id": row[0], "text": row[1]} for row in rows]


def _add_note(text):
    """Insert a note using a parameterized query; return its new id."""
    conn = _connect()
    try:
        cur = conn.execute("INSERT INTO notes (text) VALUES (?)", (text,))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _page():
    """Build the HTML page, escaping every dynamic value."""
    title = html.escape(PAGE_TITLE)
    items = []
    for note in _list_notes():
        items.append(
            "<li><span class=\"id\">#{}</span> {}</li>".format(
                html.escape(str(note["id"])),
                html.escape(note["text"]),
            )
        )
    listing = "\n".join(items) if items else "<li class=\"empty\">No notes yet.</li>"
    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<title>{title}</title>\n"
        "</head>\n"
        "<body>\n"
        "<h1>{title}</h1>\n"
        "<form method=\"post\" action=\"/notes\">\n"
        "<label for=\"text\">Note</label>\n"
        "<textarea id=\"text\" name=\"text\" rows=\"3\" cols=\"40\"></textarea>\n"
        "<button type=\"submit\">Add note</button>\n"
        "</form>\n"
        "<ul>\n{listing}\n</ul>\n"
        "</body>\n"
        "</html>\n"
    ).format(title=title, listing=listing)


def _response(start_response, status, body, content_type):
    """Emit a simple response with correct UTF-8 byte length."""
    if isinstance(body, str):
        body = body.encode("utf-8")
    headers = [
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
    ]
    start_response(status, headers)
    return [body]


def application(environ, start_response):
    """WSGI entry point."""
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = environ.get("PATH_INFO") or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/") or "/"

    if method == "GET" and path == "/":
        return _response(start_response, "200 OK", _page(), "text/html; charset=utf-8")

    if method == "GET" and path == "/notes":
        payload = json.dumps(_list_notes(), ensure_ascii=False)
        return _response(
            start_response, "200 OK", payload, "application/json; charset=utf-8"
        )

    if method == "POST" and path == "/notes":
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        raw = environ["wsgi.input"].read(length) if length > 0 else b""
        text = parse_qs(raw.decode("utf-8"), keep_blank_values=True).get("text", [""])[0]
        note_id = _add_note(text)

        # Redirect (303 See Other) back to the page; clients that send
        # Accept: application/json get a 201 with the created note instead.
        accept = environ.get("HTTP_ACCEPT", "")
        if "application/json" in accept:
            body = json.dumps(
                {"id": note_id, "text": text}, ensure_ascii=False
            )
            return _response(
                start_response, "201 Created", body, "application/json; charset=utf-8"
            )
        start_response("303 See Other", [("Location", "/")])
        return [b""]

    if method == "HEAD" and path in ("/", "/notes"):
        body = _page() if path == "/" else json.dumps(_list_notes(), ensure_ascii=False)
        content_type = (
            "text/html; charset=utf-8"
            if path == "/"
            else "application/json; charset=utf-8"
        )
        return _response(start_response, "200 OK", body, content_type)

    body = "404 Not Found\n"
    return _response(start_response, "404 Not Found", body, "text/plain; charset=utf-8")


def main():
    """Serve on 127.0.0.1:8765 only, using a single-threaded stdlib server."""
    httpd = make_server("127.0.0.1", 8765, application)
    print("Serving on http://127.0.0.1:8765/ (Ctrl+C to stop)")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
