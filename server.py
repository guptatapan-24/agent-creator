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

from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

import envfile

envfile.load(verbose=__name__ == "__main__")   # before the imports below: they read settings

import db
import platform_utils as plat
import tools as T
from templates import TEMPLATES

ROOT = Path(__file__).parent
WORKER = ROOT / "worker.py"

REMAI_BASE_URL = (os.environ.get("REMAI_BASE_URL") or "https://ai.remplatforms.com/v1")
DEFAULT_MODELS = [{"id": "remai", "label": "remai (default REM AI model)"}]
STOP_GRACE_SECONDS = 6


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


# --------------------------------------------------------------------------- request models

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
    schedule_type: str = "interval"
    interval_seconds: int = Field(3600, ge=10)
    schedule_times: str = ""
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

    @field_validator("schedule_type")
    @classmethod
    def valid_schedule_type(cls, v):
        if v not in ("interval", "daily"):
            raise ValueError("schedule_type must be interval or daily")
        return v

    @field_validator("schedule_times")
    @classmethod
    def valid_times(cls, v):
        parts = [p.strip() for p in v.replace(";", ",").split(",") if p.strip()]
        for p in parts:
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", p)
            if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                raise ValueError(f"'{p}' is not a time like 09:30")
        return ", ".join(f"{int(p.split(':')[0]):02d}:{p.split(':')[1]}" for p in parts)

    @model_validator(mode="after")
    def check_schedule(self):
        if self.mode == "scheduled" and self.schedule_type == "daily" and not self.schedule_times:
            raise ValueError("Daily schedules need at least one time, e.g. 09:00")
        return self


class CreateIn(AgentIn):
    start: bool = True


class UpdateIn(AgentIn):
    restart: bool = True


class MessageIn(BaseModel):
    content: str = Field(min_length=1)


# --------------------------------------------------------------------------- supervisor

class Supervisor:
    """Starts, stops and watches one worker process per agent.

    Each launch gets a fresh run token stored in the database. The worker checks it between steps
    and exits when it is withdrawn (stop) or replaced (restart). If it doesn't exit within
    STOP_GRACE_SECONDS (e.g. it is waiting on a slow model reply), the whole process tree is killed.
    """

    def __init__(self):
        self.procs: dict[str, subprocess.Popen] = {}
        self.backoff: dict[str, tuple[int, float]] = {}  # agent -> (failures, retry_at)
        self.busy: set[str] = set()                       # agents being stopped/restarted right now
        self.lock = threading.RLock()

    def alive(self, agent_id) -> bool:
        p = self.procs.get(agent_id)
        return p is not None and p.poll() is None

    def start(self, agent_id):
        with self.lock:
            if self.alive(agent_id) or agent_id in self.busy:
                return
            conn = db.connect()
            if conn.execute("SELECT 1 FROM agents WHERE id=?", (agent_id,)).fetchone() is None:
                return
            token = uuid.uuid4().hex
            db.update_agent(conn, agent_id, desired_state="running", run_token=token, status="starting")
            env = os.environ.copy()
            env.update(PYTHONUTF8="1",                     # UTF-8 everywhere, also on Windows
                       PYTHONUNBUFFERED="1",               # live process log
                       ACC_PARENT_PID=str(os.getpid()),    # worker exits if this server dies
                       ACC_RUN_TOKEN=token)
            with open(db.LOGS / f"{agent_id}.log", "a", encoding="utf-8") as log:
                log.write(f"\n===== start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
                log.flush()
                p = subprocess.Popen([sys.executable, str(WORKER), agent_id], cwd=ROOT, env=env,
                                     stdout=log, stderr=subprocess.STDOUT, **plat.popen_kwargs())
            self.procs[agent_id] = p
            db.update_agent(conn, agent_id, pid=p.pid)

    @staticmethod
    def _terminate(p, worker_pid):
        """Wait for a worker to leave by itself, then force-kill its whole process tree."""
        if p is not None and p.poll() is None:
            plat.request_stop(p)
            try:
                p.wait(timeout=STOP_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                plat.kill_tree(p.pid)
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
        # Windows venv launchers run the real worker as a child: make sure that one is gone too.
        if worker_pid and (p is None or worker_pid != p.pid):
            deadline = time.time() + 2
            while plat.pid_alive(worker_pid) and time.time() < deadline:
                time.sleep(0.2)
            if plat.pid_alive(worker_pid):
                plat.kill_tree(worker_pid)

    def _begin(self, agent_id, **fields):
        p = self.procs.pop(agent_id, None)
        conn = db.connect()
        row = conn.execute("SELECT worker_pid FROM agents WHERE id=?", (agent_id,)).fetchone()
        worker_pid = row["worker_pid"] if row else None
        if row:
            db.update_agent(conn, agent_id, run_token=None, **fields)
        self.backoff.pop(agent_id, None)
        self.busy.add(agent_id)
        return p, worker_pid

    def stop(self, agent_id, wait=False, keep_desired=False):
        """Stop an agent. Returns immediately (status 'stopping') unless wait=True."""
        with self.lock:
            running = self.alive(agent_id)
            fields = {"next_run_at": None, "status": "stopping" if running else "stopped"}
            if not keep_desired:
                fields["desired_state"] = "stopped"
            p, worker_pid = self._begin(agent_id, **fields)

        def finish():
            try:
                self._terminate(p, worker_pid)
            finally:
                with self.lock:
                    self.busy.discard(agent_id)
                    conn = db.connect()
                    row = conn.execute("SELECT desired_state FROM agents WHERE id=?", (agent_id,)).fetchone()
                    if row and (row["desired_state"] == "stopped" or keep_desired):
                        db.update_agent(conn, agent_id, status="stopped", pid=None, worker_pid=None)
                    conn.execute("UPDATE inbox SET status='error', response='The agent was stopped before it '"
                                 "'finished.', finished_at=? WHERE agent_id=? AND status='processing'",
                                 (time.time(), agent_id))

        if wait:
            finish()
        else:
            threading.Thread(target=finish, daemon=True).start()

    def restart(self, agent_id, wait=False):
        with self.lock:
            p, worker_pid = self._begin(agent_id, desired_state="running", status="restarting")

        def finish():
            try:
                self._terminate(p, worker_pid)
            finally:
                with self.lock:
                    self.busy.discard(agent_id)
                    row = db.connect().execute("SELECT desired_state FROM agents WHERE id=?",
                                               (agent_id,)).fetchone()
                    if row and row["desired_state"] == "running":
                        self.start(agent_id)

        if wait:
            finish()
        else:
            threading.Thread(target=finish, daemon=True).start()

    def watch(self):
        """Background loop: notices crashes, applies auto-restart with backoff, starts agents that
        should run (e.g. ones another agent sent a message to)."""
        while True:
            try:
                self._tick()
            except Exception as e:  # keep the supervisor alive no matter what
                print("supervisor error:", e, file=sys.stderr)
            time.sleep(1.5)

    def _tick(self):
        conn = db.connect()
        for (aid,) in conn.execute("SELECT id FROM agents").fetchall():
            with self.lock:
                if aid in self.busy:
                    continue
                a = conn.execute("SELECT desired_state, auto_restart FROM agents WHERE id=?", (aid,)).fetchone()
                if a is None:
                    continue
                p = self.procs.get(aid)
                if p is not None and p.poll() is not None:  # process ended by itself
                    code = p.returncode
                    self.procs.pop(aid, None)
                    if a["desired_state"] == "running" and code != 0:
                        fails = self.backoff.get(aid, (0, 0))[0] + 1
                        db.add_event(conn, aid, "crash", f"Agent process exited with code {code}")
                        if a["auto_restart"]:
                            delay = min(60, 2 ** fails)
                            self.backoff[aid] = (fails, time.time() + delay)
                            db.update_agent(conn, aid, status="crashed", pid=None, worker_pid=None,
                                            last_error=f"Process exited with code {code}; restarting in {delay}s")
                        else:
                            db.update_agent(conn, aid, status="crashed", pid=None, worker_pid=None,
                                            desired_state="stopped", run_token=None,
                                            last_error=f"Process exited with code {code}")
                    elif a["desired_state"] == "running":
                        self.backoff[aid] = (0, time.time() + 2)   # clean exit but should run: restart
                    else:
                        db.update_agent(conn, aid, status="stopped", pid=None, worker_pid=None)
                    continue
                if a["desired_state"] == "running" and p is None:
                    fails, retry_at = self.backoff.get(aid, (0, 0))
                    if time.time() >= retry_at:
                        if fails:
                            conn.execute("UPDATE agents SET restarts=restarts+1 WHERE id=?", (aid,))
                            db.add_event(conn, aid, "status", f"Auto-restarting (attempt {fails})")
                        self.start(aid)
                elif a["desired_state"] != "running" and p is not None:
                    self.stop(aid)  # marked stopped elsewhere (e.g. a finished one-off task)
                # a process that has stayed up for 2 minutes resets the backoff counter
                if self.alive(aid) and aid in self.backoff and time.time() - self.backoff[aid][1] > 120:
                    self.backoff.pop(aid, None)

    def recover(self):
        """On server start: withdraw all run tokens (left-over workers from a previous server then exit
        by themselves), wait for them, and let the watcher relaunch agents that should run."""
        conn = db.connect()
        rows = conn.execute("SELECT id, pid, worker_pid FROM agents").fetchall()
        conn.execute("UPDATE agents SET run_token=NULL")
        leftovers = []
        for a in rows:
            for pid in {a["pid"], a["worker_pid"]} - {None}:
                if plat.pid_alive(pid) and plat.is_our_worker(pid, a["id"]) is not False:
                    leftovers.append((pid, a["id"]))
            db.update_agent(conn, a["id"], pid=None, worker_pid=None, status="stopped", next_run_at=None)
        deadline = time.time() + 8
        while leftovers and time.time() < deadline:
            leftovers = [(p, aid) for p, aid in leftovers if plat.pid_alive(p)]
            time.sleep(0.3)
        for pid, aid in leftovers:  # still there: only kill what we can confirm is ours
            if plat.is_our_worker(pid, aid):
                plat.kill_tree(pid)
        conn.execute("UPDATE inbox SET status='pending' WHERE status='processing'")

    def shutdown(self):
        aids = list(self.procs)
        threads = [threading.Thread(target=self.stop, args=(aid,), kwargs={"wait": True, "keep_desired": True})
                   for aid in aids]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=STOP_GRACE_SECONDS + 12)


sup = Supervisor()


@asynccontextmanager
async def lifespan(_app):
    db.init()
    sup.recover()
    threading.Thread(target=sup.watch, daemon=True).start()
    yield
    sup.shutdown()


app = FastAPI(title="Agent Control Center", lifespan=lifespan)


# --------------------------------------------------------------------------- helpers

def must_get(conn, agent_id):
    a = db.get_agent(conn, agent_id)
    if not a:
        raise HTTPException(404, "Agent not found")
    return a


def validate_agent(body: AgentIn):
    bad = [t for t in body.tools if t not in T.CATALOG_BY_KEY]
    if bad:
        raise HTTPException(400, f"Unknown tools: {bad}")
    names = [t.name for t in body.custom_tools]
    if len(set(names)) != len(names) or T.BUILTIN_FUNCTION_NAMES & set(names):
        raise HTTPException(400, "Custom tool names must be unique and must not reuse built-in tool names")
    if body.mode != "on_demand" and not body.task.strip():
        raise HTTPException(400, "Scheduled and one-off agents need a task")


CONFIG_FIELDS = list(AgentIn.model_fields)


def agent_fields(body: AgentIn) -> dict:
    d = body.model_dump(include=set(CONFIG_FIELDS))
    d["custom_tools"] = json.dumps(d["custom_tools"])
    d["tools"] = json.dumps(d["tools"])
    d["auto_restart"] = int(d["auto_restart"])
    d["memory"] = int(d["memory"])
    return d


def insert_agent(conn, body: AgentIn, start: bool) -> dict:
    validate_agent(body)
    aid = "agt_" + uuid.uuid4().hex[:10]
    f = agent_fields(body)
    now = time.time()
    f.update(id=aid, created_at=now, updated_at=now, status="stopped", desired_state="stopped")
    conn.execute(f"INSERT INTO agents({','.join(f)}) VALUES ({','.join('?' * len(f))})", tuple(f.values()))
    db.add_event(conn, aid, "config", f"Agent created (v1, model {body.model})")
    if start:
        sup.start(aid)
    return db.get_agent(conn, aid)


def unique_name(conn, name: str) -> str:
    names = {r[0] for r in conn.execute("SELECT name FROM agents")}
    if name not in names:
        return name
    i = 2
    while f"{name} ({i})" in names:
        i += 1
    return f"{name} ({i})"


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


def rows(cur):
    return [dict(r) | ({"data": json.loads(r["data"]) if r["data"] else None} if "data" in r.keys() else {})
            for r in cur.fetchall()]


# --------------------------------------------------------------------------- API: catalog & overview

@app.get("/api/meta")
def meta():
    return {"models": available_models(), "tools": T.catalog_for_gui(), "templates": TEMPLATES,
            "credentials": credentials_status(),
            "features": {"smtp": T.smtp_configured(), "email_me": T.email_default_to() if T.smtp_configured() else "", "brave_search": bool(os.environ.get("BRAVE_API_KEY"))}}


@app.get("/api/summary")
def summary():
    conn = db.connect()
    day = time.time() - 86400
    q = lambda sql, *a: conn.execute(sql, a).fetchone()[0] or 0  # noqa: E731
    return {
        "agents": q("SELECT COUNT(*) FROM agents"),
        "running": q("SELECT COUNT(*) FROM agents WHERE desired_state='running'"),
        "working": q("SELECT COUNT(*) FROM agents WHERE status='working'"),
        "runs_24h": q("SELECT COUNT(*) FROM runs WHERE started_at>?", day),
        "errors_24h": q("SELECT COUNT(*) FROM runs WHERE started_at>? AND status='error'", day),
        "tokens_24h": q("SELECT SUM(tokens_in+tokens_out) FROM runs WHERE started_at>?", day),
        "tokens_total": q("SELECT SUM(tokens_in+tokens_out) FROM agents"),
    }


@app.get("/api/activity")
def activity(after: int = 0, limit: int = 60):
    """Recent events across all agents (for the dashboard)."""
    conn = db.connect()
    sql = ("SELECT e.*, a.name AS agent_name FROM events e JOIN agents a ON a.id=e.agent_id "
           "WHERE e.kind NOT IN ('thinking','usage') AND e.id>? ORDER BY e.id DESC LIMIT ?")
    return list(reversed(rows(conn.execute(sql, (after, limit)))))


# --------------------------------------------------------------------------- API: agents

@app.get("/api/agents")
def list_agents():
    conn = db.connect()
    out = []
    for r in conn.execute("SELECT * FROM agents ORDER BY created_at").fetchall():
        a = db.row_to_agent(r)
        a["pending"] = conn.execute("SELECT COUNT(*) FROM inbox WHERE agent_id=? AND status IN "
                                    "('pending','processing')", (a["id"],)).fetchone()[0]
        last = conn.execute("SELECT status, result, finished_at FROM runs WHERE agent_id=? ORDER BY id DESC LIMIT 1",
                            (a["id"],)).fetchone()
        a["last_run"] = dict(last) if last else None
        out.append(a)
    return out


@app.post("/api/agents", status_code=201)
def create_agent(body: CreateIn):
    return insert_agent(db.connect(), body, body.start)


@app.post("/api/agents/import", status_code=201)
def import_agents(payload: Any = Body(...)):
    """Import one exported agent (or a list of them). Imported agents start stopped."""
    if not isinstance(payload, (dict, list)):
        raise HTTPException(400, "Not a valid agent export")
    items = payload if isinstance(payload, list) else payload.get("agents", [payload])
    conn = db.connect()
    created = []
    for item in items:
        if not isinstance(item, dict):
            raise HTTPException(400, "Not a valid agent export")
        cfg = item.get("config", item)
        try:
            body = AgentIn(**{k: v for k, v in cfg.items() if k in CONFIG_FIELDS})
        except Exception as e:
            raise HTTPException(400, f"Not a valid agent export: {e}")
        body.name = unique_name(conn, body.name)
        created.append(insert_agent(conn, body, start=False))
    return created


@app.post("/api/agents/start-all")
def start_all():
    conn = db.connect()
    ids = [r[0] for r in conn.execute("SELECT id FROM agents WHERE desired_state<>'running' AND mode<>'once'")]
    for aid in ids:
        db.add_event(conn, aid, "status", "Started (start all)")
        sup.start(aid)
    return {"started": len(ids)}


@app.post("/api/agents/stop-all")
def stop_all():
    conn = db.connect()
    ids = [r[0] for r in conn.execute("SELECT id FROM agents WHERE desired_state='running' OR pid IS NOT NULL")]
    for aid in ids:
        db.add_event(conn, aid, "status", "Stopped (stop all)")
        sup.stop(aid)
    return {"stopped": len(ids)}


@app.get("/api/agents/{agent_id}")
def get_agent(agent_id: str):
    return must_get(db.connect(), agent_id)


@app.put("/api/agents/{agent_id}")
def update_agent(agent_id: str, body: UpdateIn):
    validate_agent(body)
    conn = db.connect()
    old = must_get(conn, agent_id)
    f = agent_fields(body)
    new = body.model_dump(include=set(CONFIG_FIELDS))
    changed = [k for k, v in new.items() if json.dumps(old.get(k), sort_keys=True) != json.dumps(v, sort_keys=True)]
    db.update_agent(conn, agent_id, **f, version=old["version"] + 1, updated_at=time.time())
    db.add_event(conn, agent_id, "config", f"Configuration updated to v{old['version'] + 1}"
                 + (f" (changed: {', '.join(changed)})" if changed else ""))
    if body.restart and old["desired_state"] == "running":
        db.add_event(conn, agent_id, "status", "Restarting to apply the new configuration")
        sup.restart(agent_id)
    return db.get_agent(conn, agent_id)


@app.delete("/api/agents/{agent_id}")
def delete_agent(agent_id: str, keep_files: bool = False):
    conn = db.connect()
    must_get(conn, agent_id)
    sup.stop(agent_id, wait=True)
    for table in ("events", "inbox", "memory", "runs", "kv"):
        conn.execute(f"DELETE FROM {table} WHERE agent_id=?", (agent_id,))
    conn.execute("DELETE FROM agents WHERE id=?", (agent_id,))
    if not keep_files:
        shutil.rmtree(db.WORKSPACES / agent_id, ignore_errors=True)
        try:
            (db.LOGS / f"{agent_id}.log").unlink(missing_ok=True)
        except OSError:
            pass
    return {"deleted": agent_id}


@app.post("/api/agents/{agent_id}/duplicate", status_code=201)
def duplicate_agent(agent_id: str):
    conn = db.connect()
    a = must_get(conn, agent_id)
    body = AgentIn(**{k: a[k] for k in CONFIG_FIELDS})
    body.name = unique_name(conn, f"{a['name']} (copy)")
    return insert_agent(conn, body, start=False)


@app.get("/api/agents/{agent_id}/export")
def export_agent(agent_id: str, include_secrets: bool = False):
    a = must_get(db.connect(), agent_id)
    cfg = {k: a[k] for k in CONFIG_FIELDS}
    if not include_secrets:
        for t in cfg["custom_tools"]:
            if t.get("headers"):
                t["headers"] = "\n".join(line.split(":", 1)[0] + ": <set me>" for line in t["headers"].splitlines()
                                          if ":" in line)
    return {"format": "agent-control-center/1", "exported_at": time.time(), "config": cfg}


@app.post("/api/agents/{agent_id}/start")
def start_agent(agent_id: str):
    conn = db.connect()
    must_get(conn, agent_id)
    db.add_event(conn, agent_id, "status", "Started from the control center")
    sup.start(agent_id)
    return db.get_agent(conn, agent_id)


@app.post("/api/agents/{agent_id}/stop")
def stop_agent(agent_id: str):
    conn = db.connect()
    must_get(conn, agent_id)
    db.add_event(conn, agent_id, "status", "Stop requested from the control center")
    sup.stop(agent_id)
    return db.get_agent(conn, agent_id)


@app.post("/api/agents/{agent_id}/restart")
def restart_agent(agent_id: str):
    conn = db.connect()
    must_get(conn, agent_id)
    db.add_event(conn, agent_id, "status", "Restart requested from the control center")
    sup.restart(agent_id)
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
    if a["desired_state"] != "running":
        sup.start(agent_id)
    return {"queued": True}


@app.post("/api/agents/{agent_id}/messages")
def send_message(agent_id: str, body: MessageIn):
    conn = db.connect()
    a = must_get(conn, agent_id)
    if a["mode"] == "once":
        raise HTTPException(400, "One-off agents don't take chat messages; change the mode to chat or scheduled")
    cur = conn.execute("INSERT INTO inbox(agent_id, ts, kind, content) VALUES (?,?,?,?)",
                       (agent_id, time.time(), "chat", body.content))
    if a["desired_state"] != "running":
        sup.start(agent_id)
    return {"id": cur.lastrowid}


@app.get("/api/agents/{agent_id}/messages")
def list_messages(agent_id: str, limit: int = 100):
    conn = db.connect()
    r = conn.execute("SELECT * FROM inbox WHERE agent_id=? ORDER BY id DESC LIMIT ?", (agent_id, limit)).fetchall()
    return [dict(x) for x in reversed(r)]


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
        cur = conn.execute("SELECT * FROM events WHERE agent_id=? AND id>? ORDER BY id LIMIT ?",
                           (agent_id, after, limit))
    else:
        cur = conn.execute("SELECT * FROM (SELECT * FROM events WHERE agent_id=? ORDER BY id DESC LIMIT ?) "
                           "ORDER BY id", (agent_id, limit))
    return rows(cur)


@app.get("/api/agents/{agent_id}/runs")
def list_runs(agent_id: str, limit: int = 100):
    conn = db.connect()
    return rows(conn.execute("SELECT * FROM runs WHERE agent_id=? ORDER BY id DESC LIMIT ?", (agent_id, limit)))


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: int):
    return rows(db.connect().execute("SELECT * FROM events WHERE run_id=? ORDER BY id", (run_id,)))


@app.get("/api/agents/{agent_id}/memory")
def long_term_memory(agent_id: str):
    return rows(db.connect().execute("SELECT key, value, updated_at FROM kv WHERE agent_id=? ORDER BY key",
                                     (agent_id,)))


@app.delete("/api/agents/{agent_id}/memory")
def forget(agent_id: str, key: str | None = None):
    conn = db.connect()
    if key is None:
        conn.execute("DELETE FROM kv WHERE agent_id=?", (agent_id,))
    else:
        conn.execute("DELETE FROM kv WHERE agent_id=? AND key=?", (agent_id, key))
    return {"ok": True}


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


@app.delete("/api/agents/{agent_id}/files/{path:path}")
def delete_file(agent_id: str, path: str):
    base = (db.WORKSPACES / agent_id).resolve()
    target = (base / path).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(404, "File not found")
    target.unlink()
    return {"deleted": path}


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
    host = os.environ.get("ACC_HOST") or "127.0.0.1"
    port = int(os.environ.get("ACC_PORT") or "8000")
    if not envfile.ENV_PATH.exists():
        print("No .env file found: copy .env.example to .env and put your settings there.")
    if os.environ.get("ACC_MOCK") == "1":
        print("MOCK MODE: agents use a fake model, no REM AI calls.")
    elif not os.environ.get("REMAI_API_KEY"):
        print("\nWARNING: REMAI_API_KEY is not set. Agents will fail until you add it to the .env file\n"
              "         and restart. To try the GUI offline, set ACC_MOCK=1 in .env.\n")
    print(f"Agent Control Center: http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}   (Ctrl+C to stop)")
    uvicorn.run(app, host=host, port=port)
