import tkinter as tk
from unittest.mock import patch
from desktop import Desktop
from pathlib import Path

root = tk.Tk()
root.withdraw()
app = Desktop(root)
for field, value in zip(app.fields, ["http://localhost", "mock", "", "{}", str(Path.cwd())]):
    field.delete(0, "end")
    field.insert(0, value)
app.timeouts[0].set("15")
app.timeouts[1].set("90")
app.fields[3].delete(0, "end")
app.fields[3].insert(0, '{"X-Demo":"example"}')
app.python.set(True)
app.yolo.set(True)
app.toggle_setup()
app.toggle_setup()
from PIL import Image
from tempfile import TemporaryDirectory
with TemporaryDirectory(dir=Path.cwd()) as tmp:
    path = Path(tmp) / "sample.png"
    Image.new("RGB", (10, 10)).save(path)
    with patch("desktop.filedialog.askopenfilenames", return_value=[path, path]):
        app.attach()
        assert len(app.tray.winfo_children()) == 2
        app.tray.winfo_children()[0].invoke()
        assert len(app.attachments) == 1
app.prompt.insert("end", "hello")
with patch("desktop.Assistant.chat", return_value="verified") as chat:
    app.send()
    root.after(500, root.quit)
    root.mainloop()
assert chat.call_args.args[0][1]["type"] == "image_url"
assert app.agent.timeout == (15, 90)
assert app.session.headers["X-Demo"] == "example"
assert app.agent.workspace.yolo and not app.attachments
assert not app.busy and "verified" in app.history.get("1.0", "end")
app.toggle_activity()
assert app.panel.winfo_manager()
app.prompt.insert("end", "check activity")
with patch("llm_connection.requests.Session.post") as post:
    response = post.return_value.__enter__.return_value
    response.status_code = 200
    response.json.return_value = {"choices": [{"message": {"content": "ok",
        "reasoning_summary": "Public summary example", "reasoning": "private trace"}}],
        "usage": {"total_tokens": 123}}
    app.send()
    root.after(500, root.quit)
    root.mainloop()
timeline = app.timeline.get("1.0", "end")
assert "Provider summary" in timeline and "Public summary" in timeline and "Total 123" in timeline
assert "private trace" not in timeline and "example" not in timeline and "base64" not in timeline
app.toggle_activity()
assert not app.panel.winfo_manager()
assert "Est." in app.context_label.get()
app.context_size.set("8192")
app.agent.messages.extend([{"role":"user", "content":"test next request"},
                           {"role":"assistant", "content":"finished"}])
app.compact_btn.invoke()
root.after(500, root.quit)
root.mainloop()
assert "8,192" in app.context_label.get() and "check activity" in app.agent.budget.memory()
app.memory_btn.invoke()
assert any(isinstance(child, tk.Toplevel) for child in root.winfo_children())
previous = app.agent
app.fields[1].delete(0,"end")
app.fields[1].insert(0,"other")
assert app.connect() and app.agent is previous
with TemporaryDirectory(dir=Path.cwd()) as project:
    with patch("desktop.filedialog.askdirectory",return_value=project):
        app.browse()
    assert app.connect() and app.agent is not previous
    assert app.agent.workspace.root == Path(project).resolve()
    assert len(app.agent.messages) == 1
app.reset()
assert not app.timeline.get("1.0", "end").strip()
app.close()
print("Tk smoke passed")
