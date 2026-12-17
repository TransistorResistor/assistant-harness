import unittest
import test_harness
from PIL import Image
from pictures import message, picture


class FeatureTests(unittest.TestCase):
    setUp = test_harness.Tests.setUp

    def test_yolo(self):
        self.ws.yolo = True
        self.ws.run("write_file", dict(path="notes.md", content="hello"))
        self.ws.run("edit_file", dict(path="notes.md", old="hello", new="hello world"))
        self.ask.assert_not_called()
        for path in ("notes.md", "main.py", ".private/info.txt", "requirements.txt", "../out.md"):
            with self.assertRaises(PermissionError):
                self.ws.run("write_file", dict(path=path, content="changed"))
        with self.assertRaises(PermissionError):
            self.ws.run("edit_file", dict(path="notes.md", old="hello", new=""))
        self.assertEqual((self.root / "notes.md").read_text(), "hello world")

    def test_delete_always_reviewed(self):
        self.ws.yolo = True
        path = self.root / "notes.txt"
        path.write_text("keep")
        with self.assertRaises(PermissionError):
            self.ws.run("delete_file", dict(path=path.name))
        self.assertEqual(path.read_text(), "keep")
        self.ws.allow_writes = True
        self.ask.return_value = True
        self.ws.run("delete_file", dict(path=path.name))
        self.assertFalse(path.exists())
        self.assertEqual(self.ask.call_count, 2)

    def test_pictures(self):
        path = self.root / "test.png"
        Image.new("RGB", (60, 80)).save(path)
        item = picture(path)
        self.assertEqual(message("hello", []), "hello")
        parts = message("describe", [item, item])
        self.assertEqual(len(parts), 3)
        self.assertTrue(parts[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        path.write_text("invalid")
        with self.assertRaises(OSError):
            picture(path)
