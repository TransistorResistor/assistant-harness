"""Approved, noninteractive local Python execution."""
import os
import subprocess
import sys
import threading
import time


def execute(path, root, timeout=60, cancel=None, interpreter=None):
    # Keep provider credentials and unrelated environment variables out of children.
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH", "HOME",
            "USERPROFILE", "LOCALAPPDATA", "APPDATA", "LANG", "DISPLAY", "XAUTHORITY"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    command = [interpreter or sys.executable, "-E", "-s", "-X", "utf8", "-u", str(path)]
    process = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    tail = bytearray()
    limit = 24000
    lock = threading.Lock()
    truncated = False

    def drain():
        nonlocal truncated
        with process.stdout as stream:
            while block := stream.read1(8192):
                with lock:
                    tail.extend(block)
                    if len(tail) > limit:
                        truncated = True
                        del tail[:-limit]

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    status = "finished"
    try:
        while process.poll() is None:
            if cancel and cancel.is_set():
                status = "stopped"
                break
            if time.monotonic() >= deadline:
                status = "timed out"
                break
            time.sleep(.05)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        reader.join(1)
    with lock:
        return dict(status=status, exit_code=process.returncode,
                    truncated=truncated or reader.is_alive(), output=tail.decode("utf8", "replace"))
