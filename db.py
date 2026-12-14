"""SQLite storage shared by the control server and the agent worker processes."""
import json
import os
import sqlite3
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("ACC_DATA_DIR") or Path(__file__).parent / "data")
DB_PATH = DATA_DIR / "control.db"
WORKSPACES = DATA_DIR / "workspaces"
LOGS = DATA_DIR / "logs"

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    model TEXT NOT NULL,
    temperature REAL DEFAULT 0.7,
    max_tokens INTEGER DEFAULT 4096,
    system_prompt TEXT DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'on_demand',      -- on_demand | scheduled | once
    task TEXT DEFAULT '',
    interval_seconds INTEGER DEFAULT 3600,
    max_steps INTEGER DEFAULT 15,
    tools TEXT DEFAULT '[]',                      -- JSON list of built-in tool keys
    custom_tools TEXT DEFAULT '[]',               -- JSON list of webhook tool definitions
    auto_restart INTEGER DEFAULT 1,
    memory INTEGER DEFAULT 1,
    desired_state TEXT DEFAULT 'stopped',         -- running | stopped
    status TEXT DEFAULT 'stopped',
    pid INTEGER,
    version INTEGER DEFAULT 1,
    restarts INTEGER DEFAULT 0,
    runs INTEGER DEFAULT 0,
    tokens_in INTEGER DEFAULT 0,
    tokens_out INTEGER DEFAULT 0,
    last_error TEXT,
    created_at REAL,
    updated_at REAL,
    started_at REAL,
    last_heartbeat REAL,
    last_activity REAL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    ts REAL NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT,
    data TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_agent ON events(agent_id, id);
CREATE TABLE IF NOT EXISTS inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    ts REAL NOT NULL,
    kind TEXT NOT NULL,                           -- chat | trigger | agent
    content TEXT,
    status TEXT DEFAULT 'pending',                -- pending | processing | done | error
    response TEXT,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_inbox_agent ON inbox(agent_id, status);
CREATE TABLE IF NOT EXISTS memory (
    agent_id TEXT PRIMARY KEY,
    messages TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    source TEXT,
    input TEXT,
    status TEXT DEFAULT 'running',                -- running | done | error | stopped
    result TEXT,
    steps INTEGER DEFAULT 0,
    tool_calls INTEGER DEFAULT 0,
    tokens_in INTEGER DEFAULT 0,
    tokens_out INTEGER DEFAULT 0,
    started_at REAL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_runs_agent ON runs(agent_id, id);
CREATE TABLE IF NOT EXISTS kv (                   -- long-term memory ("remember"/"recall" tools)
    agent_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT,
    updated_at REAL,
    PRIMARY KEY (agent_id, key)
);
"""

# Columns added after the first release; added to existing databases on start-up.
MIGRATIONS = [
    ("agents", "run_token", "TEXT"),
    ("agents", "worker_pid", "INTEGER"),
    ("agents", "schedule_type", "TEXT DEFAULT 'interval'"),   # interval | daily
    ("agents", "schedule_times", "TEXT DEFAULT ''"),          # daily: "09:00, 18:30" (local time)
    ("agents", "next_run_at", "REAL"),
    ("events", "run_id", "INTEGER"),
]

JSON_FIELDS = ("tools", "custom_tools")


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init() -> None:
    WORKSPACES.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)
        for table, col, decl in MIGRATIONS:
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        c.execute("CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id)")


def row_to_agent(row) -> dict | None:
    if row is None:
        return None
    a = dict(row)
    for f in JSON_FIELDS:
        a[f] = json.loads(a[f] or "[]")
    a["auto_restart"] = bool(a["auto_restart"])
    a["memory"] = bool(a["memory"])
    a.pop("run_token", None)
    a["schedule_type"] = a.get("schedule_type") or "interval"
    a["schedule_times"] = a.get("schedule_times") or ""
    return a


def get_agent(conn, agent_id: str) -> dict | None:
    return row_to_agent(conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone())


def update_agent(conn, agent_id: str, **fields) -> None:
    if not fields:
        return
    for f in JSON_FIELDS:
        if f in fields and not isinstance(fields[f], str):
            fields[f] = json.dumps(fields[f])
    cols = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE agents SET {cols} WHERE id=?", (*fields.values(), agent_id))


def add_event(conn, agent_id: str, kind: str, summary: str = "", data=None, run_id=None) -> None:
    conn.execute(
        "INSERT INTO events(agent_id, ts, kind, summary, data, run_id) VALUES (?,?,?,?,?,?)",
        (agent_id, time.time(), kind, summary[:2000], json.dumps(data) if data is not None else None, run_id),
    )
