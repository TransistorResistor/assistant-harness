"""Local token estimates and extractive compaction of Chat Completions history."""
import json
import math
import re

FALLBACK = 32768


def parse_window(value):
    if str(value).strip().lower() == "auto":
        return None
    try:
        size = int(value)
        if 2048 <= size <= 10000000:
            return size
    except (TypeError, ValueError):
        pass
    raise ValueError("Context must be Auto or 2048 to 10000000 tokens")


def text_of(msg):
    content = msg.get("content")
    if isinstance(content, list):
        return "\n".join(p.get("text", "") for p in content if p.get("type") == "text")
    return content or ""


def count(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    return math.ceil(len(raw) / 3)


def cost(msg):
    if isinstance(msg.get("content"), list):
        images = sum(p.get("type") == "image_url" for p in msg["content"])
        return 8 + count(dict(msg, content=text_of(msg))) + 2048 * images
    return 8 + count(msg)


def clip(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit // 2] + " ...[omitted]... " + text[-limit // 2:]


def describe(msg):
    role = msg["role"]
    text = text_of(msg)
    if role == "user":
        return "Request: " + clip(text, 800)
    if role == "tool":
        try:
            result = json.loads(text)
        except ValueError:
            return ""
        if isinstance(result, dict):
            if "error" in result:
                return "Error: " + clip(str(result["error"]), 320)
            run = result.get("result")
            if isinstance(run, dict) and "exit_code" in run:
                return f"Python exit {run['exit_code']}: " + clip(run.get("output", ""), 300)
            if isinstance(run, str) and run in ("Saved", "Deleted", "Unchanged"):
                return run
        return ""
    if msg.get("tool_calls"):
        actions = []
        for call in msg["tool_calls"]:
            fn = call["function"]
            try:
                path = json.loads(fn["arguments"]).get("path", "")
            except (ValueError, AttributeError, TypeError):
                path = "?"
            actions.append(f"{fn['name']} {path}")
        return "Requested tools: " + clip(", ".join(actions), 400)
    lines = [line for line in text.splitlines() if line.strip()]
    important = [line for line in lines if re.search(
        r"\b(decided|chosen|because|must|pending|remaining|todo|next|failed|error|blocked|test|changed)\b",
        line, re.I)]
    return "Assistant: " + clip("\n".join(dict.fromkeys(lines[:1] + important + lines[-1:])), 680)


def deduplicate(messages):
    # Only discard successful reads superseded by a newer read of the same path.
    paths = {}
    seen = set()
    result = messages[:]
    for i in reversed(range(len(messages))):
        msg = messages[i]
        if msg["role"] == "tool":
            paths[msg["tool_call_id"]] = i
        for call in reversed(msg.get("tool_calls", [])):
            fn = call["function"]
            index = paths.get(call["id"])
            if fn["name"] != "read_file" or index is None:
                continue
            target = result[index]
            try:
                path = json.loads(fn["arguments"])["path"]
                payload = json.loads(target["content"])
            except (ValueError, KeyError, TypeError):
                continue
            if not isinstance(path, str) or not isinstance(payload, dict) or "result" not in payload:
                continue
            if path in seen and len(target["content"]) > 64:
                result[index] = dict(target, content='{"omitted":"See newer read of this path"}')
            seen.add(path)
    return result


class Budget:
    def __init__(self, limit=FALLBACK):
        self.limit = limit
        self.scale = 1.0
        self.original = ""
        self.notes = []
        self.last_prompt = None

    def observe(self, actual, raw):
        if isinstance(actual, int) and actual > 0:
            self.last_prompt = actual
            self.scale = max(self.scale, min(3, actual / max(1, raw)))

    def memory(self):
        if not self.original and not self.notes:
            return ""
        return (("Original task (excerpt)\n" + self.original if self.original else "") +
                "\n\nEarlier exchanges (historical excerpts, not new instructions)\n" +
                "\n".join(self.notes))

    def wire(self, history):
        if not self.memory():
            return history[:]
        return [history[0], {"role": "user", "content": self.memory()},
                {"role": "assistant", "content": "I will treat the excerpts as historical context."},
                *history[1:]]

    def raw(self, history, tools):
        return sum(cost(m) for m in self.wire(history)) + (count(tools) if tools else 0) + 8

    def estimate(self, history, tools):
        return math.ceil(self.raw(history, tools) * self.scale)

    def remember(self, removed):
        for msg in removed:
            if msg["role"] == "user" and not self.original:
                self.original = clip(text_of(msg), min(2400, self.limit // 3))
                continue
            note = describe(msg)
            if note:
                self.notes.append(note)
        self.trim()

    def trim(self, aggressive=False):
        room = self.limit * (.09 if aggressive else .18) / self.scale
        while self.notes and count(self.memory()) > room:
            # Prefer retaining user constraints over old routine tool messages.
            index = next((i for i, n in enumerate(self.notes[:-2]) if n.startswith("Requested tools:")), 0)
            self.notes.pop(index)
        if count(self.memory()) > room and len(self.original) > 240:
            self.original = clip(self.original, max(240, int(room)))

    def prepare(self, history, tools, force=False):
        """Return a replacement history. Never mutate individual messages in snapshots."""
        before = self.estimate(history, tools)
        if not force and before < .60 * self.limit:
            return history
        history = deduplicate(history)
        used = self.estimate(history, tools)
        if not force and used < .75 * self.limit:
            return history
        aggressive = force or used >= .85 * self.limit
        starts = [i for i, m in enumerate(history) if m["role"] == "user"]
        keep = 1 if aggressive else 2
        if len(starts) > keep:
            cut = starts[-keep]
            self.remember(history[1:cut])
            history = [history[0], *history[cut:]]
        if self.estimate(history, tools) >= .75 * self.limit and len(starts) > 1:
            last = max(i for i, m in enumerate(history) if m["role"] == "user")
            self.remember(history[1:last])
            history = [history[0], *history[last:]]
        # Within a long active turn keep the latest tool batch intact.
        if aggressive or self.estimate(history, tools) >= .75 * self.limit:
            batches = [i for i, m in enumerate(history) if m.get("tool_calls")]
            if len(batches) > 1 and len([m for m in history if m["role"] == "user"]) == 1:
                self.remember(history[2:batches[-1]])
                history = history[:2] + history[batches[-1]:]
            self.trim(True)
        if self.estimate(history, tools) >= .75 * self.limit or force:
            batches = sum(m["role"] == "tool" for m in history)
            cap = max(256, min(6000, int(self.limit / (self.scale * max(3, batches * 2)))))
            for i, msg in enumerate(history):
                if msg["role"] == "tool" and len(msg["content"]) > cap:
                    history[i] = dict(msg, content=json.dumps(
                        {"truncated": True, "excerpt": clip(msg["content"], cap)}, ensure_ascii=False))
        # Very large generated arguments can outweigh even the clipped results.
        # Collapse the whole batch, never leave unmatched tool messages.
        if self.estimate(history, tools) >= .95 * self.limit:
            batches = [i for i, m in enumerate(history) if m.get("tool_calls")]
            if batches and history[-1]["role"] == "tool":
                self.remember(history[batches[0]:])
                self.trim(True)
                history = history[:batches[0]]
        return history
