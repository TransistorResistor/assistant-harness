"""Project search and opt-in extensions. No shell or model-selected server addresses."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import os
import subprocess
from urllib.parse import urlsplit

import llm_connection as llm


def project_lines(ws, base):
    scanned = 0
    for folder, dirs, files in os.walk(base, followlinks=False):
        if ws.cancel and ws.cancel.is_set():
            raise InterruptedError("Stopped")
        allowed = []
        for name in sorted(dirs):
            if name.startswith(".") or name.lower() in ("venv", "__pycache__", "node_modules", "dist", "build"):
                continue
            try:
                ws.target("search", os.path.join(folder, name))
                allowed.append(name)
            except (OSError, ValueError):
                continue
        dirs[:] = allowed
        for name in sorted(files):
            if name.startswith(".") or name.lower().endswith((".env", ".pem", ".key", ".db", ".sqlite")):
                continue
            if scanned >= 2000:
                return
            scanned += 1
            try:
                path, _ = ws.target("search", os.path.join(folder, name))
                text = ws.read(path)
            except (OSError, ValueError):
                continue
            yield str(path.relative_to(ws.root)), text.splitlines()


@lru_cache(maxsize=1)
def encoder(model):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model, local_files_only=True, trust_remote_code=False)


def search(ws, base, query, semantic=False):
    if not query.strip() or not base.is_dir() or not base.is_relative_to(ws.root):
        raise ValueError("Specify a project directory and nonempty query")
    results = []
    for path, lines in project_lines(ws, base):
        if semantic:
            for i in range(0, len(lines), 20):
                results.append((path, i+1, "\n".join(lines[i:i+20])[:1000]))
                if len(results) == 500:
                    break
            if len(results) == 500:
                break
        else:
            for i, line in enumerate(lines, 1):
                if query.casefold() in line.casefold():
                    results.append((path, i, line[:320]))
                    if len(results) >= 60:
                        return results
    if not semantic or not results:
        return results
    try:
        model = encoder(os.environ["ASSISTANT_EMBED_MODEL"])
        # Keep embeddings in project memory only and refresh after file changes.
        if getattr(ws, "_chunks", None) != results:
            vectors = model.encode([r[2] for r in results], normalize_embeddings=True)
            ws._vectors, ws._chunks = vectors, results
        scores = ws._vectors @ model.encode(query, normalize_embeddings=True)
        return [results[i] for i in scores.argsort()[::-1][:8]]
    except Exception as exc:
        raise ValueError(f"Local semantic index unavailable ({type(exc).__name__})") from None


def git_view(root, action):
    if not (root / ".git").exists():
        raise ValueError("Choose a Git repository root")
    choices = {"Status": ["status", "--short", "--branch"],
               "Diff": ["diff", "--no-ext-diff", "--no-textconv"],
               "Staged": ["diff", "--cached", "--no-ext-diff", "--no-textconv"],
               "Branches": ["branch", "--list"], "History": ["log", "-15", "--oneline"]}
    result = subprocess.run(["git", "--no-pager", "-c", "core.fsmonitor=false", *choices[action]],
                            cwd=root, capture_output=True, timeout=12, text=True, errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return (result.stdout or result.stderr or "No changes")[:100000]


async def mcp_request(url, name, raw):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    args = json.loads(raw or "{}")
    if not isinstance(args, dict):
        raise ValueError("Expected JSON object")
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if not name:
                data = (await session.list_tools()).tools
            else:
                data = (await session.call_tool(name, args)).content
            return json.dumps([item.model_dump(mode="json") for item in data], ensure_ascii=False)[:16000]


def mcp(ws, args):
    url = os.getenv("ASSISTANT_MCP_URL", "")
    parsed = urlsplit(url)
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("localhost","127.0.0.1","::1")):
        raise ValueError("Configure an HTTPS or loopback MCP server")
    if not ws.ask(f"Allow MCP at {parsed.hostname} to run {args['name'] or 'list tools'!r} "
                  f"with {args['arguments']!r}? External tools can change data."):
        raise PermissionError("MCP declined")
    try:
        return asyncio.run(asyncio.wait_for(mcp_request(url, args["name"], args["arguments"]), 45))
    except Exception as exc:
        raise ValueError(f"MCP request failed ({type(exc).__name__})") from None


def reviewers(agent, args):
    if not agent.workspace.ask(f"Send two additional paid, independent reviews to {agent.model!r}? {args!r}"):
        raise PermissionError("Reviews declined")

    def review(task):
        usage = []
        with llm.create_session(headers=agent.session.headers) as client:
            message = llm.complete(client, agent.endpoint, agent.model,
                [{"role":"system", "content":"Independently review the supplied material. No tools. Give concise findings."},
                 {"role":"user", "content":task}], timeout=agent.timeout, bill=usage.append)
            return message["content"][:4000], usage

    answers = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for text, usages in pool.map(review, (args["first"], args["second"])):
            for usage in usages:
                agent.bill(usage)
            answers.append(text)
    return answers
