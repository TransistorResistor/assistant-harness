import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import unittest
from unittest.mock import patch, Mock
from tempfile import TemporaryDirectory
from pathlib import Path

from harness import Workspace, main


class Tests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        self.root.mkdir()
        self.other = self.root.parent / "outside.txt"
        self.other.write_text("private")
        self.ask = Mock(return_value=False)
        self.ws = Workspace(self.root, self.ask)

    def test_external(self):
        args = dict(path="../outside.txt")
        with self.assertRaises(PermissionError):
            self.ws.run("read_file", args)
        self.ask.return_value = True
        self.assertEqual(self.ws.run("read_file", args), "private")
        self.ask.return_value = False
        with self.assertRaises(PermissionError):
            self.ws.run("read_file", dict(path=str(self.other)))
        self.assertEqual(self.ask.call_count, 3)

    def test_strict(self):
        self.ws.strict = self.ws.allow_writes = True
        with self.assertRaises(PermissionError):
            self.ws.run("write_file", dict(path="../outside.txt", content="bad"))
        self.ask.assert_not_called()
        self.assertEqual(self.other.read_text(), "private")

    def test_external_write(self):
        self.ws.allow_writes = True
        self.ask.side_effect = [True, False]
        with self.assertRaises(PermissionError):
            self.ws.run("write_file", dict(path=str(self.other), content="bad"))
        self.assertEqual(self.other.read_text(), "private")

    def test_review(self):
        args = dict(path="sub/test.py", content="a = 1\r\n")
        with self.assertRaises(PermissionError):
            self.ws.run("write_file", args)
        self.assertFalse((self.root / "sub").exists())
        self.ask.return_value = True
        self.ws.run("write_file", args)
        self.ws.run("edit_file", dict(path=args["path"], old="1", new="2"))
        self.assertEqual((self.root / args["path"]).read_bytes(), b"a = 2\r\n")
        self.assertEqual(self.ws.run("list_directory", dict(path=".")), ["sub/"])

    def test_hardlink(self):
        (self.root / "link").hardlink_to(self.other)
        with self.assertRaises(PermissionError):
            self.ws.run("read_file", dict(path="link"))

    def test_api(self):
        (self.root / "a.txt").write_text("hello")
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append((self.headers, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                message = {"content": "done"}
                if len(calls) == 1:
                    message = {"tool_calls": [dict(id="1", type="function", function=dict(
                        name="read_file", arguments=json.dumps(dict(path="a.txt"))))]}
                body = json.dumps({"choices": [{"message": message}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                argv = ["harness.py", "--root", str(self.root), "--model", "test",
                        "--endpoint", f"http://127.0.0.1:{server.server_port}/chat/completions",
                        "-H", "X-Test: cli", "read a.txt"]
                with patch("sys.argv", argv), patch.dict(os.environ, {
                        "ASSISTANT_API_KEY": "demo", "ASSISTANT_HEADERS": '{"X-Test":"env","X-Env":"yes"}'}):
                    main()
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(len(calls), 2)
        for headers, body in calls:
            self.assertEqual(headers["X-Test"], "cli")
            self.assertEqual(headers["X-Env"], "yes")
            self.assertEqual(headers["Authorization"], "Bearer demo")
        self.assertEqual(json.loads(calls[1][1]["messages"][-1]["content"]), {"result": "hello"})
