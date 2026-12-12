# Agent Control Center

A web GUI for creating, changing, monitoring and deleting AI agents without writing code.
Each agent is a real OS process running REM AI (`remai`) in a tool-calling loop; the GUI starts, stops,
restarts and watches those processes.

## Run it on Windows

Needs Windows 10 or 11 and [Python 3.10+](https://www.python.org/downloads/) (tick
**"Add python.exe to PATH"** during setup). The start scripts create a `.venv` folder and install
the dependencies the first time.

**Command Prompt**

```bat
cd C:\path\to\agent-creator
set REMAI_API_KEY=remai_sk_...
start.bat
```

**PowerShell**

```powershell
cd C:\path\to\agent-creator
$env:REMAI_API_KEY = "remai_sk_..."
.\start.ps1
```

In PowerShell, always put `.\` in front of a script name (`.\start.ps1` or `.\start.bat`):
PowerShell doesn't run scripts from the current folder by name alone.

**Check Python first.** Run `py --version` or `python --version`; you need 3.10 or newer. If you get
"Python was not found" or the Microsoft Store opens, install it with
`winget install -e --id Python.Python.3.12` (or from python.org, ticking "Add python.exe to PATH"),
then open a **new** terminal. The start scripts list what they found if Python is missing.

Then open http://127.0.0.1:8000 in your browser. Press **Ctrl+C** in the window to stop the server
(running agents stop with it and start again next time).

Create the key under **AI Keys** in the REM AI console. To keep it set for every new window, run
`setx REMAI_API_KEY "remai_sk_..."` once and open a new window.

Try it offline first (fake model, no API calls): `set ACC_MOCK=1` (PowerShell: `$env:ACC_MOCK = "1"`),
then start it the same way.

If PowerShell says running scripts is disabled, either use `start.bat`, or run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `REMAI_API_KEY` | — | Your REM AI key (`remai_sk_...`) |
| `REMAI_BASE_URL` | `https://ai.remplatforms.com/v1` | REM AI endpoint |
| `REMAI_ORG` | — | Optional `X-REM-Org` header (must match the key's organisation) |
| `ACC_HOST` / `ACC_PORT` | `127.0.0.1` / `8000` | Where the GUI listens |
| `ACC_DATA_DIR` | `.\data` | Database, agent workspaces, process logs |
| `ACC_MOCK=1` | off | Fake model, no API calls |
| `ACC_ALLOW_PRIVATE_URLS=1` | off | Let agents' web/HTTP tools reach localhost and private networks |

## What you can do from the GUI

| Action | How |
|---|---|
| Create an agent | **+ New agent**, pick a template or start blank, write its instructions, tick tools, **Create** |
| Choose how it runs | *Chat / on demand* (waits for messages), *Scheduled* (repeats a task every N minutes/hours/days), *One-off* (runs a task once, then stops) |
| Give it tools | Read web pages / RSS feeds, HTTP requests to public APIs, workspace files, current time |
| Connect it to your systems | **Custom tools (webhooks)**: a name, a URL, a method and parameters. The agent calls your URL with the parameters it fills in (JSON body for POST/PUT, query string for GET) |
| Change its behaviour | **Configure** tab → Save. A new config version is stored and the running agent restarts with it |
| Start / stop / restart | Buttons in the agent header |
| Run its task immediately | **⚡ Run task now** |
| Talk to it | **Chat** tab (with optional memory; **Clear memory** resets it) |
| Watch what it does | **Live activity**: thinking summaries, tool calls and results, replies, token usage, errors, crashes |
| Check its health | **Overview**: status, PID, heartbeat, runs, tokens, auto-restarts, last error |
| See files it wrote | **Files** tab |
| Debug a crash | **Process log** tab (raw stdout/stderr of the process) |
| Delete it | **Delete**: stops the process and removes its history, memory and files |

## How it works

```
browser GUI  ──REST──►  server.py (FastAPI)
                          ├─ Supervisor: one worker.py process per agent
                          │   start / stop (Ctrl+Break, then kill) / restart,
                          │   crash detection, auto-restart with backoff (2s … 60s)
                          └─ SQLite (data/control.db): agents, events, inbox, memory
worker.py <agent_id>  ──►  REM AI /v1/chat/completions (OpenAI format, tool calling)
                          writes every step to the events table → GUI polls it
```

- Agents marked as running are relaunched when the server restarts. Agent processes run without
  console windows; if the server is closed abruptly they notice and exit on their own.
- Messages queued while an agent is stopped are processed when it starts.
- Each agent has its own workspace folder (`data\workspaces\<id>`); file tools cannot leave it.
- REM AI speaks the OpenAI API, so the worker uses the `openai` Python package with REM AI's base URL.
  The model list in the form comes from `GET /v1/models` (normally just `remai`).
- Each request sets `user` to the agent's id, so REM AI usage can be broken down per agent.
- 429 rate limits are retried with backoff by the client. 401 (bad key), 402 (out of REM Credits)
  and 404 (model not allowed) are shown in the activity feed and on the agent's overview.

## API

Everything the GUI does is also a REST call, for scripting:
`GET/POST /api/agents`, `GET/PUT/DELETE /api/agents/{id}`,
`POST /api/agents/{id}/start|stop|restart|run|clear-memory`,
`GET/POST /api/agents/{id}/messages`, `GET /api/agents/{id}/events?after=<id>`,
`GET /api/agents/{id}/files`, `GET /api/agents/{id}/log`. Interactive docs: `/docs`.

## Security notes

- The server has **no login**. It listens on 127.0.0.1 by default; put it behind authentication
  before exposing it on a network.
- The *Read web pages* and *HTTP requests* tools can only reach public addresses (they refuse
  localhost and private networks, so an agent can't call this control center's own API).
  Custom webhook tools are set by you and are not restricted.
- Webhook headers (e.g. API tokens) are stored in plain text in the SQLite database.
