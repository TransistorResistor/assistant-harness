"""Local, bounded activity previews. Never serialize HTTP bodies or headers."""
import json
import re

SENSITIVE = re.compile(r"(?i)(?:api[_-]?key|authorization|password|secret|token|cookie)[\"']?\s*[:=]")
IMAGE = re.compile(r"data:image/[^,\s]+,[^\s\"']+", re.I)
TOKEN = re.compile(r"(?i)\b(?:sk-[\w-]+|bearer\s+[^\s\"']+)")


def preview(value, secrets=()):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2)
    for secret in secrets:
        if secret:
            value = value.replace(secret, "[hidden]").replace(json.dumps(secret, ensure_ascii=False)[1:-1], "[hidden]")
    value = TOKEN.sub("[hidden]", IMAGE.sub("[image omitted]", value))
    value = "\n".join("[sensitive line omitted]" if SENSITIVE.search(line) else line
                      for line in value.splitlines())
    return value[:3000] + ("\n[preview truncated]" if len(value) > 3000 else "")


def summaries(message):
    """Only explicit public summaries, never free-form reasoning or encrypted fields."""
    direct = message.get("reasoning_summary")
    if isinstance(direct, str) and direct.strip():
        yield direct
    details = message.get("reasoning_details")
    if isinstance(details, list):
        for entry in details:
            if isinstance(entry, dict) and entry.get("type") == "reasoning.summary":
                summary = entry.get("summary")
                if isinstance(summary, str) and summary.strip():
                    yield summary
