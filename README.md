# Agent Control Center

A web GUI for creating, changing, monitoring and deleting AI agents without writing code.
Each agent is a real OS process running REM AI (`remai`) in a tool-calling loop; the GUI starts, stops,
restarts and watches those processes.

## Run it on Windows

Needs Windows 10 or 11 and [Python 3.10+](https://www.python.org/downloads/) (tick
**"Add python.exe to PATH"** during setup). The start scripts create a `.venv` folder and install
the dependencies the first time.

**1. Put your settings in `.env`.** All settings live in one file, `.env`, in the project folder.
Copy the template and open it in Notepad:

```powershell
copy .env.example .env
```
```powershell
notepad .env
```

Fill in `REMAI_API_KEY=remai_sk_...` (create the key under **AI Keys** in the REM AI console) and save.
If you skip this, the start script creates `.env` for you on first run.

**2. Start it.** In PowerShell:

```powershell
.\start.ps1
```

or in Command Prompt: `start.bat`

In PowerShell, always put `.\` in front of a script name (`.\start.ps1` or `.\start.bat`):
PowerShell doesn't run scripts from the current folder by name alone.

**Check Python first.** Run `py --version` or `python --version`; you need 3.10 or newer. If you get
"Python was not found" or the Microsoft Store opens, install it with
`winget install -e --id Python.Python.3.12` (or from python.org, ticking "Add python.exe to PATH"),
then open a **new** terminal. The start scripts list what they found if Python is missing.

Then open http://127.0.0.1:8000 in your browser. Press **Ctrl+C** in the window to stop the server
(running agents stop with it and start again next time).

Try it offline first (fake model, no API calls): set `ACC_MOCK=1` in `.env`, then start it the same way.

If PowerShell says running scripts is disabled, either use `start.bat`, or run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Settings: every option is listed, with explanations, in `.env.example`. Set them in `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `REMAI_API_KEY` | — | Your REM AI key (`remai_sk_...`) |
| `REMAI_BASE_URL` | `https://ai.remplatforms.com/v1` | REM AI endpoint |
| `REMAI_ORG` | — | Optional `X-REM-Org` header (must match the key's organisation) |
| `ACC_HOST` / `ACC_PORT` | `127.0.0.1` / `8000` | Where the GUI listens |
| `ACC_DATA_DIR` | `.\data` | Database, agent workspaces, process logs |
| `ACC_MOCK=1` | off | Fake model, no API calls |
| `ACC_ALLOW_PRIVATE_URLS=1` | off | Let agents' web/HTTP tools reach localhost and private networks |
| `BRAVE_API_KEY` | — | Optional: use Brave Search for the *Web search* tool (more reliable than the DuckDuckGo default; free tier at brave.com/search/api) |
| `ACC_SMTP_HOST` / `ACC_SMTP_PORT` | — / `587` | SMTP server for the *Send email* tool (port 465 = SSL, otherwise STARTTLS) |
| `ACC_SMTP_USER` / `ACC_SMTP_PASSWORD` | — | SMTP login (for Gmail: your address and an app password) |
| `ACC_SMTP_FROM` | `ACC_SMTP_USER` | Sender address |
| `ACC_EMAIL_DEFAULT_TO` | `ACC_SMTP_FROM`, else `ACC_SMTP_USER` | Your own address: where an agent sends when you say "email me" |
| `ACC_EMAIL_ALLOWED_TO` | anyone | Comma-separated recipients the agents may email; `@yourcompany.com` allows a whole domain |

Restart the control center after changing `.env`. Notes:

- `.env` is in `.gitignore`, so your keys are never committed. Don't share the file.
- A value in `.env` wins over the same variable set in Windows (`setx`) or in the terminal. Leave a
  line empty (`NAME=`) to use the Windows or terminal value, or the default.
- The server prints a note at startup when `.env` overrides a different value set elsewhere.

## What you can do from the GUI

| Action | How |
|---|---|
| See everything at once | **Dashboard**: totals, a card per agent with quick Start/Stop/Chat/Run, and live activity across all agents |
| Create an agent | **+ New agent**, pick a template or start blank, write its instructions, tick tools, **Create** |
| Choose how it runs | *Chat / on demand* (waits for messages), *Scheduled* (every N minutes/hours/days, or **daily at set times** such as `08:00, 18:30`), *One-off* (runs a task once, then stops) |
| Give it tools | Tick boxes; see the tool list below |
| Connect it to your systems | **Custom tools (webhooks)**: a name, a URL, a method and parameters. The agent calls your URL with the parameters it fills in (JSON body for POST/PUT, query string for GET) |
| Build a team | Give one agent the *Talk to other agents* tool (or use the **Team lead** template): it delegates work to your other agents and combines their answers |
| Change its behaviour | **Configure** tab → Save. A new config version is stored and the running agent restarts with it |
| Start / stop / restart | Buttons in the agent header or on its dashboard card; **Start all** / **Stop all** on the dashboard |
| Run its task immediately | **⚡ Run task now** |
| Talk to it | **Chat** tab (Enter sends; optional chat memory, **Clear chat memory** resets it) |
| Watch what it does | **Live activity**: replies, every tool call and result, token usage, errors, crashes |
| Review past work | **Runs**: every task run and chat reply with status, duration, model calls, tool calls and tokens; click one to see its steps |
| See its files and memory | **Files & memory**: view/delete files it wrote, see/forget facts it remembered |
| Copy or share it | **Duplicate**, or **Export** to a `.agent.json` file and **Import** it on another PC (webhook secrets are blanked on export) |
| Debug a crash | **Process log** tab (raw output of the agent's process) |
| Delete it | **Delete**: stops the process and removes its history, memory and files |

### Built-in tools

| Tool | What the agent can do | Notes |
|---|---|---|
| Web search | Search the internet, get titles/links/snippets | DuckDuckGo by default; set `BRAVE_API_KEY` for Brave Search. DuckDuckGo sometimes blocks VPNs and servers |
| Read web pages | Download a page or RSS/JSON feed as readable text | Public addresses only |
| Wikipedia | Look up articles and summaries in any language | |
| Weather | Current weather and 3-day forecast for any city | Open-Meteo, no key needed |
| HTTP requests / APIs | Call public APIs with GET/POST/PUT/DELETE | Public addresses only |
| Workspace files | List, read, write, append and delete files in its own folder | Can't leave `data\workspaces\<id>` |
| Long-term memory | `remember` / `recall` / `forget` facts across runs and restarts | Shown on the Files & memory tab |
| Calculator | Exact arithmetic, `sqrt`, `round`, `mean`, … | Safe evaluator, no code execution |
| Current time | Today's date and time | |
| Run Python code ⚠ | Write and run Python scripts in its folder (2-minute limit) | **Real code on your PC, not a sandbox.** Secrets in environment variables are hidden from it |
| Send email ⚠ | Send plain-text email | Needs the `ACC_SMTP_*` settings; limit recipients with `ACC_EMAIL_ALLOWED_TO` |
| Talk to other agents | `list_agents`, `ask_agent`: delegate to another agent and wait for its reply | Starts the other agent if it's stopped |

### Templates

Personal assistant · Web researcher · Customer support bot · Content writer · Python coder ·
News monitor (every 6 h) · Morning briefing (daily 08:00) · Website uptime watcher (every 15 min) ·
Page change tracker (hourly) · Data analyst (one-off) · Research report (one-off) · Team lead (delegates).
Each is just a starting configuration: change anything before creating it.

## How it works

```
browser GUI  ──REST──►  server.py (FastAPI)
                          ├─ Supervisor: one worker.py process per agent
                          │   start / stop / restart (run token, then kill tree),
                          │   crash detection, auto-restart with backoff (2s … 60s)
                          └─ SQLite (data/control.db): agents, events, inbox, memory
worker.py <agent_id>  ──►  REM AI /v1/chat/completions (OpenAI format, tool calling)
                          writes every step to the events table → GUI polls it
```

- **Stopping:** every launch gets a run token. Stop withdraws it (restart replaces it) and the agent exits
  by itself within about a second. If it is stuck waiting on a slow reply, its whole process tree is
  force-killed after 6 seconds. (On Windows the `.venv` Python is a launcher with the real Python as
  a child, so the whole tree has to go.)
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
`POST /api/agents/{id}/start|stop|restart|run|clear-memory|duplicate`, `GET /api/agents/{id}/export`,
`POST /api/agents/import`, `POST /api/agents/start-all|stop-all`, `GET /api/agents/{id}/runs`,
`GET /api/runs/{run_id}/events`, `GET/DELETE /api/agents/{id}/memory`, `GET /api/activity`, `GET /api/summary`,
`GET/POST /api/agents/{id}/messages`, `GET /api/agents/{id}/events?after=<id>`,
`GET /api/agents/{id}/files`, `GET /api/agents/{id}/log`. Interactive docs: `/docs`.

## Documentation

The full illustrated guide (architecture, flowcharts, screenshots, every setting, tool and API) is in
[docs/Agent-Control-Center-Documentation.pdf](docs/Agent-Control-Center-Documentation.pdf).

## Demo

See [DEMO.md](DEMO.md) for a step-by-step demonstration script (about 20 minutes).

## Security notes

- The server has **no login**. It listens on 127.0.0.1 by default; put it behind authentication
  before exposing it on a network.
- **Run Python code** runs real code on your PC with your user's permissions. Only enable it for
  agents you trust, with instructions you wrote. **Send email** sends from your account: set
  `ACC_EMAIL_ALLOWED_TO` to limit who agents can write to.
- The *Read web pages* and *HTTP requests* tools can only reach public addresses (they refuse
  localhost and private networks, so an agent can't call this control center's own API).
  Custom webhook tools are set by you and are not restricted.
- Webhook headers (e.g. API tokens) are stored in plain text in the SQLite database.
