"""Agent Control Center: web GUI + REST API + process supervisor.

Run:  python server.py            (then open http://127.0.0.1:8000)
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import db
import platform_utils as plat

ROOT = Path(__file__).parent
WORKER = ROOT / "worker.py"

REMAI_BASE_URL = os.environ.get("REMAI_BASE_URL", "https://ai.remplatforms.com/v1")
DEFAULT_MODELS = [{"id": "remai", "label": "remai (default REM AI model)"}]
TOOLS = [
    {"key": "fetch_url", "label": "Read web pages", "desc": "Download a public page or RSS/JSON feed as text"},
    {"key": "http_request", "label": "HTTP requests", "desc": "Call public APIs (GET/POST) from this server"},
    {"key": "files", "label": "Workspace files", "desc": "Read/write files in the agent's own folder on this server"},
    {"key": "current_time", "label": "Current time", "desc": "Know today's date and time"},
]
BUILTIN_TOOL_NAMES = {"current_time", "fetch_url", "list_files", "read_file", "write_file", "http_request"}
TEMPLATES = [
    {
        "key": "blank", "label": "Blank agent",
        "config": {"name": "", "mode": "on_demand", "tools": ["current_time"], "system_prompt": "", "task": ""},
    },
    {
        "key": "research", "label": "Research assistant (chat)",
        "config": {
            "name": "Research Assistant", "mode": "on_demand", "temperature": 0.3,
            "tools": ["fetch_url", "current_time", "files"],
            "description": "Answers questions, reads the web pages you give it, and saves notes.",
            "system_prompt": "You are a careful research assistant. When the user gives you URLs, read them with "
                             "fetch_url and cite them. Save useful notes to notes.md in your workspace.",
            "task": "",
        },
    },
    {
        "key": "monitor", "label": "News monitor (scheduled)",
        "config": {
            "name": "News Monitor", "mode": "scheduled", "interval_seconds": 21600, "temperature": 0.2,
            "tools": ["fetch_url", "current_time", "files"],
            "description": "Reads a news feed every 6 hours and keeps a digest.",
            "system_prompt": "You monitor news. Be brief and factual. Never repeat items already in digest.md.",
            "task": "Read digest.md (it may not exist yet). Fetch "
                    "https://news.google.com/rss/search?q=artificial+intelligence+regulation&hl=en-IN "
                    "and append only new items (date, headline, one-line summary, URL) to digest.md.",
        },
    },
    {
        "key": "analyst", "label": "Data analyst (one-off)",
        "config": {
            "name": "Data Analyst", "mode": "once", "temperature": 0.2, "max_tokens": 8000,
            "tools": ["fetch_url", "files"],
            "description": "Runs one analysis job and writes a report.",
            "system_prompt": "You are a data analyst. Work carefully through the numbers and write a clear "
                             "markdown report to report.md in your workspace.",
            "task": "Download https://raw.githubusercontent.com/mwaskom/seaborn-data/master/tips.csv, "
                    "summarise tipping behaviour by day and party size, and write report.md.",
        },
    },
]


def available_models() -> list[dict]:
    """Ask REM AI which models this key may call (remai, plus any premium models)."""
    if os.environ.get("ACC_MOCK") == "1" or not os.environ.get("REMAI_API_KEY"):
        return DEFAULT_MODELS
    try:
        from openai import OpenAI
        client = OpenAI(base_url=REMAI_BASE_URL, api_key=os.environ["REMAI_API_KEY"], timeout=15, max_retries=1)
        ids = [m.id for m in client.models.list().data]
        return [{"id": i, "label": "remai (default REM AI model)" if i == "remai" else i} for i in ids] or DEFAULT_MODELS
    except Exception:
        return DEFAULT_MODELS


# --------------------------------------------------------------------------- models

class Param(BaseModel):
    name: str
    type: str = "string"
    description: str = ""
    required: bool = False


class CustomTool(BaseModel):
    name: str
    description: str = ""
    url: str
    method: str = "POST"
    headers: str = ""
    params: list[Param] = []

    @field_validator("name")
    @classmethod
    def valid_name(cls, v):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", v):
            raise ValueError("Tool names may only use letters, digits, _ and - (max 64)")
        return v


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    model: str = Field("remai", min_length=1)
    temperature: float = Field(0.7, ge=0, le=2)
    max_tokens: int = Field(4096, ge=16, le=64000)
    system_prompt: str = ""
    mode: str = "on_demand"
    task: str = ""
    interval_seconds: int = Field(3600, ge=10)
    max_steps: int = Field(15, ge=1, le=100)
    tools: list[str] = []
    custom_tools: list[CustomTool] = []
    auto_restart: bool = True
    memory: bool = True

    @field_validator("mode")
    @classmethod
    def valid_mode(cls, v):
        if v not in ("on_demand", "scheduled", "once"):
            raise ValueError("mode must be on_demand, scheduled or once")
        return v


class CreateIn(AgentIn):
    start: bool = True


class UpdateIn(AgentIn):
    restart: bool = True


class MessageIn(BaseModel):
    content: str = Field(min_length=1)


# --------------------------------------------------------------------------- supervisor

class Supervisor:
    """Starts, stops and watches one worker process per agent."""

    def __init__(self):
        self.procs: dict[str, subprocess.Popen] = {}
        self.backoff: dict[str, tuple[int, float]] = {}  # agent -> (failures, retry_at)
        self.lock = threading.RLock()

    def alive(self, agent_id) -> bool:
        p = self.procs.get(agent_id)
        return p is not None and p.poll() is None

    def start(self, agent_id):
        with self.lock:
            if self.alive(agent_id):
                return
            conn = db.connect()
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"                   # UTF-8 everywhere, also on Windows
            env["PYTHONUNBUFFERED"] = "1"             # live process log
            env["ACC_PARENT_PID"] = str(os.getpid())  # worker exits if this server dies
            with open(db.LOGS / f"{agent_id}.log", "a", encoding="utf-8") as log:
                log.write(f"\n===== start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
                log.flush()
                p = subprocess.Popen([sys.executable, str(WORKER), agent_id], cwd=ROOT, env=env,
                                     stdout=log, stderr=subprocess.STDOUT, **plat.popen_kwargs())
            self.procs[agent_id] = p
            db.update_agent(conn, agent_id, status="starting", pid=p.pid, desired_state="running")

    def stop(self, agent_id, mark=True):
        with self.lock:
            p = self.procs.pop(agent_id, None)
            if p and p.poll() is None:
                try:
                    plat.request_stop(p)
                except OSError:
                    pass
                try:
                    p.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            self.backoff.pop(agent_id, None)
            if mark:
                db.update_agent(db.connect(), agent_id, status="stopped", pid=None, desired_state="stopped")

    def restart(self, agent_id):
        self.stop(agent_id, mark=False)
        self.start(agent_id)

    def watch(self):
        """Background loop: notices crashes, applies auto-restart with backoff."""
        while True:
            try:
                self._tick()
            except Exception as e:  # keep the supervisor alive no matter what
                print("supervisor error:", e, file=sys.stderr)
            time.sleep(2)

    def _tick(self):
        conn = db.connect()
        for a in conn.execute("SELECT id, desired_state, auto_restart, status FROM agents").fetchall():
            aid = a["id"]
            with self.lock:
                p = self.procs.get(aid)
                if p is not None and p.poll() is not None:  # process ended
                    code = p.returncode
                    self.procs.pop(aid, None)
                    fresh = db.get_agent(conn, aid)
                    if fresh["desired_state"] == "running" and code != 0:
                        fails = self.backoff.get(aid, (0, 0))[0] + 1
                        db.add_event(conn, aid, "crash", f"Agent process exited with code {code}")
                        if fresh["auto_restart"]:
                            delay = min(60, 2 ** fails)
                            self.backoff[aid] = (fails, time.time() + delay)
                            db.update_agent(conn, aid, status="crashed", pid=None,
                                            last_error=f"Process exited with code {code}; restarting in {delay}s")
                        else:
                            db.update_agent(conn, aid, status="crashed", pid=None, desired_state="stopped",
                                            last_error=f"Process exited with code {code}")
                    elif fresh["desired_state"] == "running":
                        # clean exit while it should run (should not normally happen): restart
                        self.backoff[aid] = (0, time.time() + 2)
                    continue
                if a["desired_state"] == "running" and not self.alive(aid):
                    fails, retry_at = self.backoff.get(aid, (0, 0))
                    if time.time() >= retry_at:
                        if fails:
                            conn.execute("UPDATE agents SET restarts=restarts+1 WHERE id=?", (aid,))
                            db.add_event(conn, aid, "status", f"Auto-restarting (attempt {fails})")
                        self.start(aid)
                # a process that has stayed up for 2 minutes resets the backoff counter
                if self.alive(aid) and aid in self.backoff and time.time() - self.backoff[aid][1] > 120:
                    self.backoff.pop(aid, None)

    def recover(self):
        """On server start: clear stale state from a previous run; the watcher relaunches running agents."""
        conn = db.connect()
        leftovers = []
        for a in conn.execute("SELECT id, pid FROM agents WHERE pid IS NOT NULL").fetchall():
            pid = a["pid"]
            if plat.pid_alive(pid):
                ours = plat.is_our_worker(pid, a["id"])
                if ours:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
                elif ours is None:
                    # Can't confirm it's ours (Windows/macOS), so don't kill it. Workers from a
                    # previous server exit by themselves once they notice that server is gone.
                    leftovers.append(pid)
            db.update_agent(conn, a["id"], pid=None, status="stopped")
        deadline = time.time() + 6
        while leftovers and time.time() < deadline:
            leftovers = [p for p in leftovers if plat.pid_alive(p)]
            time.sleep(0.5)

    def shutdown(self):
        for aid in list(self.procs):
            self.stop(aid, mark=False)


sup = Supervisor()


@asynccontextmanager
async def lifespan(_app):
    db.init()
    sup.recover()
    threading.Thread(target=sup.watch, daemon=True).start()
    yield
    sup.shutdown()


app = FastAPI(title="Agent Control Center", lifespan=lifespan)


# --------------------------------------------------------------------------- API

def must_get(conn, agent_id):
    a = db.get_agent(conn, agent_id)
    if not a:
        raise HTTPException(404, "Agent not found")
    return a


def validate_tools(body: AgentIn):
    known = {t["key"] for t in TOOLS}
    bad = [t for t in body.tools if t not in known]
    if bad:
        raise HTTPException(400, f"Unknown tools: {bad}")
    reserved = BUILTIN_TOOL_NAMES
    names = [t.name for t in body.custom_tools]
    if len(set(names)) != len(names) or reserved & set(names):
        raise HTTPException(400, "Custom tool names must be unique and must not reuse built-in tool names")
    if body.mode != "on_demand" and not body.task.strip():
        raise HTTPException(400, "Scheduled and one-off agents need a task")


def agent_fields(body: AgentIn) -> dict:
    d = body.model_dump(exclude={"start", "restart"})
    d["custom_tools"] = json.dumps(d["custom_tools"])
    d["tools"] = json.dumps(d["tools"])
    d["auto_restart"] = int(d["auto_restart"])
    d["memory"] = int(d["memory"])
    return d


def credentials_status() -> dict:
    if os.environ.get("ACC_MOCK") == "1":
        return {"ok": True, "mode": "mock", "detail": "Mock mode: agents use a fake model (no API calls)."}
    if os.environ.get("REMAI_API_KEY"):
        org = os.environ.get("REMAI_ORG")
        return {"ok": True, "mode": "env",
                "detail": f"Using REM AI at {REMAI_BASE_URL}" + (f" (organisation {org})" if org else "") + "."}
    return {"ok": False, "mode": "none",
            "detail": "No REM AI key found. Create one under AI Keys in the REM AI console, set REMAI_API_KEY, "
                      "then restart the server (or set ACC_MOCK=1 to try the GUI offline)."}


@app.get("/api/meta")
def meta():
    return {"models": available_models(), "tools": TOOLS, "templates": TEMPLATES, "credentials": credentials_status()}


@app.get("/api/agents")
def list_agents():
    conn = db.connect()
    rows = conn.execute("SELECT * FROM agents ORDER BY created_at").fetchall()
    out = []
    for r in rows:
        a = db.row_to_agent(r)
        a["pending"] = conn.execute("SELECT COUNT(*) FROM inbox WHERE agent_id=? AND status IN ('pending','processing')",
                                    (a["id"],)).fetchone()[0]
        out.append(a)
    return out


@app.post("/api/agents", status_code=201)
def create_agent(body: CreateIn):
    validate_tools(body)
    conn = db.connect()
    aid = "agt_" + uuid.uuid4().hex[:10]
    f = agent_fields(body)
    now = time.time()
    f.update(id=aid, created_at=now, updated_at=now, status="stopped", desired_state="stopped")
    conn.execute(f"INSERT INTO agents({','.join(f)}) VALUES ({','.join('?' * len(f))})", tuple(f.values()))
    db.add_event(conn, aid, "config", f"Agent created (v1, model {body.model})")
    if body.start:
        sup.start(aid)
    return db.get_agent(conn, aid)


@app.get("/api/agents/{agent_id}")
def get_agent(agent_id: str):
    return must_get(db.connect(), agent_id)


@app.put("/api/agents/{agent_id}")
def update_agent(agent_id: str, body: UpdateIn):
    validate_tools(body)
    conn = db.connect()
    old = must_get(conn, agent_id)
    f = agent_fields(body)
    new = body.model_dump(exclude={"restart"})
    changed = [k for k, v in new.items() if json.dumps(old.get(k), sort_keys=True) != json.dumps(v, sort_keys=True)]
    db.update_agent(conn, agent_id, **f, version=old["version"] + 1, updated_at=time.time())
    db.add_event(conn, agent_id, "config", f"Configuration updated to v{old['version'] + 1}"
                 + (f" (changed: {', '.join(changed)})" if changed else ""))
    if body.restart and (sup.alive(agent_id) or old["desired_state"] == "running"):
        sup.restart(agent_id)
        db.add_event(conn, agent_id, "status", "Restarting to apply the new configuration")
    return db.get_agent(conn, agent_id)


@app.delete("/api/agents/{agent_id}")
def delete_agent(agent_id: str, keep_files: bool = False):
    conn = db.connect()
    must_get(conn, agent_id)
    sup.stop(agent_id, mark=False)
    for table in ("events", "inbox", "memory", "agents"):
        conn.execute(f"DELETE FROM {table} WHERE {'id' if table == 'agents' else 'agent_id'}=?", (agent_id,))
    if not keep_files:
        shutil.rmtree(db.WORKSPACES / agent_id, ignore_errors=True)
        (db.LOGS / f"{agent_id}.log").unlink(missing_ok=True)
    return {"deleted": agent_id}


@app.post("/api/agents/{agent_id}/start")
def start_agent(agent_id: str):
    conn = db.connect()
    must_get(conn, agent_id)
    db.update_agent(conn, agent_id, desired_state="running")
    sup.start(agent_id)
    return db.get_agent(conn, agent_id)


@app.post("/api/agents/{agent_id}/stop")
def stop_agent(agent_id: str):
    conn = db.connect()
    must_get(conn, agent_id)
    sup.stop(agent_id)
    db.add_event(conn, agent_id, "status", "Stopped from the control center")
    return db.get_agent(conn, agent_id)


@app.post("/api/agents/{agent_id}/restart")
def restart_agent(agent_id: str):
    conn = db.connect()
    must_get(conn, agent_id)
    db.update_agent(conn, agent_id, desired_state="running")
    sup.restart(agent_id)
    db.add_event(conn, agent_id, "status", "Restarted from the control center")
    return db.get_agent(conn, agent_id)


@app.post("/api/agents/{agent_id}/run")
def run_now(agent_id: str):
    """Queue the agent's task to run immediately (starts the agent if needed)."""
    conn = db.connect()
    a = must_get(conn, agent_id)
    if not a["task"].strip():
        raise HTTPException(400, "This agent has no task configured; send it a chat message instead")
    if a["mode"] == "once":
        sup.restart(agent_id)
        return {"queued": True}
    conn.execute("INSERT INTO inbox(agent_id, ts, kind, content) VALUES (?,?,?,?)",
                 (agent_id, time.time(), "trigger", a["task"]))
    if not sup.alive(agent_id):
        start_agent(agent_id)
    return {"queued": True}


@app.post("/api/agents/{agent_id}/messages")
def send_message(agent_id: str, body: MessageIn):
    conn = db.connect()
    a = must_get(conn, agent_id)
    if a["mode"] == "once":
        raise HTTPException(400, "One-off agents don't take chat messages; change the mode to chat or scheduled")
    cur = conn.execute("INSERT INTO inbox(agent_id, ts, kind, content) VALUES (?,?,?,?)",
                       (agent_id, time.time(), "chat", body.content))
    if not sup.alive(agent_id):
        start_agent(agent_id)
    return {"id": cur.lastrowid}


@app.get("/api/agents/{agent_id}/messages")
def list_messages(agent_id: str, limit: int = 100):
    conn = db.connect()
    rows = conn.execute("SELECT * FROM inbox WHERE agent_id=? ORDER BY id DESC LIMIT ?", (agent_id, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


@app.post("/api/agents/{agent_id}/clear-memory")
def clear_memory(agent_id: str):
    conn = db.connect()
    conn.execute("DELETE FROM memory WHERE agent_id=?", (agent_id,))
    db.add_event(conn, agent_id, "config", "Conversation memory cleared")
    return {"ok": True}


@app.get("/api/agents/{agent_id}/events")
def events(agent_id: str, after: int = 0, limit: int = 300):
    conn = db.connect()
    if after:
        rows = conn.execute("SELECT * FROM events WHERE agent_id=? AND id>? ORDER BY id LIMIT ?",
                            (agent_id, after, limit)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM (SELECT * FROM events WHERE agent_id=? ORDER BY id DESC LIMIT ?) "
                            "ORDER BY id", (agent_id, limit)).fetchall()
    return [dict(r) | {"data": json.loads(r["data"]) if r["data"] else None} for r in rows]


@app.get("/api/agents/{agent_id}/files")
def files(agent_id: str):
    base = db.WORKSPACES / agent_id
    if not base.exists():
        return []
    return [{"path": p.relative_to(base).as_posix(), "size": p.stat().st_size, "modified": p.stat().st_mtime}
            for p in sorted(base.rglob("*")) if p.is_file()]


@app.get("/api/agents/{agent_id}/files/{path:path}", response_class=PlainTextResponse)
def read_file(agent_id: str, path: str):
    base = (db.WORKSPACES / agent_id).resolve()
    target = (base / path).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(404, "File not found")
    return target.read_text(encoding="utf-8", errors="replace")[:500_000]


@app.get("/api/agents/{agent_id}/log", response_class=PlainTextResponse)
def process_log(agent_id: str):
    p = db.LOGS / f"{agent_id}.log"
    return p.read_text(encoding="utf-8", errors="replace")[-50_000:] if p.exists() else "(no process output yet)"


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


if __name__ == "__main__":
    import uvicorn
    host = os.environ.get("ACC_HOST", "127.0.0.1")
    port = int(os.environ.get("ACC_PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
