"""Shared HTTP configuration and Chat Completions transport for both clients."""
import json
import time
from time import perf_counter
from activity import summaries

import requests
from requests import RequestException

DEFAULT_ENDPOINT = "http://127.0.0.1:8000/v1/chat/completions"
DEFAULT_TIMEOUT = (10, 120)  # connect, read in seconds


def parse_headers(raw, overrides=()):
    headers = json.loads(raw or "{}")
    if not isinstance(headers, dict) or not all(isinstance(v, str) for v in headers.values()):
        raise ValueError("Headers must be a JSON object of strings")
    merged = requests.structures.CaseInsensitiveDict(headers)
    for header in overrides:
        name, sep, value = header.partition(":")
        if not sep or not name.strip():
            raise ValueError("Use -H 'Name: value'")
        merged[name.strip()] = value.strip()
    return merged


def create_session(api_key=None, headers=None):
    """Caller owns this session. Reuse it until chat settings change."""
    session = requests.Session()
    session.trust_env = False
    if api_key:
        session.headers["Authorization"] = "Bearer " + api_key
    session.headers.update(headers or {})
    return session


class ContextOverflow(ValueError):
    pass


def detect_window(endpoint, model):
    # Only query the public catalog for the exact OpenRouter endpoint.
    if endpoint.rstrip("/") != "https://openrouter.ai/api/v1/chat/completions":
        return None
    try:
        with create_session() as public:
            with public.get("https://openrouter.ai/api/v1/models", timeout=(3, 5),
                            allow_redirects=False) as response:
                if response.status_code == 200:
                    for entry in response.json()["data"]:
                        size = entry.get("context_length")
                        if entry.get("id") == model and isinstance(size, int) and 2048 <= size <= 10000000:
                            return size
    except (RequestException, TypeError, KeyError, AttributeError, ValueError):
        pass
    return None


def stream_payload(response, emit):
    calls, text, usage, summaries_seen = {}, [], {}, []
    finished = False
    for line in response.iter_lines(chunk_size=512):
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            finished = True
            break
        if not data:
            continue
        event = json.loads(data)
        if "error" in event:
            raise ValueError("Provider returned a stream error")
        if event.get("usage"):
            usage = event["usage"]
        for choice in event.get("choices") or []:
            if choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta") or {}
            summaries_seen.extend(summaries(delta))
            piece = delta.get("content")
            if piece:
                text.append(piece)
                emit(piece)
            for part in delta.get("tool_calls") or []:
                idx = part["index"]
                item = calls.setdefault(idx, {"type": "function", "id": "",
                                               "function": {"name": "", "arguments": ""}})
                if part.get("id"):
                    item["id"] = part["id"]
                fn = part.get("function") or {}
                for key in ("name", "arguments"):
                    item["function"][key] += fn.get(key) or ""
            reason = choice.get("finish_reason")
            if reason in ("length", "error", "content_filter"):
                raise ValueError(f"Generation interrupted ({reason})")
            if reason:
                finished = True
    if not finished:
        raise ValueError("Incomplete response stream. No tools executed for this response.")
    message = {"content": "".join(text) or None}
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
    if summaries_seen:
        message["reasoning_summary"] = "".join(summaries_seen)
    return {"choices": [{"message": message}], "usage": usage}


def post(session, endpoint, body, timeout, activity, stream):
    for attempt in range(3):
        try:
            response = session.post(endpoint, json=body, timeout=timeout,
                                    allow_redirects=False, stream=stream)
        except (requests.ConnectTimeout, requests.ConnectionError) as exc:
            if attempt == 2 or isinstance(exc, requests.exceptions.SSLError):
                raise
            delay = 2 ** attempt
        else:
            if response.status_code not in (429, 502, 503, 504) or attempt == 2:
                return response
            wait = response.headers.get("Retry-After", "")
            delay = int(wait) if isinstance(wait, str) and wait.isdigit() else 2 ** attempt
            if delay > 20:
                return response
            response.close()
        if activity:
            activity("Retry", f"Waiting {delay} s before request {attempt + 2}")
        time.sleep(delay)


def complete(session, endpoint, model, messages, tools=None, timeout=DEFAULT_TIMEOUT, activity=None, observe=None, emit=None, bill=None):
    """Customize provider payload, HTTP options and response parsing here."""
    body = {"model": model, "messages": messages}
    if emit:
        body.update(stream=True, stream_options={"include_usage": True})
    if tools is not None:
        body["tools"] = tools
    if activity:
        activity("API request", f"POST  {model}  |  {len(messages)} messages  |  {len(tools or [])} tools")
    started = perf_counter()
    with post(session, endpoint, body, timeout, activity, bool(emit)) as response:
        if activity:
            activity("API response", f"HTTP {response.status_code}  |  {perf_counter()-started:.2f} s")
        if not 200 <= response.status_code < 300:
            if response.status_code in (400, 413, 422) and any(
                    word in response.text.lower() for word in
                    ("context_length_exceeded", "context length", "context window", "too many tokens")):
                raise ContextOverflow("Provider context exceeded. Reduce the prompt or set a smaller context limit.")
            raise ValueError(f"Endpoint returned HTTP {response.status_code}")
        if emit and "text/event-stream" in response.headers.get("Content-Type", ""):
            payload = stream_payload(response, emit)
        else:
            payload = response.json()
        message = payload["choices"][0]["message"]
        usage = payload.get("usage")
        if bill and isinstance(usage, dict):
            bill(usage)
        if observe and isinstance(usage, dict):
            observe(usage.get("prompt_tokens"))
        if activity:
            if isinstance(usage, dict):
                counts = [f"{label} {usage[key]}" for key, label in
                          (("prompt_tokens", "Input"), ("completion_tokens", "Output"),
                           ("total_tokens", "Total")) if isinstance(usage.get(key), int)]
                if counts:
                    activity("Tokens", "  |  ".join(counts))
            for summary in summaries(message):
                activity("Provider summary", summary)
        return message
