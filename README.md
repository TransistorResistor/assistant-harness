# Python coding assistant

Use Python 3.11+ with an OpenAI-compatible Chat Completions endpoint and a model that supports function tools. Supply the full POST URL. Generic OpenAPI schemas and the Responses API use different formats.

## Desktop quick start

From the cloned repository, install the two core dependencies and start the Tkinter app.

```powershell
python -m pip install -r requirements.txt
python desktop.py
```

1. Use **Browse** beside **Target folder** to choose an existing project. The folder stays visible with Connection settings collapsed. Choose a dedicated folder without secrets. Changing folders starts a separate chat on the next send.
2. For OpenRouter enter `https://openrouter.ai/api/v1/chat/completions`, your model ID (for example `deepseek/deepseek-v4.1-flash`) and your own bearer key. Leave custom headers as `{}` unless needed. Credentials are not saved by the settings panel.
3. Pick a permission profile. Start with **read-only** for inspection, **coding** for edits, **database** to add database tools, or **extended** to also enable independent reviews and optional MCP. Python execution has its own switch and approval. Read-only disables Python even with the switch checked.
4. Send a task with Ctrl+Enter. Try "Search for the functions that store notes and explain how requests reach them." Watch Activity for tool calls, approval decisions, tokens and costs. If a provider rejects stream options, disable Stream responses.
5. To try a working example, select the deepseek-demo folder. From the repository root run `python deepseek-demo/app.py` and open [the local notes app](http://127.0.0.1:8765). Submit a note, stop with Ctrl+C, then use the database profile and ask "Inspect notes.db and count the rows without returning their contents." Approve only the queries you intend to share.

## PowerShell quick start

Replace the example URL, model and existing project directory. Skip the API key for an unauthenticated local server.

```powershell
Set-Location .\assistant-harness
python -m pip install -r requirements.txt
$env:ASSISTANT_ENDPOINT = 'http://127.0.0.1:8000/v1/chat/completions'
$env:ASSISTANT_MODEL = 'your-model'
$env:ASSISTANT_API_KEY = Read-Host 'API key' -MaskInput
$env:ASSISTANT_HEADERS = '{"X-Project":"demo","X-Client":"terminal"}'
python harness.py --root 'D:\projects\example' -H 'X-Trace: enabled'
```

The masked input example uses PowerShell 7.1+. Try asking "List the project files and explain the entry point." Use /reset to clear local chat history or /quit to exit. For one task, append a quoted prompt.

```powershell
python harness.py --root 'D:\projects\example' --strict 'Review main.py for bugs'
```

--endpoint and --model override the environment. ASSISTANT_API_KEY sets Bearer authentication. ASSISTANT_HEADERS accepts a JSON object of strings and overrides defaults. Repeat -H for additional overrides. For API-key header authentication, omit ASSISTANT_API_KEY and provide the required header through ASSISTANT_HEADERS. Avoid command-line secrets. Use HTTPS for remote endpoints.

One requests.Session handles the conversation. Redirects, environment proxies and automatic netrc authentication are disabled. Connect and read timeouts are 10 and 120 seconds. Each prompt allows 12 rounds of tools plus a final answer.

## Folder access

- The model can list directories and read UTF-8 files inside --root without asking. Choose a narrow folder without secrets. Prompts, tool results including file contents, and conversation history go to the configured API.
- Creating, replacing and editing files requires confirmation after a diff. Missing parent directories are created with an approved write. Enter or EOF declines. --allow-writes skips review only inside the workspace.
- Outside paths require one-time approval before access. An outside write also requires diff approval. --strict denies outside requests outright.
- File tools reject symbolic links and Windows reparse points below the resolved root, hard-linked files, binary data containing NUL bytes and files over 128 KiB. Directory listings stop at 500 entries. There is no direct shell tool. Deleting one regular text file requires confirmation and bypasses the recycle bin but creates a local checkpoint for in-project files. Optional Python execution has broader access as described below.
- These checks operate in the Python process. Use a separate OS sandbox for hostile projects or concurrent processes that might swap paths during review. Review generated code before running it. Replaced files may lose original metadata.

## Tests

Run `python -m unittest -v` from this directory. Tests use temporary folders and a loopback HTTP server without provider credentials.

## Desktop and Python debugging

Run `python desktop.py` with a Tk-enabled Python installation. Enter the full Chat Completions URL and your provider's model ID. A GLM deployment must support OpenAI-style function tools. Connection fields load from the same environment variables as the CLI. Headers and bearer key are masked. Choose a project folder. Uncheck "Keep file tools inside project" to permit individual outside-path requests.

Enable "Allow reviewed Python runs" for the edit, run and fix workflow. In the CLI add --python. Each execution requires separate approval even with --allow-writes. Inspect the entire script and any imports before approving. The folder limit including --strict applies to file tools only. An approved script runs with your account privileges, can modify files and databases anywhere and can use the network. Use disposable copies or low-privilege database accounts. The assistant cannot enforce a read-only request on arbitrary Python code.

Try these prompts in sequence on a test copy of a SQLite database.

1. "Build inspect_db.py to open demo.db with SQLite mode=ro. List tables and column types only. Run it, fix errors and report what you found."
2. "Create a dry-run script that counts the affected records for my proposed change. Show the SQL and wait for me."
3. "Write a separate transaction script for the test copy. Check the expected row count, roll back on mismatch, and verify the change after commit."

Scripts run in the project directory with the selected interpreter (defaulting to the harness interpreter), user site packages disabled, a limited environment and no stdin. Install dependencies into the same virtual environment. The model receives the exit code and last 24,000 bytes of combined output. Avoid printing sensitive information. Stop and the 60-second timeout terminate the direct Python process only. Child processes can survive and committed changes remain. Stop waits for any active HTTP request to return. This workflow supports traceback-based debugging, not interactive breakpoints.

Run `python smoke_gui.py` to check Tk startup and a simulated chat turn on a desktop.



## YOLO and destructive actions

Select YOLO in the header or use --yolo on the command line. It defaults to off. It allows new .md, .txt and .rst documents up to 16 KiB inside the project and small additions to them via edit_file that preserve the matched text (512 characters maximum per replacement). Hidden paths, common environment folders and selected sensitive or configuration filenames are excluded. Reads and listings inside the workspace remain automatic. Each automatic change is logged.

Overwrites, removals of text, code edits and Python execution still require review in YOLO mode. The separate CLI flag --allow-writes is broader and cannot be combined with --yolo. Direct file deletions always require confirmation in every mode, one file at a time. No directory deletion tool is available. An approved Python script can itself delete files or modify databases without additional prompts. Review scripts and imports before running them.

## Pictures

Install the updated requirements, then use + Picture to select up to four still PNG, JPEG or WebP files per message, including files you explicitly select outside the project. Click a thumbnail to remove it before sending. The input limit is 12 MiB and 24 megapixels per image. Pictures are re-encoded locally with a maximum dimension of 2048 pixels. Send uploads the selected images to the configured endpoint as inline data URLs. They remain in the chat context for subsequent requests until New chat. Clearing local history cannot remove provider copies. Use a model and endpoint that accept both image inputs and function tools.

## Editing the connection

Both clients use llm_connection.py. Edit create_session for session defaults and authentication, parse_headers for header overrides, and complete for the request body, HTTP options or provider response format.

In the desktop app, expand Connection settings to edit the full endpoint, model ID, bearer key, custom JSON headers and connect/read timeouts. Show headers reveals the JSON locally. Changes take effect on the next send. Timeout changes preserve the conversation. Changing the endpoint, credentials, folder or tool permissions starts a new conversation. Settings live in memory for this launch. Use the environment variables above for startup defaults.

## Activity panel

Click Activity in the top bar to show or hide the timeline beside the chat. It continues collecting events while hidden. Clear removes the displayed history. New chat also clears the timeline. Events stay in memory and the oldest entries roll off as the panel fills.

The timeline shows request model and message/tool counts, HTTP status, elapsed time, per-response token counts when available, tool arguments and results, approvals, denials and errors. Tool timing includes time spent awaiting approval. Each preview is limited to 3,000 characters. The panel displays provider summaries from reasoning_summary or reasoning_details entries of type reasoning.summary when supplied. It does not request additional reasoning or display raw reasoning fields.

HTTP headers, request URLs, prompts and attachment payloads are excluded from API event details. Activity previews mask configured keys and header values plus common credential patterns. Redaction is best effort. File excerpts, database results, paths, model summaries and program output may contain private information. Check before sharing screenshots. The separate approval dialog shows the proposed operation for review.

## Context size and memory

In Connection settings, set Context tokens to Auto or enter your deployed model's context window (2048 to 10000000). Changes apply on the next send or manual compaction. Auto checks the exact model ID in the public OpenRouter catalog once per chat when using https://openrouter.ai/api/v1/chat/completions. The catalog request uses a separate session without your key, headers or conversation. Other endpoints and failed lookups use a 32,768-token fallback. Set a manual limit when the server offers a smaller window. Changing just the model keeps the chat. Set the window back to Auto when switching from a manual override.

The bar above the composer estimates the next request, including tools and chat history. It counts approximately one token per three bytes of serialized text, plus framing and 2,048 tokens per image. Larger provider-reported prompt counts increase the estimate for later requests. Actual tokenizer, image and output costs vary. The meter excludes unsent drafts. View memory shows retained excerpts and the last reported input count. Activity shows compaction events.

Before every request, including tool follow-ups, the assistant checks the estimated share of the model window.

- At 60% it replaces older successful reads of the same file with a pointer to the newer read.
- At 75% it condenses older exchanges into local text excerpts, including the original task, user requests, decisions, file actions and errors. It tries to keep the two latest turns and shortens large tool results if needed.
- At 85% it prioritizes the active turn and newest tool batch. It may reduce older tool calls to notes. The latest user message stays intact.
- At 95% it performs a final reduction and blocks requests still estimated to leave less than 5% for a response. The provider can still reject an estimate. A recognized context overflow triggers one retry with forced compaction. Failed chat turns revert conversation state. Completed file changes and database operations remain.

Compact now runs the aggressive local pass without a model call. It can leave a short chat unchanged. Summaries use selected excerpts and can omit important details. Old images and full file reads can leave the model context even while the visible chat still shows the conversation. Reattach images or ask for a fresh read if needed. Review the memory before relying on it for important changes. New chat clears the active memory. Opt-in session saves retain a copy on disk.

CLI equivalents include --context 65536 or --context auto, the ASSISTANT_CONTEXT environment variable, and interactive commands /context, /memory, /compact and /reset.

## Project tools and recovery

- Project tools opens a UTF-8 text editor, Git views (status, diffs, staged changes, branches and recent commits), Python executable selection, chat recovery and single-file undo. Git requires a trusted repository root and Git on PATH. Git views do not stage, commit or push.
- Select **Save chats locally** to save the model context after successful turns. Resume saved chat lists local snapshots by time and model for the selected project. This restores the retained context including any compacted memory. It does not restore the entire activity log. Verify the selected endpoint before sending a restored chat.
- The desktop and CLI automatically checkpoint in-project text edits and deletes through file tools, including editor saves. Undo asks first and refuses to overwrite a subsequent external change. Changes from Python, Git, MCP, database operations and outside-folder actions are not checkpointed.
- Checkpoints and opt-in chats are unencrypted SQLite files in `~/.python-assistant`, keyed by the absolute project directory. They can contain private file contents, prompt text and attached images. Restrict access to that folder. New chat does not erase stored records. Project instructions from the first 6,000 characters of a root AGENTS.md are included in model requests.
- CLI flags include `--profile database`, `--stream`, `--interpreter PATH`, `--persist`, and `--resume latest` or a project session ID. Use `/sessions` and `/undo` during chat.
- The transport retries connection failures and HTTP 429/502/503/504 up to twice before a stream starts. Interrupted streams are discarded. An ambiguous network failure may still incur charges. Activity cost totals sum reported usage.cost values only. Check the provider account for complete billing.

## Optional capabilities

Core search is literal, case-insensitive and bounded to 2,000 files and 60 matches. It skips hidden files and common build, dependency and credential paths. Ordinary file reads can still access files skipped by search.

| Capability | Configuration |
| --- | --- |
| SQLite | Database or extended profile. A blank query lists schema. Single read-only SELECT queries return up to 50 rows and 32 columns. Check the query and use a copy of sensitive data. |
| PostgreSQL catalog | Install `psycopg[binary]` and set ASSISTANT_POSTGRES_DSN for a least-privileged account. |
| SQL Server catalog | Install `pyodbc` and an ODBC driver. Set ASSISTANT_SQLSERVER_DSN. Both server tools use fixed column metadata queries only. |
| Semantic search | Install `sentence-transformers` and point ASSISTANT_EMBED_MODEL at a trusted local model directory or cached model ID. Embeddings for up to 500 chunks are cached in memory. |
| MCP | Install `mcp>=1.9,<2`, set ASSISTANT_MCP_URL to a trusted HTTPS or loopback Streamable HTTP server and choose extended. Empty tool name lists tools. Review each invocation. The server may perform actions beyond the project. |
| Parallel reviews | Extended profile. After approval two independent model calls review supplied text concurrently with no tools or shared chat history. These requests may incur extra charges. |

## Verification and troubleshooting

Run `python -m unittest -b` and `python smoke_gui.py`. The GUI check requires a graphical desktop. No provider credentials are needed. To verify the included DeepSeek-generated app over loopback, run `python verify_demo.py` with a fresh demo directory. It creates two synthetic notes and verifies JSON, HTML escaping, quoted text, Unicode, literal backslashes, real line breaks and SQLite integrity. It refuses to overwrite unrelated existing notes. The app is a local demo without authentication or production hardening.

The optional live generation script `live_demo.py` requires a separate clean working copy without an existing deepseek-demo directory and a path to a key file with one OpenRouter key. It uses paid requests. Inspect generated code before executing it. Run verification before using the script's --inspect mode, which sends the demo schema and row data to OpenRouter. Never use that test with private data.

If tool calls fail, check Activity for the failing arguments and provider status. Check the full endpoint URL, model tool support, account credits and custom header JSON. For Windows paths use relative names with forward slashes. A stopped tool or connection cannot roll back committed changes.

## License

This project is available under the [MIT License](LICENSE).
